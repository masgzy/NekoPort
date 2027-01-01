#!/usr/bin/env python3
"""Offline exact-recipe and generated-hook tests; never compile or use network."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import libyuv_source_variant as variant
import php_variant


def fixture():
    original = dict(php_variant.PINNED_FILES)
    for name, patches in php_variant.UNCHANGED_PATCHES.items():
        for patch in patches:
            original["packages/" + name + "/" + patch] = "# inert offline patch\n"
    after, _ = php_variant.transform(original)
    return {p: t for p, t in after.items() if p.startswith("packages/libavif/")}


def write_files(root, files):
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def namespace(script=variant.HOST_HOOK_PYTHON):
    result = {"__name__": "offline_hook_test"}
    exec(compile(script, "<generated-libyuv-hook>", "exec"), result)
    return result


def sample_source(root):
    """187 inert regular files, matching the real source file count, not bytes."""
    files = {"LICENSE": "inert test license\n", "CMakeLists.txt": "# inert cmake\n",
             "include/libyuv/version.h": "#define LIBYUV_VERSION 1900\n"}
    files.update({"source/test-%03d.cc" % i: "// inert %d\n" % i for i in range(184)})
    write_files(root, files)
    return files


def independent_helper_digest(root):
    lines = []
    for path in root.rglob("*"):
        if ".git" in path.relative_to(root).parts or not path.is_file() or path.is_symlink():
            continue
        raw = b"./" + path.relative_to(root).as_posix().encode()
        escaped = raw.replace(b"\\", b"\\\\").replace(b"\n", b"\\n")
        prefix = b"\\" if raw != escaped else b""
        lines.append(prefix + hashlib.sha256(path.read_bytes()).hexdigest().encode()
                     + b"  " + escaped + b"\n")
    return hashlib.sha256(b"".join(sorted(lines))).hexdigest()


def source_namespace(root):
    ns = namespace()
    ns["EXPECTED_SOURCE"] = independent_helper_digest(root)
    ns["EXPECTED_LICENSE"] = hashlib.sha256((root / "LICENSE").read_bytes()).hexdigest()
    return ns


def hook_fixture(root):
    source, cache, sample = root / "libavif", root / "cache", root / "sample"
    source.mkdir()
    cache.mkdir()
    (source / "ext").mkdir()
    (source / variant.MODULE_PATH).parent.mkdir(parents=True)
    (source / variant.MODULE_PATH).write_text(variant.ORIGINAL_LOCAL_MODULE)
    (source / "CMakeLists.txt").write_text("# inert libavif main\n")
    (source / "LICENSE").write_text("inert libavif license\n")
    sample_source(sample)
    ns = source_namespace(sample)
    ns["MAIN_SHA256"] = hashlib.sha256((source / "CMakeLists.txt").read_bytes()).hexdigest()
    ns["LICENSE_SHA256"] = hashlib.sha256((source / "LICENSE").read_bytes()).hexdigest()
    return ns, source, cache, sample


class LibyuvVariantTests(unittest.TestCase):
    def test_exact_original_module_and_pin_evidence(self):
        self.assertEqual(hashlib.sha256(variant.ORIGINAL_LOCAL_MODULE.encode()).hexdigest(),
                         "e0bb97e920eaec8442c84ebf99c55a6bfb17ae61228d750a1c135d495aad23df")
        self.assertEqual(len(variant.ORIGINAL_LOCAL_MODULE.encode()), 3221)
        self.assertEqual(variant.LIBYUV_COMMIT, "644251f252a84bf8ce91ff0aca86a9b16b069ab8")
        self.assertEqual(variant.LIBYUV_TREE, "ba22b636166dc16532fcc9d5a9524117432d1782")
        self.assertEqual(variant.LIBYUV_SOURCE_SHA256,
                         "fc9a724091f84a899199fd48350bf387bf740969e41adde823a6233a24da2765")

    def test_transform_only_appends_host_hooks_and_preserves_codecs(self):
        before = fixture()
        after = variant.transform(before)
        self.assertEqual(before, fixture())
        self.assertEqual(set(before), set(after))
        self.assertEqual(after[variant.RECIPE], before[variant.RECIPE] + variant.RECIPE_HOOK)
        for codec in ("AOM", "DAV1D", "RAV1E", "SVT"):
            self.assertIn("-DAVIF_CODEC_" + codec + "=SYSTEM\n", after[variant.RECIPE])
        self.assertIn("-DAVIF_LIBYUV=LOCAL\n", after[variant.RECIPE])
        self.assertIn('|| termux_error_exit "NekoPort: fixed libyuv source guard failed"',
                      after[variant.RECIPE])
        self.assertIn("termux_step_post_get_source()", after[variant.RECIPE])
        self.assertIn("termux_step_pre_configure()", after[variant.RECIPE])
        self.assertEqual(variant.expected_post_php_files(), before)

    def test_manifest_context_types_original_and_reapplication_fail_closed(self):
        invalid = [None, {}, {variant.RECIPE: b"bytes"},
                   {variant.RECIPE: php_variant.PINNED_FILES[variant.RECIPE]},
                   {variant.RECIPE: fixture()[variant.RECIPE] + "# drift\n"},
                   dict(fixture(), **{"packages/libavif/unreviewed.patch": "patch\n"}),
                   variant.transform(fixture())]
        for files in invalid:
            with self.subTest(files=type(files)), self.assertRaises(ValueError):
                variant.transform(files)

    def test_cmake_has_no_download_or_prebuilt_fallback_and_preserves_scope(self):
        cmake = variant.SUPPLIED_LOCAL_MODULE
        for token in ("FetchContent", "GIT_REPOSITORY", "IMPORTED", "LIB_FILENAME", "libyuv/build"):
            self.assertNotIn(token, cmake)
        self.assertIn('find_program(NEKOPORT_LIBYUV_PYTHON NAMES python3 REQUIRED)', cmake)
        self.assertIn("function(nekoport_add_supplied_libyuv)", cmake)
        self.assertIn("set(BUILD_SHARED_LIBS OFF)", cmake)
        self.assertIn("set(BUILD_TESTING OFF)", cmake)
        self.assertIn('"${CMAKE_CURRENT_BINARY_DIR}/ext/libyuv" EXCLUDE_FROM_ALL', cmake)
        self.assertIn("add_library(yuv::yuv ALIAS yuv)", cmake)
        self.assertIn("AVIF_LOCAL ON POSITION_INDEPENDENT_CODE ON", cmake)
        self.assertIn("set(CMAKE_DISABLE_FIND_PACKAGE_JPEG TRUE)", cmake)
        self.assertIn("set(CMAKE_DISABLE_FIND_PACKAGE_JPEG FALSE)", cmake)
        self.assertIn("LIBYUV_VERSION LESS 1755", cmake)
        self.assertIn(variant.SOURCE_VALIDATION_PYTHON, cmake)

    def test_apply_is_offline_exact_tree_and_evidence_is_honest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_files(root, fixture())
            unrelated = root / "packages/other/unchanged.patch"
            unrelated.parent.mkdir()
            unrelated.write_bytes(b"keep original patch bytes\n")
            state = snapshot(root)
            with mock.patch("subprocess.run", side_effect=AssertionError("no process")), \
                    mock.patch("subprocess.check_output", side_effect=AssertionError("no git")):
                evidence = variant.apply_variant(root)
            self.assertEqual(evidence["changedFiles"], [variant.RECIPE])
            self.assertEqual(evidence["prerequisiteVariant"], php_variant.VARIANT_ID)
            self.assertFalse(evidence["deviceTested"])
            self.assertFalse(evidence["nativeBuildPerformed"])
            self.assertFalse(evidence["sourceOfferComplete"])
            self.assertFalse(evidence["sourceOfferPackaged"])
            self.assertEqual(unrelated.read_bytes(), state["packages/other/unchanged.patch"])
            src = evidence["sourceEvidence"]["libyuv"]
            self.assertEqual(src["knownSymlinks"], {})
            self.assertEqual(src["submodules"], [])
            self.assertEqual(src["licenseSha256"], variant.LIBYUV_LICENSE_SHA256)
            self.assertEqual(evidence["sourceRecipes"]["libavif"]["afterSha256"],
                             php_variant._recipe_digest(variant.transform(fixture()), "libavif"))
            self.assertEqual(evidence["sourceEvidenceSha256"], hashlib.sha256(json.dumps(
                evidence["sourceEvidence"], sort_keys=True, separators=(",", ":")).encode()).hexdigest())
            applied = snapshot(root)
            with self.assertRaises(ValueError):
                variant.apply_variant(root)
            self.assertEqual(applied, snapshot(root))

    def test_apply_preflights_all_files_before_any_write(self):
        for extra in ("unreviewed.patch", "new/subpackage.sh"):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                write_files(root, fixture())
                write_files(root, {"packages/libavif/" + extra: "unexpected\n"})
                with mock.patch.object(Path, "write_bytes") as write:
                    with self.assertRaises(ValueError):
                        variant.apply_variant(root)
                    write.assert_not_called()

    def test_apply_concurrent_drift_and_symlinks_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_files(root, fixture())
            with mock.patch.object(variant, "_read_recipe", side_effect=[fixture(), {}]), \
                    mock.patch.object(Path, "write_bytes") as write:
                with self.assertRaisesRegex(ValueError, "changed during"):
                    variant.apply_variant(root)
                write.assert_not_called()
            link = root / "packages/libavif/alias.patch"
            link.symlink_to("build.sh")
            with self.assertRaisesRegex(ValueError, "symlink"):
                variant.apply_variant(root)


class GeneratedSourceGuardTests(unittest.TestCase):
    def test_helper_hash_sorts_whole_escaped_lines_and_checks_source_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sample_source(root)
            ns = source_namespace(root)
            self.assertEqual(ns["source_digest"](root), (independent_helper_digest(root), 187))
            ns["validate_source"](root)
            (root / "source/test-000.cc").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "checksum/count"):
                ns["validate_source"](root)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_files(root, {"back\\slash": "a", "new\nline": "b", "z": "c"})
            ns = namespace()
            self.assertEqual(ns["source_digest"](root), (independent_helper_digest(root), 3))

    def test_links_gitmodules_prebuilt_and_specials_are_independent_errors(self):
        for kind in ("filelink", "dirlink", "brokenlink", "gitmodules", "nestedgit", "prebuilt", "fifo"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                sample_source(root)
                ns = source_namespace(root)
                path = root / "untrusted"
                if kind in ("filelink", "dirlink", "brokenlink"):
                    path.symlink_to({"filelink": "LICENSE", "dirlink": "source", "brokenlink": "missing"}[kind])
                elif kind == "gitmodules":
                    (root / ".gitmodules").write_text("[submodule]\n")
                elif kind == "nestedgit":
                    (root / "source/.git").mkdir()
                elif kind == "prebuilt":
                    (root / "libyuv.a").write_bytes(b"!<arch>\n")
                else:
                    ns["os"].mkfifo(path)
                with self.assertRaises(ValueError):
                    ns["validate_source"](root)

    def test_git_head_tree_submodule_and_link_guards(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sample_source(root)
            (root / ".git").mkdir()
            ns = source_namespace(root)
            good = [variant.LIBYUV_COMMIT.encode(), variant.LIBYUV_TREE.encode(), b"100644 blob abc\tLICENSE\n"]
            for index in (0, 1, 2):
                outputs = list(good)
                outputs[index] = [b"wrong", b"wrong", b"160000 commit abc\tsubmodule\n"][index]
                with self.subTest(index=index), mock.patch.object(ns["subprocess"], "check_output", side_effect=outputs):
                    with self.assertRaises(ValueError):
                        ns["validate_git"](root)
            with mock.patch.object(ns["subprocess"], "check_output", side_effect=good) as git:
                ns["validate_git"](root)
                self.assertTrue(all("--no-replace-objects" in call.args[0] for call in git.call_args_list))

    def test_existing_ext_source_and_stale_cache_rejected_before_network(self):
        for kind in ("dir", "archive", "brokenlink", "cache"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                ns, source, cache, _ = hook_fixture(Path(directory))
                destination = source / "ext/libyuv"
                if kind == "dir":
                    destination.mkdir()
                    (destination / "libyuv.a").write_bytes(b"archive")
                elif kind == "archive":
                    destination.write_bytes(b"archive")
                elif kind == "brokenlink":
                    destination.symlink_to("missing")
                else:
                    (cache / ("nekoport-libyuv-" + variant.LIBYUV_COMMIT)).mkdir()
                before = (source / variant.MODULE_PATH).read_bytes()
                with mock.patch.object(ns["subprocess"], "run") as run:
                    with self.assertRaises((ValueError, FileExistsError)):
                        ns["guard"]("supply", source, cache)
                    run.assert_not_called()
                self.assertEqual((source / variant.MODULE_PATH).read_bytes(), before)

    def test_clone_failure_never_reuses_cache_or_modifies_module(self):
        with tempfile.TemporaryDirectory() as directory:
            ns, source, cache, _ = hook_fixture(Path(directory))
            with mock.patch.object(ns["subprocess"], "run", side_effect=RuntimeError("offline clone failed")) as run:
                with self.assertRaisesRegex(RuntimeError, "offline clone"):
                    ns["guard"]("supply", source, cache)
                self.assertEqual(run.call_count, 1)
            self.assertFalse((source / "ext/libyuv").exists())
            self.assertEqual((source / variant.MODULE_PATH).read_text(), variant.ORIGINAL_LOCAL_MODULE)
            with mock.patch.object(ns["subprocess"], "run") as run:
                with self.assertRaises(FileExistsError):
                    ns["guard"]("supply", source, cache)
                run.assert_not_called()

    def test_upstream_module_main_and_license_drift_fail_before_network(self):
        for relative in (variant.MODULE_PATH, "CMakeLists.txt", "LICENSE"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as directory:
                ns, source, cache, _ = hook_fixture(Path(directory))
                path = source / relative
                path.write_bytes(path.read_bytes() + b"# drift\n")
                with mock.patch.object(ns["subprocess"], "run") as run:
                    with self.assertRaises(ValueError):
                        ns["guard"]("supply", source, cache)
                    run.assert_not_called()

    def test_preconfigure_refuses_changed_patched_module_and_missing_source(self):
        with tempfile.TemporaryDirectory() as directory:
            ns, source, cache, _ = hook_fixture(Path(directory))
            module = source / variant.MODULE_PATH
            with self.assertRaisesRegex(ValueError, "supplied LocalLibyuv"):
                ns["guard"]("check", source, cache)
            module.write_text(variant.SUPPLIED_LOCAL_MODULE)
            with self.assertRaisesRegex(ValueError, "expected real directory"):
                ns["guard"]("check", source, cache)

    def test_successful_mock_fetch_copies_complete_source_offer_and_rechecks(self):
        with tempfile.TemporaryDirectory() as directory:
            ns, source, cache, sample = hook_fixture(Path(directory))
            calls = []
            def run(command, **kwargs):
                self.assertTrue(kwargs["check"])
                calls.append(command)
                if command[1] == "clone":
                    repository = Path(command[-1])
                    ns["shutil"].copytree(sample, repository)
                    (repository / ".git").mkdir()
            def output(command, **kwargs):
                if command[-1] == "HEAD":
                    return variant.LIBYUV_COMMIT.encode()
                if command[-1] == "HEAD^{tree}":
                    return variant.LIBYUV_TREE.encode()
                return b"100644 blob abc\tLICENSE\n"
            with mock.patch.object(ns["subprocess"], "run", side_effect=run), \
                    mock.patch.object(ns["subprocess"], "check_output", side_effect=output):
                ns["guard"]("supply", source, cache)
            self.assertEqual([c[1] if c[1] == "clone" else c[3] for c in calls],
                             ["clone", "fetch", "checkout"])
            self.assertIn(variant.LIBYUV_URL, calls[0])
            self.assertEqual(calls[1][-1], variant.LIBYUV_COMMIT)
            self.assertEqual(calls[2][-1], variant.LIBYUV_COMMIT)
            supplied = source / "ext/libyuv"
            offer = cache / ("nekoport-libyuv-" + variant.LIBYUV_COMMIT) / "source-offer"
            self.assertEqual(snapshot(supplied), snapshot(sample))
            self.assertEqual(snapshot(offer / "libyuv"), snapshot(sample))
            self.assertFalse((supplied / ".git").exists())
            self.assertEqual((supplied / "LICENSE").read_bytes(), (sample / "LICENSE").read_bytes())
            provenance = json.loads((offer / "provenance.json").read_text())
            self.assertFalse(provenance["sourceOfferComplete"])
            self.assertFalse(provenance["sourceOfferPackaged"])
            self.assertEqual((source / variant.MODULE_PATH).read_text(), variant.SUPPLIED_LOCAL_MODULE)
            with mock.patch.object(ns["subprocess"], "run", side_effect=AssertionError("check is offline")):
                ns["guard"]("check", source, cache)
                (supplied / "libyuv.a").write_bytes(b"prebuilt")
                with self.assertRaises(ValueError):
                    ns["guard"]("check", source, cache)


if __name__ == "__main__":
    unittest.main()
