#!/usr/bin/env python3
"""Offline tests; never download, execute a shell, run cargo or compile native code.

The optional fixed-tree/source tests explicitly SKIP when their external fixture
is absent. Pure tests run from embedded, independently tree-digest-pinned recipe
originals. Generated Python guards are exercised directly on tiny temporary
fixtures; git responses are mocked. This is not native-build/device validation.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import unittest
from unittest.mock import patch

import support_source_variant as variant


FIXED_CHECKOUT = Path("/root/workspace/NekoPort-validation/termux-audit-c4325fc")
SELINUX_SOURCE = Path("/root/workspace/NekoPort-validation/selinux-source-1cbcdf6")
SELINUX_EVIDENCE = Path("/root/workspace/NekoPort-validation/selinux-source-evidence-20270101.json")
RAV1E_SOURCE = Path("/root/workspace/NekoPort-validation/rav1e-source-check")
EXPECTED_MANIFEST = {
    "packages/libandroid-selinux/build.sh",
    "packages/libandroid-selinux/Makefile-android",
    "packages/libandroid-selinux/termux-build.patch",
    "packages/libandroid-selinux/termux_build.h",
    "packages/librav1e/build.sh",
    "packages/librav1e/rav1e.subpackage.sh",
}
EXPECTED_TREES = {
    "libandroid-selinux": "0fa985fc90870dffe688743678ec2df5da25789053663ec261fa52c065e96a7f",
    "librav1e": "b23e0983ed371578623120fe3fad32b7e75394c3f420a66ce157f731d8f46735",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def selected_files(names=variant.NAMES):
    return {path: text for path, text in variant.PINNED_FILES.items()
            if any(path.startswith("packages/" + name + "/") for name in names)}


def independent_recipe_digest(files, name):
    prefix = "packages/" + name + "/"
    entries = [(path.removeprefix(prefix), text.encode("utf-8"))
               for path, text in files.items() if path.startswith(prefix)]
    stream = b"".join(relative.encode("utf-8") + b"\0" + str(len(data)).encode("ascii")
                      + b"\0" + data for relative, data in sorted(entries))
    return sha(stream)


def write_files(root, files=None):
    for relative, text in (selected_files() if files is None else files).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def file_bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file() and not path.is_symlink()}


def load_guard(source):
    namespace = {"__name__": "guard_under_test"}
    exec(compile(source, "generated-source-guard", "exec"), namespace)
    return namespace


def command_at(build, prefix):
    lines = build.splitlines()
    index = next(index for index, line in enumerate(lines) if line.startswith(prefix))
    result = []
    while True:
        line = lines[index]
        result.append(line.removesuffix("\\").strip())
        if not line.endswith("\\"):
            return " ".join(result)
        index += 1


class TransformTests(unittest.TestCase):
    def setUp(self):
        self.original = selected_files()
        self.after = variant.transform(self.original)

    def test_complete_original_manifest_independently_pinned_tree_encoding(self):
        self.assertEqual(set(self.original), EXPECTED_MANIFEST)
        self.assertEqual(variant.UPSTREAM_TREE_SHA256, EXPECTED_TREES)
        for name in variant.NAMES:
            with self.subTest(name=name):
                self.assertEqual(independent_recipe_digest(self.original, name), EXPECTED_TREES[name])
                self.assertEqual(variant.recipe_digest(self.original, name), EXPECTED_TREES[name])
        miniature = {"packages/librav1e/b": "é", "packages/librav1e/a": "x\n"}
        self.assertEqual(variant.recipe_digest(miniature, "librav1e"),
                         sha(b"a\x002\x00x\nb\x002\x00\xc3\xa9"))

    def test_pure_only_selected_builds_change_and_names_independently_selectable(self):
        self.assertIsNot(self.after, self.original)
        self.assertEqual(self.original, variant.PINNED_FILES)
        self.assertEqual(set(self.after), EXPECTED_MANIFEST)
        self.assertEqual({path for path in self.original if self.original[path] != self.after[path]},
                         {"packages/" + name + "/build.sh" for name in variant.NAMES})
        for path in self.original:
            if not path.endswith("/build.sh"):
                self.assertEqual(self.after[path].encode(), self.original[path].encode())
        for name in variant.NAMES:
            files = selected_files((name,))
            with self.subTest(name=name):
                after = variant.transform(files, names=(name,))
                self.assertEqual(after, {path: self.after[path] for path in files})
                self.assertEqual(files, selected_files((name,)))
                with self.assertRaisesRegex(ValueError, "manifest"):
                    variant.transform(self.original, names=(name,))
        self.assertEqual(variant.transform(self.original, names=reversed(variant.NAMES)), self.after)

    def test_bad_names_unknown_duplicates_empty_and_input_types(self):
        for names in (None, (), [], "librav1e", b"librav1e", ("unknown",),
                      ("librav1e", "librav1e"), (None,), (["librav1e"],),
                      ("../librav1e",), ("librav1e", "libxml2")):
            with self.subTest(names=names), self.assertRaises(ValueError):
                variant.transform(self.original, names=names)
        for files in (None, [], "files", b"files"):
            with self.subTest(files=files), self.assertRaises(ValueError):
                variant.transform(files)
        for value in (None, b"bytes", 42, "\ud800"):
            files = dict(self.original)
            files["packages/librav1e/build.sh"] = value
            with self.subTest(value=repr(value)), self.assertRaisesRegex(ValueError, "UTF-8"):
                variant.transform(files)

    def test_missing_extra_every_file_drift_crlf_and_reapply_fail_without_mutation(self):
        for path in self.original:
            files = dict(self.original)
            del files[path]
            with self.subTest(missing=path), self.assertRaisesRegex(ValueError, "manifest"):
                variant.transform(files)
            for changed in (self.original[path] + "\n", self.original[path].replace("\n", "\r\n")):
                files = dict(self.original)
                files[path] = changed
                before = dict(files)
                with self.subTest(drift=path), self.assertRaisesRegex(ValueError, "pinned"):
                    variant.transform(files)
                self.assertEqual(files, before)
        for extra in ("packages/librav1e/new", "packages/libandroid-selinux/nested/extra",
                      "packages/libxml2/build.sh", "../build.sh", "/build.sh"):
            files = dict(self.original, **{extra: ""})
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "manifest"):
                variant.transform(files)
        with self.assertRaisesRegex(ValueError, "already applied"):
            variant.transform(self.after)
        for name in variant.NAMES:
            files = selected_files((name,))
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "already applied"):
                variant.transform(variant.transform(files, names=(name,)), names=(name,))

    def test_exact_edit_context_fails_closed_missing_or_duplicate(self):
        for text in ("", "oldold", "old\nold"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "context"):
                variant._replace_once(text, "old", "new")
        self.assertEqual(variant._replace_once("before old after", "old", "new"), "before new after")
        # Even when called independently of the tree pin, edit functions reject
        # missing contexts rather than silently emitting a partial transform.
        for function, name, context in (
                (variant._selinux, "libandroid-selinux", "TERMUX_PKG_SHA256=SKIP_CHECKSUM"),
                (variant._rav1e, "librav1e", "\tcargo fetch ")):
            original = self.original["packages/" + name + "/build.sh"]
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "context"):
                function(original.replace(context, context + "CHANGED"))

    def test_selinux_fixed_repository_commit_date_tree_checksum_and_license_list(self):
        build = self.after["packages/libandroid-selinux/build.sh"]
        self.assertIn('TERMUX_PKG_SRCURL="git+https://android.googlesource.com/platform/external/selinux"', build)
        self.assertIn("TERMUX_PKG_GIT_COMMIT=1cbcdf624c248c66cd6153311d3e681ba1f9ff2a\n", build)
        self.assertIn("TERMUX_PKG_GIT_COMMIT_DATE=2023.05.13\n", build)
        self.assertIn("TERMUX_PKG_SHA256=92160197f10825c045d6e78d1832486ff1c16f9991cad76770ed29c7478d6553\n", build)
        self.assertNotIn("SKIP_CHECKSUM", build)
        self.assertIn('TERMUX_PKG_LICENSE="Public Domain, LGPL-2.1"', build)
        self.assertIn('TERMUX_PKG_LICENSE_FILE="libselinux/LICENSE, libsepol/LICENSE"', build)
        hook = build.split("termux_step_post_get_source() {\n", 1)[1].split("\n}\n", 1)[0]
        self.assertIn(variant.SELINUX_GUARD_PYTHON, hook)
        self.assertLess(hook.index("NEKOPORT_SELINUX_GUARD_PY"), hook.index("\tcp -f "))
        self.assertNotIn("tmp-checkout-version", hook)
        self.assertNotIn("GIT_SHA256_CHECK=false", build)
        original = self.original["packages/libandroid-selinux/build.sh"]
        self.assertEqual(build.split("\tcp -f ", 1)[1], original.split("\tcp -f ", 1)[1])
        guard = load_guard(variant.SELINUX_GUARD_PYTHON)
        self.assertEqual(guard["EXPECTED_COMMIT"], "1cbcdf624c248c66cd6153311d3e681ba1f9ff2a")
        self.assertEqual(guard["EXPECTED_TREE"], "b900913a09b6c9832c62daf414b87b747e06620d")
        self.assertEqual(guard["EXPECTED_SHA256"], variant.SELINUX_SOURCE_SHA256)
        self.assertEqual(guard["EXPECTED_SYMLINKS"], {"python/audit2allow/audit2why": "audit2allow"})

    def test_rav1e_pinned_tar_lock_notice_sha_and_comma_separated_license_files(self):
        build = self.after["packages/librav1e/build.sh"]
        self.assertIn('TERMUX_PKG_VERSION="0.8.1"', build)
        self.assertIn('TERMUX_PKG_SRCURL="https://github.com/xiph/rav1e/archive/refs/tags/v${TERMUX_PKG_VERSION}.tar.gz"', build)
        self.assertIn("TERMUX_PKG_SHA256=06d1523955fb6ed9cf9992eace772121067cca7e8926988a1ee16492febbe01e", build)
        self.assertIn('TERMUX_PKG_LICENSE="BSD 2-Clause"', build)
        self.assertIn('TERMUX_PKG_LICENSE_FILE="LICENSE, PATENTS"', build)
        self.assertIn(variant.RAV1E_GUARD_PYTHON, build)
        guard = load_guard(variant.RAV1E_GUARD_PYTHON)
        self.assertEqual(guard["EXPECTED"], {
            "Cargo.lock": "861482385bdef579e207bb371937dd49cb9ff47d9406c40660b760fa672d0589",
            "LICENSE": "2dd0a109751e939dec3f80ddcfbc1ba91553f18c574399e85c159632182a2c0a",
            "PATENTS": "7b14a70c194b19dbd0625e7eac839a63200f67484521ce5e8d8244b127e8907a",
        })
        hook = build.split("termux_step_post_get_source() {\n", 1)[1]
        self.assertTrue(hook.startswith("\tnekoport_rav1e_source_guard snapshot\n"))
        self.assertIn('termux_error_exit "SOVERSION guard check failed."', hook)

    def test_every_target_cargo_call_locked_install_and_cbuild_offline_and_failure_checked(self):
        build = self.after["packages/librav1e/build.sh"]
        calls = re.findall(r"^\tnekoport_rav1e_cargo (\w+)", build, re.M)
        self.assertEqual(calls, ["fetch", "install", "cbuild"])
        for command in calls:
            invocation = command_at(build, "\tnekoport_rav1e_cargo " + command + " ")
            with self.subTest(command=command):
                self.assertEqual(invocation.split().count("--locked"), 1)
                self.assertEqual("--offline" in invocation.split(), command != "fetch")
                self.assertIn("--target $CARGO_TARGET_NAME", invocation)
        self.assertEqual(re.findall(r"^\tcargo (.*)$", build, re.M),
                         ['"$@" || _nekoport_cargo_status=$?'])
        wrapper = build.split("nekoport_rav1e_cargo() {\n", 1)[1].split("\n}\n", 1)[0]
        self.assertEqual(wrapper.count("nekoport_rav1e_source_guard check"), 2)
        before, after = wrapper.split('\tcargo "$@" || _nekoport_cargo_status=$?\n')
        self.assertIn("nekoport_rav1e_source_guard check", before)
        self.assertLess(after.index("nekoport_rav1e_source_guard check"),
                        after.index('[ "$_nekoport_cargo_status" -eq 0 ]'))
        self.assertIn("termux_error_exit", after)
        for forbidden in ("cargo update", "cargo generate-lockfile", "cargo vendor",
                          "CARGO_HOME=", ".cargo/config", "source.crates-io"):
            self.assertNotIn(forbidden, build)
        original = self.original["packages/librav1e/build.sh"]
        self.assertEqual(build.split("\tcd target/", 1)[1], original.split("\tcd target/", 1)[1])
        for line in ("\ttermux_setup_rust\n", "\ttermux_setup_cargo_c\n",
                     "\texport CARGO_BUILD_TARGET=$CARGO_TARGET_NAME\n", "\tunset CFLAGS\n"):
            self.assertEqual(build.count(line), original.count(line))


class ApplyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.container = Path(temporary.name)
        self.root = self.container / "checkout"
        self.root.mkdir()
        write_files(self.root)
        self.unrelated = self.root / "packages/libxml2/build.sh"
        self.unrelated.parent.mkdir()
        self.unrelated.write_bytes(b"unrelated bytes\r\n")

    def test_apply_only_builds_and_complete_per_file_tree_and_source_evidence_digests(self):
        before = file_bytes(self.root)
        expected = variant.transform(selected_files())
        evidence = variant.apply_variant(self.root)
        after = file_bytes(self.root)
        changed = ["packages/" + name + "/build.sh" for name in variant.NAMES]
        self.assertEqual(set(before), set(after))
        self.assertEqual({path for path in before if before[path] != after[path]}, set(changed))
        self.assertEqual(evidence["changedFiles"], changed)
        self.assertEqual(evidence["names"], list(variant.NAMES))
        self.assertEqual(evidence["termuxCommitRequired"], "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645")
        self.assertEqual(evidence["variantId"], variant.VARIANT_ID)
        self.assertEqual(evidence["deletedSubpackages"], [])
        self.assertEqual(evidence["verification"], "candidate")
        for key in ("deviceTested", "sourceDependencyAllowlistChanged", "targetRepositoryGuardChanged",
                    "hostToolSetupChanged", "sourceOfferComplete", "legalApproval"):
            self.assertIs(evidence[key], False, key)
        self.assertEqual(set(evidence["files"]), EXPECTED_MANIFEST)
        for path in EXPECTED_MANIFEST:
            self.assertEqual(evidence["files"][path], {
                "beforeSha256": sha(before[path]), "afterSha256": sha(expected[path].encode())})
            self.assertEqual(after[path], expected[path].encode())
        for name in variant.NAMES:
            self.assertEqual(evidence["sourceRecipes"][name], {
                "beforeSha256": EXPECTED_TREES[name],
                "afterSha256": independent_recipe_digest(expected, name)})
        encoded = json.dumps(evidence["sourceEvidence"], sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(evidence["sourceEvidenceSha256"], sha(encoded))
        self.assertIn("sorted keys", evidence["sourceEvidenceDigestEncoding"])
        self.assertEqual(evidence["sourceEvidence"], variant.SOURCE_EVIDENCE)
        self.assertEqual(evidence["reviewNotes"], list(variant.REVIEW_NOTES))
        self.assertFalse(evidence["sourceEvidence"]["libandroid-selinux"]["staticLibsepolRelinkingMaterialsArranged"])
        self.assertTrue(evidence["sourceEvidence"]["libandroid-selinux"]["workingTreeSymlinkTargetsValidatedByBuildGuard"])
        self.assertFalse(evidence["sourceEvidence"]["librav1e"]["dependencySourceArchiveArranged"])
        json.dumps(evidence)
        with self.assertRaisesRegex(ValueError, "already applied"):
            variant.apply_variant(self.root)
        self.assertEqual(file_bytes(self.root), after)

    def test_select_one_then_other_unselected_tree_not_read_or_modified(self):
        for name in variant.NAMES:
            before = file_bytes(self.root)
            evidence = variant.apply_variant(self.root, names=(name,))
            after = file_bytes(self.root)
            path = "packages/" + name + "/build.sh"
            self.assertEqual({p for p in before if before[p] != after[p]}, {path})
            self.assertEqual(evidence["changedFiles"], [path])
            self.assertEqual(set(evidence["sourceRecipes"]), {name})
            self.assertEqual(set(evidence["sourceEvidence"]), {name})
            self.assertEqual(set(evidence["files"]), set(selected_files((name,))))

    def test_unselected_missing_recipe_and_unrelated_symlink_are_out_of_scope(self):
        only = self.container / "only-rav1e"
        only.mkdir()
        write_files(only, selected_files(("librav1e",)))
        (only / "unrelated-link").symlink_to(self.unrelated)
        evidence = variant.apply_variant(only, names=("librav1e",))
        self.assertEqual(evidence["names"], ["librav1e"])
        self.assertEqual(self.unrelated.read_bytes(), b"unrelated bytes\r\n")

    def test_missing_extra_invalid_utf8_or_any_tree_drift_prevents_all_writes(self):
        path = self.root / "packages/librav1e/rav1e.subpackage.sh"
        original = path.read_bytes()
        for changed in (None, original + b"\n", b"\xff"):
            if changed is None:
                path.unlink()
            else:
                path.write_bytes(changed)
            before = file_bytes(self.root)
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                variant.apply_variant(self.root)
            self.assertEqual(file_bytes(self.root), before)
            path.write_bytes(original)
        extra = self.root / "packages/librav1e/nested/extra"
        extra.parent.mkdir()
        extra.write_bytes(b"extra")
        before = file_bytes(self.root)
        with self.assertRaisesRegex(ValueError, "manifest"):
            variant.apply_variant(self.root)
        self.assertEqual(file_bytes(self.root), before)

    def test_invalid_names_never_write(self):
        before = file_bytes(self.root)
        for names in ((), ("bad",), "librav1e", ("librav1e", "librav1e")):
            with self.subTest(names=names), self.assertRaises(ValueError):
                variant.apply_variant(self.root, names=names)
        self.assertEqual(file_bytes(self.root), before)

    def test_full_tree_prewrite_recheck_fails_before_first_write(self):
        before = file_bytes(self.root)
        actual_reader = variant._read_recipes
        calls = []
        def changed_reader(root, names):
            files = actual_reader(root, names)
            calls.append(True)
            if len(calls) == 2:
                files["packages/librav1e/rav1e.subpackage.sh"] += "\n"
            return files
        with patch.object(variant, "_read_recipes", side_effect=changed_reader):
            with self.assertRaisesRegex(ValueError, "preflight"):
                variant.apply_variant(self.root)
        self.assertEqual(len(calls), 2)
        self.assertEqual(file_bytes(self.root), before)

    def test_checkout_and_ancestor_symlinks_rejected(self):
        alias = self.container / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        ancestor = self.container / "parent-alias"
        ancestor.symlink_to(self.container, target_is_directory=True)
        before = file_bytes(self.root)
        for checkout in (alias, ancestor / "checkout"):
            with self.subTest(checkout=checkout), self.assertRaisesRegex(ValueError, "symlink"):
                variant.apply_variant(checkout)
        self.assertEqual(file_bytes(self.root), before)

    def test_symlink_at_packages_recipe_regular_file_and_nested_dir_rejected(self):
        # Independent temporary copies avoid following links in test snapshots.
        targets = ("packages", "packages/librav1e", "packages/librav1e/build.sh",
                   "packages/libandroid-selinux/termux_build.h")
        for index, relative in enumerate(targets):
            checkout = self.container / ("links-" + str(index))
            checkout.mkdir()
            write_files(checkout)
            path = checkout / relative
            outside = self.container / ("moved-" + str(index))
            path.rename(outside)
            path.symlink_to(outside, target_is_directory=outside.is_dir())
            saved = file_bytes(outside) if outside.is_dir() else outside.read_bytes()
            with self.subTest(relative=relative), self.assertRaisesRegex(ValueError, "symlink"):
                variant.apply_variant(checkout)
            self.assertEqual(file_bytes(outside) if outside.is_dir() else outside.read_bytes(), saved)
        nested = self.root / "packages/librav1e/nested-link"
        nested.symlink_to(self.container, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            variant.apply_variant(self.root)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "mkfifo unavailable; special-file test skipped")
    def test_special_files_rejected_without_reading_or_writing(self):
        fifo = self.root / "packages/librav1e/extra-fifo"
        os.mkfifo(fifo)
        before = (self.root / "packages/libandroid-selinux/build.sh").read_bytes()
        with self.assertRaisesRegex(ValueError, "special"):
            variant.apply_variant(self.root)
        self.assertEqual((self.root / "packages/libandroid-selinux/build.sh").read_bytes(), before)


class SelinuxGuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "source"
        self.root.mkdir()
        (self.root / ".git").mkdir()
        (self.root / ".git/marker").write_bytes(b"untrusted cache marker")
        self.files = {"a": b"a", "b": b"z", "back\\slash\nnewline": b"odd filename\x00"}
        for name, data in self.files.items():
            (self.root / name).write_bytes(data)
        self.ns = load_guard(variant.SELINUX_GUARD_PYTHON)
        # Independent explicit sha256sum lines for this tiny source fixture.
        lines = [sha(b"a").encode() + b"  ./a\n", sha(b"z").encode() + b"  ./b\n",
                 b"\\" + sha(b"odd filename\x00").encode() + b"  ./back\\\\slash\\nnewline\n"]
        self.expected = sha(b"".join(sorted(lines)))
        self.ns["EXPECTED_SHA256"] = self.expected
        self.ns["EXPECTED_SYMLINKS"] = {}

    def git_result(self, args, **kwargs):
        self.assertEqual(args[:2], ["git", "--no-replace-objects"])
        self.assertEqual(args[2:6], ["-C", str(self.root), "rev-parse", "--verify"])
        return (self.ns["EXPECTED_COMMIT"] if args[-1] == "HEAD" else self.ns["EXPECTED_TREE"]).encode() + b"\n"

    def validate(self):
        with patch.object(self.ns["subprocess"], "check_output", side_effect=self.git_result) as git:
            self.ns["validate_selinux"](self.root)
            self.assertEqual([call.args[0][-1] for call in git.call_args_list], ["HEAD", "HEAD^{tree}"])

    def test_exact_upstream_sha256sum_escaping_full_line_sort_and_git_exclusion(self):
        self.assertEqual(self.ns["source_digest"](self.root), self.expected)
        (self.root / "nested/.git").mkdir(parents=True)
        (self.root / "nested/.git/ignored").write_bytes(b"ignored")
        (self.root / "link").symlink_to(self.root / "a")
        self.assertEqual(self.ns["source_digest"](self.root), self.expected)
        self.ns["EXPECTED_SYMLINKS"] = {"link": str(self.root / "a")}
        self.assertEqual(self.ns["source_symlinks"](self.root), self.ns["EXPECTED_SYMLINKS"])
        self.validate()
        # No trusted-marker fast path: the full digest is recomputed each call.
        self.validate()

    def test_expected_symlink_target_is_checked_each_time_even_when_regular_digest_matches(self):
        link = self.root / "known-link"
        self.ns["EXPECTED_SYMLINKS"] = {"known-link": "a"}
        link.symlink_to("a")
        self.validate()
        for target in ("b", "does-not-exist", str(self.root / "a")):
            link.unlink()
            link.symlink_to(target)
            self.assertEqual(self.ns["source_digest"](self.root), self.expected)
            with self.subTest(target=target), patch.object(
                    self.ns["subprocess"], "check_output", side_effect=self.git_result):
                with self.assertRaisesRegex(SystemExit, "symlink paths/targets changed"):
                    self.ns["validate_selinux"](self.root)
        link.unlink()
        for replacement in ("missing", "directory"):
            if replacement == "directory":
                link.mkdir()
            with self.subTest(replacement=replacement), patch.object(
                    self.ns["subprocess"], "check_output", side_effect=self.git_result):
                with self.assertRaisesRegex(SystemExit, "symlink paths/targets changed"):
                    self.ns["validate_selinux"](self.root)

    def test_extra_file_broken_and_directory_symlinks_fail_without_following_them(self):
        target_dir = self.root.parent / "outside-directory"
        target_dir.mkdir()
        (target_dir / "outside-bytes").write_bytes(b"never traversed or hashed")
        for name, target, is_directory in (
                ("extra-file-link", "a", False),
                ("extra-broken-link", "absent", False),
                ("extra-directory-link", str(target_dir), True),
                (".git-extra", str(target_dir), True)):
            link = self.root / name
            link.symlink_to(target, target_is_directory=is_directory)
            self.assertEqual(self.ns["source_digest"](self.root), self.expected)
            self.assertEqual(self.ns["source_symlinks"](self.root), {name: target})
            with self.subTest(name=name), patch.object(
                    self.ns["subprocess"], "check_output", side_effect=self.git_result):
                with self.assertRaisesRegex(SystemExit, "symlink paths/targets changed"):
                    self.ns["validate_selinux"](self.root)
            link.unlink()
        # A normal source directory replaced by a directory link must also be
        # rejected, even when it contained no ordinary files to change the SHA.
        directory = self.root / "replaced-directory"
        directory.mkdir()
        self.validate()
        directory.rmdir()
        directory.symlink_to(target_dir, target_is_directory=True)
        with patch.object(self.ns["subprocess"], "check_output", side_effect=self.git_result):
            with self.assertRaisesRegex(SystemExit, "symlink paths/targets changed"):
                self.ns["validate_selinux"](self.root)

    def test_head_or_git_tree_drift_fail_even_with_matching_content(self):
        for revision in ("HEAD", "HEAD^{tree}"):
            def output(args, **kwargs):
                return b"0" * 40 + b"\n" if args[-1] == revision else self.git_result(args, **kwargs)
            with self.subTest(revision=revision), patch.object(
                    self.ns["subprocess"], "check_output", side_effect=output):
                with self.assertRaisesRegex(SystemExit, "HEAD changed|tree changed"):
                    self.ns["validate_selinux"](self.root)

    def test_cache_marker_cannot_bless_modified_missing_or_extra_ordinary_file(self):
        self.validate()
        (self.root / ".git/marker").write_text("pinned commit and SHA256 still match", encoding="utf-8")
        a = self.root / "a"
        for changed in (b"modified", None):
            if changed is None:
                a.unlink()
            else:
                a.write_bytes(changed)
            with self.subTest(changed=changed), patch.object(
                    self.ns["subprocess"], "check_output", side_effect=self.git_result):
                with self.assertRaisesRegex(SystemExit, "source checksum changed"):
                    self.ns["validate_selinux"](self.root)
            a.write_bytes(self.files["a"])
        (self.root / "untracked-ordinary").write_bytes(b"must also be hashed")
        with patch.object(self.ns["subprocess"], "check_output", side_effect=self.git_result):
            with self.assertRaisesRegex(SystemExit, "source checksum changed"):
                self.ns["validate_selinux"](self.root)

    def test_source_or_git_directory_symlink_rejected(self):
        alias = self.root.parent / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(SystemExit, "real directory"):
            self.ns["validate_selinux"](alias)
        gitdir = self.root / ".git"
        real = self.root.parent / "real-git"
        gitdir.rename(real)
        gitdir.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(SystemExit, "real directory"):
            self.ns["validate_selinux"](self.root)


class Rav1eGuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.cache = self.root / "cache"
        self.source.mkdir()
        self.cache.mkdir()
        self.files = {"Cargo.lock": b"original lock\n", "LICENSE": b"actual license\n",
                      "PATENTS": b"actual patents grant\n"}
        for name, data in self.files.items():
            (self.source / name).write_bytes(data)
        self.ns = load_guard(variant.RAV1E_GUARD_PYTHON)
        self.ns["EXPECTED"] = {name: sha(data) for name, data in self.files.items()}
        self.snapshot = self.cache / self.ns["SNAPSHOT_NAME"]
        self.lock = self.source / "Cargo.lock"

    def invoke(self, mode="check"):
        self.ns["guard_rav1e"](mode, self.source, self.cache)

    def test_snapshot_keeps_original_bytes_and_existing_snapshot_is_never_replaced(self):
        self.invoke("snapshot")
        first_stat = self.snapshot.stat()
        self.invoke("snapshot")
        self.invoke()
        self.assertEqual(self.snapshot.read_bytes(), self.files["Cargo.lock"])
        self.assertEqual(self.snapshot.stat().st_mtime_ns, first_stat.st_mtime_ns)
        self.assertEqual(self.snapshot.stat().st_ino, first_stat.st_ino)

    def test_before_or_after_cargo_lock_drift_fails_restores_and_never_updates_snapshot(self):
        self.invoke("snapshot")
        for changed in (b"cargo rewrote lock\n", None):
            if changed is None:
                self.lock.unlink()
            else:
                self.lock.write_bytes(changed)
            with self.subTest(changed=changed), self.assertRaisesRegex(SystemExit, "restored original bytes"):
                self.invoke()
            self.assertEqual(self.lock.read_bytes(), self.files["Cargo.lock"])
            self.assertEqual(self.snapshot.read_bytes(), self.files["Cargo.lock"])
            self.invoke()

    def test_initial_lock_and_all_notice_drift_rejected_before_snapshot_creation(self):
        for name in self.files:
            path = self.source / name
            path.write_bytes(self.files[name] + b"drift")
            with self.subTest(name=name), self.assertRaisesRegex(SystemExit, "pinned checksum"):
                self.invoke("snapshot")
            self.assertFalse(self.snapshot.exists())
            path.write_bytes(self.files[name])

    def test_notice_drift_is_rechecked_on_every_cargo_guard_call(self):
        self.invoke("snapshot")
        for name in ("LICENSE", "PATENTS"):
            path = self.source / name
            path.write_bytes(b"tampered")
            with self.subTest(name=name), self.assertRaisesRegex(SystemExit, "pinned checksum"):
                self.invoke()
            self.assertEqual(self.snapshot.read_bytes(), self.files["Cargo.lock"])
            self.assertEqual(self.lock.read_bytes(), self.files["Cargo.lock"])
            path.write_bytes(self.files[name])

    def test_corrupt_snapshot_is_not_trusted_to_bless_or_overwrite_lock(self):
        self.invoke("snapshot")
        self.snapshot.write_bytes(b"corrupt saved lock")
        for mode in ("snapshot", "check"):
            with self.subTest(mode=mode), self.assertRaisesRegex(SystemExit, "pinned checksum"):
                self.invoke(mode)
            self.assertEqual(self.lock.read_bytes(), self.files["Cargo.lock"])
            self.assertEqual(self.snapshot.read_bytes(), b"corrupt saved lock")

    def test_missing_snapshot_is_not_regenerated_by_check(self):
        with self.assertRaisesRegex(SystemExit, "regular"):
            self.invoke()
        self.assertFalse(self.snapshot.exists())
        self.assertEqual(self.lock.read_bytes(), self.files["Cargo.lock"])

    def test_snapshot_mode_cannot_refresh_from_new_source_lock(self):
        self.invoke("snapshot")
        self.lock.write_bytes(b"new resolved dependency lock")
        with self.assertRaisesRegex(SystemExit, "pinned checksum"):
            self.invoke("snapshot")
        self.assertEqual(self.snapshot.read_bytes(), self.files["Cargo.lock"])

    def test_symlink_lock_notice_or_snapshot_never_writes_through_target(self):
        for name in self.files:
            path = self.source / name
            outside = self.root / (name + ".outside")
            path.rename(outside)
            path.symlink_to(outside)
            with self.subTest(name=name), self.assertRaisesRegex(SystemExit, "regular"):
                self.invoke("snapshot")
            self.assertEqual(outside.read_bytes(), self.files[name])
            path.unlink()
            outside.rename(path)
        self.invoke("snapshot")
        outside = self.root / "snapshot.outside"
        self.snapshot.rename(outside)
        self.snapshot.symlink_to(outside)
        for mode in ("snapshot", "check"):
            with self.subTest(mode=mode), self.assertRaisesRegex(SystemExit, "regular"):
                self.invoke(mode)
        self.assertEqual(outside.read_bytes(), self.files["Cargo.lock"])

    def test_post_cargo_symlink_lock_rejected_and_original_snapshot_retained(self):
        self.invoke("snapshot")
        outside = self.root / "outside"
        outside.write_bytes(b"do not overwrite")
        self.lock.unlink()
        self.lock.symlink_to(outside)
        with self.assertRaisesRegex(SystemExit, "non-regular"):
            self.invoke()
        self.assertEqual(outside.read_bytes(), b"do not overwrite")
        self.assertEqual(self.snapshot.read_bytes(), self.files["Cargo.lock"])

    def test_unknown_mode_or_symlink_directory_rejected(self):
        with self.assertRaisesRegex(SystemExit, "unknown"):
            self.invoke("update")
        alias = self.root / "alias"
        alias.symlink_to(self.cache, target_is_directory=True)
        with self.assertRaisesRegex(SystemExit, "real source/cache"):
            self.ns["guard_rav1e"]("snapshot", self.source, alias)


class OptionalFixedIntegrationTests(unittest.TestCase):
    def test_actual_complete_fixed_recipe_trees_not_reverse_generated_fixture(self):
        if not FIXED_CHECKOUT.is_dir():
            self.skipTest("fixed Termux c4325fc tree absent; real-tree integration NOT verified")
        files = variant._read_recipes(FIXED_CHECKOUT, variant.NAMES)
        self.assertEqual(files, selected_files())
        self.assertEqual(set(files), EXPECTED_MANIFEST)
        for name in variant.NAMES:
            self.assertEqual(independent_recipe_digest(files, name), EXPECTED_TREES[name])
        after = variant.transform(files)
        self.assertEqual({path for path in files if files[path] != after[path]},
                         {"packages/" + name + "/build.sh" for name in variant.NAMES})

    def test_actual_selinux_source_ordinary_files_and_published_evidence(self):
        if not SELINUX_SOURCE.is_dir() or not SELINUX_EVIDENCE.is_file():
            self.skipTest("fixed SELinux source/evidence absent; source integration NOT verified")
        evidence = json.loads(SELINUX_EVIDENCE.read_text(encoding="utf-8"))
        self.assertEqual(evidence["commit"], variant.SELINUX_COMMIT)
        self.assertEqual(evidence["gitTree"], variant.SELINUX_TREE)
        self.assertEqual(evidence["commitDate"], "2023-05-13")
        self.assertEqual(evidence["termuxGitSourceSha256"], variant.SELINUX_SOURCE_SHA256)
        self.assertEqual(evidence["fileCount"], 1906)
        guard = load_guard(variant.SELINUX_GUARD_PYTHON)
        self.assertEqual(guard["source_digest"](SELINUX_SOURCE), variant.SELINUX_SOURCE_SHA256)
        self.assertEqual(guard["source_symlinks"](SELINUX_SOURCE), guard["EXPECTED_SYMLINKS"])
        # This independently supplied directory may be an extracted Gitiles
        # tree without .git; do not present manifest fields as HEAD validation.
        regular_count = 0
        symlinks = {}
        for item in evidence["manifest"]:
            path = SELINUX_SOURCE / item["path"]
            with self.subTest(path=item["path"]):
                if item.get("type") == "symlink":
                    self.assertTrue(path.is_symlink())
                    self.assertTrue(stat.S_ISLNK(path.lstat().st_mode))
                    self.assertEqual(os.readlink(path), item["target"])
                    self.assertNotIn("sha256", item)
                    symlinks[item["path"]] = item["target"]
                else:
                    self.assertNotIn("type", item)
                    self.assertFalse(path.is_symlink())
                    self.assertTrue(stat.S_ISREG(path.lstat().st_mode))
                    self.assertEqual(stat.S_IMODE(path.lstat().st_mode), int(item["mode"], 8))
                    self.assertEqual(sha(path.read_bytes()), item["sha256"])
                    regular_count += 1
        # fileCount is ordinary files, not total manifest entries: symlinks
        # must not be counted as regular or hashed by dereferencing a target.
        self.assertEqual(regular_count, evidence["fileCount"])
        self.assertEqual(regular_count, 1906)
        self.assertEqual(len(evidence["manifest"]), 1907)
        self.assertEqual(symlinks, {"python/audit2allow/audit2why": "audit2allow"})

    def test_actual_rav1e_extracted_lock_notices_and_archive_evidence(self):
        needed = [RAV1E_SOURCE / name for name in ("Cargo.lock", "LICENSE", "PATENTS", "evidence.json")]
        if not all(path.is_file() for path in needed):
            self.skipTest("fixed rav1e extracted files/evidence absent; source integration NOT verified")
        evidence = json.loads((RAV1E_SOURCE / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["sourceUrl"], "https://github.com/xiph/rav1e/archive/refs/tags/v0.8.1.tar.gz")
        self.assertEqual(evidence["sourceSha256"], variant.RAV1E_SOURCE_SHA256)
        self.assertEqual(evidence["bytes"], 3040879)
        actual = {entry["path"]: entry for entry in evidence["files"]}
        guard = load_guard(variant.RAV1E_GUARD_PYTHON)
        for name, expected in guard["EXPECTED"].items():
            path = RAV1E_SOURCE / name
            self.assertFalse(path.is_symlink())
            self.assertEqual(sha(path.read_bytes()), expected)
            self.assertEqual(actual[name]["sha256"], expected)
            self.assertEqual(actual[name]["bytes"], path.stat().st_size)
        self.assertFalse(evidence["deviceTested"])


if __name__ == "__main__":
    unittest.main()
