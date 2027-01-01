#!/usr/bin/env python3
"""Offline recipe/guard tests. No native build, download or credentials.

The module embeds the actual, fully read fixed recipe originals, not a reverse
transform. The integration class additionally compares EVERY embedded original
against the fixed checkout (or NEKOPORT_TERMUX_FIXTURE). Missing external fixture
is a reported skip; pure fail-closed tests still run from the embedded originals.
Framework regression tests source fixed Bash function definitions with all
filesystem-mutating commands mocked, in temporary fake host/build directories.
They do not invoke the build-package entry point, a compiler or a downloader.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import mariadb_variant as variant
import prepare


EXPECTED_NAMES = {
    "build.sh", "CMakeLists.txt.patch", "client-CMakeLists.txt.patch",
    "cmake-install_layout.cmake.patch",
    "cmake-mariadb_connector_c.cmake.patch.beforehostbuild",
    "libmariadb-mariadb_config-mariadb_config.c.patch", "my_rdtsc.h.patch",
    "plugin-disks-information_schema_disks.cc.patch",
    "scripts-mysql_install_db.sh.patch", "support-files.patch",
    "tpool-tpool_generic.cc.patch",
}
ORIGINAL_FILES = dict(variant.PINNED_FILES)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_recipe(root, files=ORIGINAL_FILES):
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def tree_bytes(directory):
    """Include unrelated files when checking apply's narrowly bounded effects."""
    return {p.relative_to(directory).as_posix(): p.read_bytes()
            for p in directory.rglob("*") if p.is_file() and not p.is_symlink()}


class MariaDBTransformTests(unittest.TestCase):
    def setUp(self):
        self.original = dict(ORIGINAL_FILES)
        self.after = variant.transform(self.original)
        self.build = self.after[variant.BUILD_PATH]

    def test_complete_original_manifest_and_only_build_changes(self):
        self.assertEqual(set(self.original), {variant.RECIPE_PATH + n for n in EXPECTED_NAMES})
        self.assertEqual(len(self.original), 11)
        self.assertEqual(self.original, ORIGINAL_FILES)
        self.assertIsNot(self.after, self.original)
        self.assertEqual(set(self.after), set(self.original))
        self.assertEqual([p for p in self.original if self.original[p] != self.after[p]],
                         [variant.BUILD_PATH])
        for path in self.original:
            if path != variant.BUILD_PATH:
                with self.subTest(path=path):
                    self.assertEqual(self.after[path].encode(), self.original[path].encode())

    def test_wrong_input_types_missing_extra_and_nontext_rejected(self):
        for value in (None, [], "build.sh", b"build.sh"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                variant.transform(value)
        for name in self.original:
            missing = dict(self.original)
            del missing[name]
            with self.subTest(missing=name), self.assertRaisesRegex(ValueError, "manifest"):
                variant.transform(missing)
        for extra in ("packages/mariadb/extra.patch", "packages/mariadb/nested/new",
                      "packages/libxml2/build.sh", "../build.sh"):
            files = dict(self.original, **{extra: ""})
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "manifest"):
                variant.transform(files)
        for value in (None, b"not text", 42):
            files = dict(self.original)
            files[variant.BUILD_PATH] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                variant.transform(files)

    def test_every_file_full_byte_context_drift_and_repeat_rejected(self):
        for name in self.original:
            for changed in (self.original[name] + "\n", self.original[name].replace("\n", "\r\n")):
                files = dict(self.original)
                files[name] = changed
                snapshot = dict(files)
                with self.subTest(path=name), self.assertRaisesRegex(ValueError, "pinned"):
                    variant.transform(files)
                self.assertEqual(files, snapshot)
        with self.assertRaisesRegex(ValueError, "already applied"):
            variant.transform(self.after)

    def test_target_fmt_is_explicit_build_only_and_system(self):
        target = self.build.split('TERMUX_PKG_EXTRA_CONFIGURE_ARGS="\n', 1)[1].split('\n"', 1)[0]
        self.assertIn('TERMUX_PKG_BUILD_DEPENDS="fmt"\n', self.build)
        depends = next(line for line in self.build.splitlines() if line.startswith("TERMUX_PKG_DEPENDS="))
        self.assertNotIn('"fmt', depends)
        self.assertNotIn(", fmt", depends)
        self.assertEqual(target.count("-DWITH_LIBFMT=system"), 1)
        self.assertIn("-DLIBFMT_INCLUDE_DIR=$TERMUX_PREFIX/include", target)
        self.assertIn("-DNOT_FOR_DISTRIBUTION=OFF", target)
        self.assertNotIn("WITH_LIBFMT=auto", target)
        self.assertNotIn("WITH_LIBFMT=bundled", target)
        self.assertNotIn("host-fmt", target)
        self.assertIn("-DHAVE_SYSTEM_LIBFMT_EXITCODE=0", target)

    def test_host_fmt_fixed_source_header_only_and_no_target_elf(self):
        host = self.build.split("termux_step_host_build() {\n", 1)[1].split("\n}\n", 1)[0]
        self.assertEqual(host.count("termux_download"), 1)
        self.assertIn('"https://github.com/fmtlib/fmt/archive/refs/tags/12.2.1.tar.gz"', host)
        self.assertIn('"449374d74f31b67796dece454d59b93e6f1538efcce0e9ac78000c98142c139e"', host)
        self.assertIn("$TERMUX_PKG_CACHEDIR/nekoport-host-fmt-12.2.1.tar.gz", host)
        self.assertIn("$TERMUX_PKG_HOSTBUILD_DIR/nekoport-host-fmt", host)
        self.assertIn('tar -xf "$_fmt_archive" -C "$_fmt_source" --strip-components=1', host)
        self.assertIn('"$_fmt_source/LICENSE"', host)
        self.assertIn('"$_fmt_source/include/fmt/args.h"', host)
        self.assertIn("-DWITH_LIBFMT=system", host)
        self.assertIn('-DLIBFMT_INCLUDE_DIR="$_fmt_source/include"', host)
        self.assertIn("-DNOT_FOR_DISTRIBUTION=OFF", host)
        self.assertIn("-DWITH_SSL=bundled", host)
        self.assertIn("import_executables", host)
        self.assertNotIn("$TERMUX_PREFIX", host)
        for forbidden in (".so", ".a ", "-lfmt", "FMT_HEADER_ONLY=OFF", "HAVE_SYSTEM_LIBFMT=1",
                          "HAVE_SYSTEM_LIBFMT_EXITCODE", "curl ", "wget ", "URL_MD5", "rm "):
            self.assertNotIn(forbidden, host)

    def test_private_host_path_precedes_expansion_and_marker_is_overridden_in_hook(self):
        self.assertIn(variant.HOSTBUILD_RECIPE_SETUP, self.build)
        setup = self.build.index('TERMUX_PKG_HOSTBUILD_DIR="')
        self.assertLess(setup, self.build.index('TERMUX_PKG_EXTRA_CONFIGURE_ARGS="'))
        self.assertLess(setup, self.build.index('-DIMPORT_EXECUTABLES='))
        suffix = variant.HOSTBUILD_SUFFIX
        # Match the exact idempotent shell suffix expression, not an append.
        self.assertIn('TERMUX_PKG_HOSTBUILD_DIR="${TERMUX_PKG_HOSTBUILD_DIR%' + suffix + '}'
                      + suffix + '"', self.build)
        self.assertIn('if [ "${TERMUX_CONTINUE_BUILD:-false}" != "false" ]; then',
                      variant.HOSTBUILD_RECIPE_SETUP)
        self.assertIn('if [ -e "$TERMUX_PKG_HOSTBUILD_DIR" ] || [ -L "$TERMUX_PKG_HOSTBUILD_DIR" ]; then',
                      variant.HOSTBUILD_RECIPE_SETUP)
        self.assertLess(variant.HOSTBUILD_RECIPE_SETUP.index('TERMUX_PKG_HOSTBUILD_DIR="'),
                        variant.HOSTBUILD_RECIPE_SETUP.index('if [ -e '))
        self.assertIn('"${FUNCNAME[1]:-}" == "termux_step_start_build"',
                      variant.HOSTBUILD_RECIPE_SETUP)
        self.assertIn('"${BASH_SOURCE[0]}" == "${TERMUX_PKG_BUILDER_SCRIPT:-}"',
                      variant.HOSTBUILD_RECIPE_SETUP)
        hook = variant.POST_GET_SOURCE
        marker = ('TERMUX_HOSTBUILD_MARKER="$TERMUX_PKG_HOSTBUILD_DIR/'
                  'TERMUX_BUILT_FOR_${TERMUX_PKG_VERSION}_' + variant.VARIANT_ID + '"')
        self.assertIn(marker, hook)
        self.assertLess(hook.index(marker), hook.index('python3 -'))
        self.assertIn('"$TERMUX_PKG_HOSTBUILD_DIR"', hook)
        self.assertIn('"${TERMUX_CONTINUE_BUILD:-false}"', hook)
        self.assertIn('|| termux_error_exit', hook)
        self.assertNotIn("rm ", variant.HOSTBUILD_RECIPE_SETUP + hook)

    def test_all_original_config_features_ssl_sql_auth_and_paths_preserved(self):
        def target_args(build):
            return build.split('TERMUX_PKG_EXTRA_CONFIGURE_ARGS="\n', 1)[1].split('\n"', 1)[0].splitlines()
        old = self.original[variant.BUILD_PATH]
        added = {"-DWITH_LIBFMT=system", "-DLIBFMT_INCLUDE_DIR=$TERMUX_PREFIX/include",
                 "-DNOT_FOR_DISTRIBUTION=OFF"}
        self.assertEqual([line for line in target_args(self.build) if line not in added], target_args(old))
        # In particular nothing new is turned off to avoid fmt, AWS, XML or SSL.
        self.assertIn("-DWITH_SSL=system", target_args(self.build))
        self.assertIn("-DENABLED_LOCAL_INFILE=ON", target_args(self.build))
        self.assertIn("-DWITH_INNODB_LZ4=ON", target_args(self.build))
        self.assertIn("-DWITH_INNODB_LZMA=ON", target_args(self.build))
        self.assertIn("-DWITH_EXTRA_CHARSETS=complex", target_args(self.build))
        self.assertEqual(self.build.split("termux_step_pre_configure()", 1)[1].split(
            "termux_step_create_debscripts()", 1)[0], old.split("termux_step_pre_configure()", 1)[1].split(
            "termux_step_create_debscripts()", 1)[0])
        # Auth/init source patches, including all original SQL handling, are untouched.
        self.assertEqual(self.after[variant.RECIPE_PATH + "scripts-mysql_install_db.sh.patch"],
                         self.original[variant.RECIPE_PATH + "scripts-mysql_install_db.sh.patch"])
        for forbidden in ("--force", "--skip-test-db", "--no-defaults", "--skip-grant-tables"):
            self.assertNotIn(forbidden, self.build)

    def test_main_source_version_revision_checksum_and_license_unchanged(self):
        old = self.original[variant.BUILD_PATH]
        for field in ("TERMUX_PKG_VERSION", "TERMUX_PKG_REVISION", "TERMUX_PKG_SHA256",
                      "TERMUX_PKG_SRCURL", "TERMUX_PKG_LICENSE", "TERMUX_PKG_DEPENDS",
                      "TERMUX_PKG_SERVICE_SCRIPT"):
            before = [line for line in old.splitlines() if line.startswith(field + "=")]
            after = [line for line in self.build.splitlines() if line.startswith(field + "=")]
            self.assertEqual(after, before, field)
        self.assertIn("097bf3b7692ebbe8106a854af4ada1f4ecb0759c93ebd946b536fe9ef78eaa7a", self.build)

    def test_postinst_only_is_inert_and_never_initializes_datadir(self):
        postinst = self.build.split("termux_step_create_debscripts() {\n", 1)[1]
        self.assertIn("'#!/bin/sh' 'exit 0' > postinst", postinst)
        self.assertIn("chmod 0755 postinst", postinst)
        for forbidden in ("mariadb-install-db", "--auth-root", "var/lib/mysql", "mkdir", "--force"):
            self.assertNotIn(forbidden, postinst)

    def test_no_fallback_rewrite_keeps_complete_system_probe_and_rejects_auto(self):
        guarded = variant.NO_DOWNLOAD_LIBFMT
        before_probe = variant.UPSTREAM_LIBFMT.split("MACRO (CHECK_LIBFMT)", 1)[1]
        after_probe = guarded.split("MACRO (CHECK_LIBFMT)", 1)[1]
        self.assertEqual(after_probe, before_probe)
        self.assertIn("#define FMT_HEADER_ONLY 1", guarded)
        self.assertNotIn("FMT_HEADER_ONLY=OFF", guarded)
        self.assertIn('IF(NOT WITH_LIBFMT STREQUAL "system")', guarded)
        self.assertIn('MESSAGE(FATAL_ERROR "NekoPort forbids libfmt fallback downloads")', guarded)
        self.assertIn('MESSAGE(FATAL_ERROR "system libfmt library is not found or unusable")', guarded)
        for forbidden in ("http://", "https://", "URL_MD5", "ExternalProject_Add", "SET(source URL"):
            self.assertNotIn(forbidden, guarded)
        self.assertIn(variant.LIBFMT_GUARD_PYTHON, self.build)
        self.assertLess(self.build.index("termux_step_post_get_source()"),
                        self.build.index("termux_step_host_build()"))
        self.assertEqual(self.build.count("NEKOPORT_LIBFMT_PY"), 2)
        compile(variant.LIBFMT_GUARD_PYTHON, "generated-libfmt-guard", "exec")


class LibfmtSourceGuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "libfmt.cmake"
        self.host = self.root / ("host-build" + variant.HOSTBUILD_SUFFIX)

    def invoke(self, *, host=None, continued="false"):
        # Execute only our local Python file transform; never CMake or a shell.
        with patch.object(sys, "argv", ["guard", str(self.path), str(host or self.host), continued]):
            exec(compile(variant.LIBFMT_GUARD_PYTHON, "generated-libfmt-guard", "exec"), {})

    def test_exact_public_original_changes_once(self):
        self.path.write_bytes(variant.UPSTREAM_LIBFMT.encode())
        self.invoke()
        self.assertEqual(self.path.read_bytes(), variant.NO_DOWNLOAD_LIBFMT.encode())
        with self.assertRaisesRegex(SystemExit, "changed"):
            self.invoke()
        self.assertEqual(self.path.read_bytes(), variant.NO_DOWNLOAD_LIBFMT.encode())

    def test_source_whitespace_probe_download_url_and_md5_drift_fail_without_write(self):
        for changed in (variant.UPSTREAM_LIBFMT + "\n",
                        variant.UPSTREAM_LIBFMT.replace("FMT_HEADER_ONLY 1", "FMT_HEADER_ONLY 0"),
                        variant.UPSTREAM_LIBFMT.replace("12.2.0.zip", "12.2.1.zip"),
                        variant.UPSTREAM_LIBFMT.replace("URL_MD5", "URL_HASH")):
            self.path.write_bytes(changed.encode())
            with self.subTest(changed=changed[-60:]), self.assertRaisesRegex(SystemExit, "changed"):
                self.invoke()
            self.assertEqual(self.path.read_bytes(), changed.encode())

    def test_symlink_and_missing_source_rejected_without_touching_target(self):
        real = self.root / "real.cmake"
        real.write_bytes(variant.UPSTREAM_LIBFMT.encode())
        self.path.symlink_to(real)
        with self.assertRaisesRegex(SystemExit, "regular"):
            self.invoke()
        self.assertEqual(real.read_bytes(), variant.UPSTREAM_LIBFMT.encode())
        self.path.unlink()
        with self.assertRaisesRegex(SystemExit, "regular"):
            self.invoke()
        self.assertFalse(self.path.exists())

    def test_any_private_host_directory_or_marker_rejected_without_deletion(self):
        self.path.write_bytes(variant.UPSTREAM_LIBFMT.encode())
        self.host.mkdir()
        for name in (None, "TERMUX_BUILT_FOR_2:13.1.2",
                     "TERMUX_BUILT_FOR_2:13.1.2_" + variant.VARIANT_ID):
            if name:
                (self.host / name).write_text("old cached output\n")
            before = tree_bytes(self.root)
            with self.subTest(marker=name), self.assertRaisesRegex(SystemExit, "host cache"):
                self.invoke()
            self.assertEqual(tree_bytes(self.root), before)
            self.assertTrue(self.host.is_dir())

    def test_old_generic_cache_untouched_and_cannot_be_selected(self):
        self.path.write_bytes(variant.UPSTREAM_LIBFMT.encode())
        old = self.root / "host-build"
        old.mkdir()
        marker = old / "TERMUX_BUILT_FOR_2:13.1.2"
        marker.write_text("original cache\n")
        before = tree_bytes(old)
        with self.assertRaisesRegex(SystemExit, "variant-private"):
            self.invoke(host=old)
        self.assertEqual(tree_bytes(old), before)
        self.assertEqual(self.path.read_bytes(), variant.UPSTREAM_LIBFMT.encode())
        self.invoke()  # A fresh, private path may build; the old marker is irrelevant.
        self.assertEqual(tree_bytes(old), before)
        self.assertFalse(self.host.exists())  # Guard does not create/clear caches.

    def test_private_dangling_symlink_and_continued_build_rejected(self):
        self.path.write_bytes(variant.UPSTREAM_LIBFMT.encode())
        missing = self.root / "missing-host"
        self.host.symlink_to(missing, target_is_directory=True)
        with self.assertRaisesRegex(SystemExit, "host cache"):
            self.invoke()
        self.assertFalse(missing.exists())
        self.assertTrue(self.host.is_symlink())
        self.host.unlink()
        for value in ("true", "", "1"):
            with self.subTest(continued=value), self.assertRaisesRegex(SystemExit, "continued"):
                self.invoke(continued=value)
            self.assertEqual(self.path.read_bytes(), variant.UPSTREAM_LIBFMT.encode())
        self.assertFalse(self.host.exists())


class MariaDBApplyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        write_recipe(self.root)
        self.unrelated = self.root / "packages/libxml2/build.sh"
        self.unrelated.parent.mkdir(parents=True)
        self.unrelated.write_bytes(b"untouched libxml2\n")

    def test_apply_complete_per_file_tree_source_transform_evidence(self):
        before = tree_bytes(self.root)
        old_digest = prepare.digest_tree(self.root / variant.RECIPE_PATH)
        evidence = variant.apply_variant(self.root)
        after = tree_bytes(self.root)
        expected = variant.transform(ORIGINAL_FILES)
        self.assertEqual([p for p in before if before[p] != after[p]], [variant.BUILD_PATH])
        self.assertEqual(set(before), set(after))
        self.assertEqual(after[variant.BUILD_PATH], expected[variant.BUILD_PATH].encode())
        self.assertEqual(evidence["variantId"], variant.VARIANT_ID)
        self.assertEqual(evidence["termuxCommitRequired"], variant.TERMUX_COMMIT)
        self.assertEqual(evidence["changedFiles"], [variant.BUILD_PATH])
        self.assertEqual(evidence["deletedSubpackages"], [])
        self.assertEqual(evidence["runtimeRoots"], ["mariadb"])
        self.assertEqual(evidence["verification"], "candidate")
        self.assertFalse(evidence["deviceTested"])
        self.assertFalse(evidence["sourceDependencyAllowlistChanged"])
        self.assertFalse(evidence["targetRepositoryGuardChanged"])
        self.assertEqual(evidence["hostBuildDirectorySuffix"], variant.HOSTBUILD_SUFFIX)
        self.assertFalse(evidence["hostBuildCacheReuseAllowed"])
        self.assertFalse(evidence["continuedBuildAllowed"])
        self.assertEqual(set(evidence["files"]), set(ORIGINAL_FILES))
        for path in ORIGINAL_FILES:
            self.assertEqual(evidence["files"][path], {
                "beforeSha256": sha(ORIGINAL_FILES[path]),
                "afterSha256": sha(expected[path]),
            })
        self.assertEqual(evidence["sourceRecipes"], {"mariadb": {
            "beforeSha256": old_digest,
            "afterSha256": prepare.digest_tree(self.root / variant.RECIPE_PATH),
        }})
        source = evidence["auxiliarySources"][0]
        self.assertEqual(source["url"], variant.HOST_FMT_URL)
        self.assertEqual(source["sha256"], variant.HOST_FMT_SHA256)
        self.assertEqual(source["role"], "host-headers-only")
        self.assertTrue(source["sourceOfferRequiresCompleteSource"])
        self.assertFalse(source["sourceContentsVerified"])
        self.assertTrue(source["licensePath"].endswith("/nekoport-host-fmt/LICENSE"))
        cmake = evidence["sourceTransforms"]["cmake/libfmt.cmake"]
        self.assertEqual(cmake["beforeSha256"], sha(variant.UPSTREAM_LIBFMT))
        self.assertEqual(cmake["afterSha256"], sha(variant.NO_DOWNLOAD_LIBFMT))
        self.assertFalse(cmake["releaseTarContentsVerified"])
        self.assertEqual(evidence["reviewNotes"], list(variant.REVIEW_NOTES))
        json.dumps(evidence)  # All evidence is suitable for the producer's JSON.
        with self.assertRaisesRegex(ValueError, "already applied"):
            variant.apply_variant(self.root)
        self.assertEqual(tree_bytes(self.root), after)

    def test_missing_extra_drift_and_invalid_utf8_fail_before_any_write(self):
        path = self.root / variant.RECIPE_PATH / "tpool-tpool_generic.cc.patch"
        original = path.read_bytes()
        path.unlink()
        before = tree_bytes(self.root)
        with self.assertRaisesRegex(ValueError, "manifest"):
            variant.apply_variant(self.root)
        self.assertEqual(tree_bytes(self.root), before)
        path.write_bytes(original + b"\n")
        before = tree_bytes(self.root)
        with self.assertRaisesRegex(ValueError, "changed"):
            variant.apply_variant(self.root)
        self.assertEqual(tree_bytes(self.root), before)
        path.write_bytes(b"\xff")
        before = tree_bytes(self.root)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            variant.apply_variant(self.root)
        self.assertEqual(tree_bytes(self.root), before)
        path.write_bytes(original)
        extra = self.root / variant.RECIPE_PATH / "nested/unknown.patch"
        extra.parent.mkdir()
        extra.write_text("unexpected\n")
        before = tree_bytes(self.root)
        with self.assertRaisesRegex(ValueError, "manifest"):
            variant.apply_variant(self.root)
        self.assertEqual(tree_bytes(self.root), before)

    def test_file_and_dangling_symlinks_rejected(self):
        path = self.root / variant.BUILD_PATH
        before = path.read_bytes()
        real = self.root / "external-build.sh"
        real.write_bytes(before)
        path.unlink()
        path.symlink_to(real)
        with self.assertRaisesRegex(ValueError, "symlink"):
            variant.apply_variant(self.root)
        self.assertEqual(real.read_bytes(), before)
        path.unlink()
        path.symlink_to(self.root / "missing")
        with self.assertRaisesRegex(ValueError, "symlink"):
            variant.apply_variant(self.root)
        self.assertFalse((self.root / "missing").exists())

    def test_packages_recipe_and_nested_directory_symlinks_rejected(self):
        # Separate temporary trees avoid moving/deleting any real checkout path.
        for relative in ("packages", "packages/mariadb", "packages/mariadb/extra"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as location:
                root = Path(location)
                external = root / "outside"
                external.mkdir()
                link = root / relative
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(external, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, "directory|symlink"):
                    variant.apply_variant(root)
                self.assertEqual(list(external.iterdir()), [])

    def test_late_tree_change_rechecked_before_build_write(self):
        build = self.root / variant.BUILD_PATH
        original = build.read_bytes()
        real_reader = variant._read_recipe
        count = 0

        def changed(root):
            nonlocal count
            count += 1
            result = real_reader(root)
            if count == 2:
                result[variant.BUILD_PATH] += "\n"
            return result

        with patch.object(variant, "_read_recipe", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "during variant preflight"):
                variant.apply_variant(self.root)
        self.assertEqual(build.read_bytes(), original)


class PinnedMariaDBOriginalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.getenv("NEKOPORT_TERMUX_FIXTURE",
                              "/root/workspace/NekoPort-validation/termux-audit-c4325fc"))
        directory = root / variant.RECIPE_PATH
        if not directory.is_dir():
            raise unittest.SkipTest("fixed MariaDB recipe fixture unavailable; original comparison NOT run")
        cls.root = root
        cls.actual = {}
        for path in directory.rglob("*"):
            if path.is_symlink():
                raise AssertionError("fixed fixture contains unexpected symlink")
            if path.is_file():
                cls.actual[path.relative_to(root).as_posix()] = path.read_bytes().decode("utf-8")

    def test_actual_complete_fixed_original_equals_all_literal_contexts(self):
        self.assertEqual(set(self.actual), {variant.RECIPE_PATH + n for n in EXPECTED_NAMES})
        self.assertEqual(self.actual, ORIGINAL_FILES)
        transformed = variant.transform(self.actual)
        self.assertEqual(set(transformed), set(self.actual))
        for path in self.actual:
            if path != variant.BUILD_PATH:
                self.assertEqual(transformed[path], self.actual[path])
        self.assertEqual(variant._recipe_digest(self.actual),
                         prepare.digest_tree(self.root / variant.RECIPE_PATH))

    def test_fixed_framework_marker_and_source_hook_execution_order(self):
        # Read actual fixed framework text. No shell/configure execution needed.
        start = (self.root / "scripts/build/termux_step_start_build.sh").read_text()
        main = (self.root / "build-package.sh").read_text()
        host = (self.root / "scripts/build/termux_step_handle_host_build.sh").read_text()
        setup = (self.root / "scripts/build/termux_step_setup_build_folders.sh").read_text()
        self.assertLess(start.index('source "$TERMUX_PKG_BUILDER_SCRIPT"'),
                        start.index('TERMUX_HOSTBUILD_MARKER='))
        self.assertLess(start.index('source "$TERMUX_PKG_BUILDER_SCRIPT"'),
                        start.index('\n\ttermux_step_setup_build_folders\n'))
        self.assertLess(main.index('\n\t\ttermux_step_start_build\n'),
                        main.index('\n\t\t\ttermux_step_post_get_source\n'))
        self.assertLess(main.index('\n\t\t\ttermux_step_post_get_source\n'),
                        main.index('\n\t\t\ttermux_step_handle_host_build\n'))
        self.assertNotIn("TERMUX_HOSTBUILD_MARKER=", host)
        self.assertIn('if [ ! -f "$TERMUX_HOSTBUILD_MARKER" ]; then', host)
        self.assertIn('rm -Rf "$TERMUX_PKG_HOSTBUILD_DIR"', host)
        self.assertNotIn('mkdir -p "$TERMUX_PKG_HOSTBUILD_DIR"', setup)
        self.assertIn('if [[ "$TERMUX_CONTINUE_BUILD" == "false" ]]; then', main)
        self.assertIn('-f) TERMUX_FORCE_BUILD=true;;', main)
        self.assertIn('-F) TERMUX_FORCE_BUILD_DEPENDENCIES=true && TERMUX_FORCE_BUILD=true;;', main)
        self.assertIn('-r) export TERMUX_PKGS__BUILD__RM_ALL_PKG_BUILD_DEPENDENT_DIRS=true;;', main)
        self.assertIn('if [ "$TERMUX_FORCE_BUILD" = true ] &&', setup)
        self.assertIn('[ "$TERMUX_PKGS__BUILD__RM_ALL_PKG_BUILD_DEPENDENT_DIRS" = true ]; then', setup)

    def invoke_framework_start(self, root, *, guarded=True, flags=(), continued="false"):
        """Execute real pinned start/cleanup functions, mocking their FS commands.

        Only a tiny recipe containing our exact early setup is sourced. All
        variables point into a temporary tree; even the baseline has rm/chmod/
        mkdir replaced by logging/no-op functions. No build/source hooks run.
        """
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("Bash unavailable; fixed-framework source regression NOT run")
        old = root / "host-build"
        private = root / (old.name + variant.HOSTBUILD_SUFFIX)
        recipe = root / "minimal-policy-recipe.sh"
        policy = variant.HOSTBUILD_RECIPE_SETUP
        if not guarded:
            # Baseline reproduces suffix selection without the early preflight:
            # a post_get_source-only guard would run AFTER the cleanup below.
            policy = ('TERMUX_PKG_HOSTBUILD_DIR="${TERMUX_PKG_HOSTBUILD_DIR%'
                      + variant.HOSTBUILD_SUFFIX + '}' + variant.HOSTBUILD_SUFFIX + '"\n')
        recipe.write_text('printf \'%s|%s|%s\\n\' "${FUNCNAME[0]:-}" "${FUNCNAME[1]:-}" '
                          '"${BASH_SOURCE[0]}" > "$SOURCE_STACK_LOG"\n'
                          'TERMUX_PKG_VERSION="2:13.1.2"\nTERMUX_PKG_REVISION=2\n'
                          'TERMUX_PKG_HOSTBUILD=true\n' + policy)
        log = root / "rm-arguments.log"
        log.write_text("")
        env = dict(os.environ,
                   TERMUX_PKG_BUILDER_SCRIPT=str(recipe), TERMUX_PKG_HOSTBUILD_DIR=str(old),
                   TERMUX_FORCE_BUILD="true" if "-f" in flags or "-F" in flags else "false",
                   TERMUX_FORCE_BUILD_DEPENDENCIES="true" if "-F" in flags else "false",
                   TERMUX_PKGS__BUILD__RM_ALL_PKG_BUILD_DEPENDENT_DIRS="true" if "-r" in flags else "false",
                   TERMUX_PKGS__BUILD__RM_ALL_PKGS_BUILT_MARKER_AND_INSTALL_FILES="false",
                   TERMUX_CONTINUE_BUILD=continued, TERMUX_DEBUG_BUILD="false",
                   TERMUX_PKG_METAPACKAGE="false", TERMUX_PKG_EXCLUDED_ARCHES="",
                   TERMUX_PKG_PYTHON_COMMON_BUILD_DEPS="", TERMUX_PKG_PYTHON_CROSS_BUILD_DEPS="",
                   TERMUX_PKG_PYTHON_TARGET_DEPS="", TERMUX_PKG_PYTHON_RUNTIME_DEPS="",
                   TERMUX_ON_DEVICE_BUILD="false", TERMUX_ARCH_BITS="64", TERMUX_SKIP_DEPCHECK="true",
                   TERMUX_PKG_BUILD_MULTILIB="false", TERMUX_PKG_BUILD_IN_SRC="false",
                   TERMUX_PACKAGE_LIBRARY="policy-test-no-toolchain", TERMUX_INSTALL_DEPS="false",
                   SOURCE_STACK_LOG=str(root / "source-stack.log"),
                   RM_LOG=str(log))
        # Every framework filesystem variable is a fake location under root.
        for name in ("TERMUX_PKG_BUILDDIR", "TERMUX_PKG_MULTILIB_BUILDDIR", "TERMUX_PKG_SRCDIR",
                     "TERMUX_PKG_PACKAGEDIR", "TERMUX_PKG_TMPDIR", "TERMUX_PKG_MASSAGEDIR",
                     "TERMUX_PKG_CACHEDIR", "TERMUX_COMMON_CACHEDIR", "TERMUX_OUTPUT_DIR",
                     "TERMUX_BUILT_PACKAGES_DIRECTORY", "TERMUX_PREFIX", "TERMUX_PREFIX_CLASSICAL"):
            env[name] = str(root / name.lower())
        script = r'''set -e
source "$1/scripts/build/termux_step_start_build.sh"
source "$1/scripts/build/termux_step_setup_build_folders.sh"
termux_error_exit() { printf '%s\n' "$*" >&2; exit 93; }
rm() { printf '%s\n' "$@" >> "$RM_LOG"; }
chmod() { :; }
mkdir() { :; }
termux_step_start_build
printf 'policy-start-completed\n'
'''
        result = subprocess.run([bash, "--noprofile", "--norc", "-c", script,
                                 "mariadb-policy-test", str(self.root)], cwd=root,
                                env=env, text=True, capture_output=True, timeout=10)
        return result, log.read_text(), old, private

    def test_actual_start_source_stack_and_fresh_private_directory(self):
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            result, cleanup, old, private = self.invoke_framework_start(root, flags=("-f", "-r"))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            source, caller, path = (root / "source-stack.log").read_text().strip().split("|")
            self.assertEqual(source, "source")
            self.assertEqual(caller, "termux_step_start_build")
            self.assertEqual(path, str(root / "minimal-policy-recipe.sh"))
            self.assertIn(str(private), cleanup.splitlines())
            self.assertNotIn(str(old), cleanup.splitlines())
            self.assertNotIn(variant.HOSTBUILD_SUFFIX + variant.HOSTBUILD_SUFFIX, cleanup)
            self.assertIn("policy-start-completed", result.stdout)

    def test_real_framework_force_cleanup_cannot_erase_existing_private_cache(self):
        for flags in ((), ("-f", "-r"), ("-F", "-r")):
            with self.subTest(flags=flags), tempfile.TemporaryDirectory() as location:
                root = Path(location)
                old = root / "host-build"
                old.mkdir()
                (old / "keep-old-marker").write_text("old generic cache\n")
                private = root / (old.name + variant.HOSTBUILD_SUFFIX)
                private.mkdir()
                marker = private / "TERMUX_BUILT_FOR_2:13.1.2"
                marker.write_text("must not be removed\n")
                result, cleanup, _, _ = self.invoke_framework_start(root, flags=flags)
                self.assertEqual(result.returncode, 93, result.stdout + result.stderr)
                self.assertIn("existing private host cache", result.stderr)
                self.assertEqual(cleanup, "")
                self.assertEqual(marker.read_text(), "must not be removed\n")
                self.assertEqual((old / "keep-old-marker").read_text(), "old generic cache\n")
                self.assertNotIn("policy-start-completed", result.stdout)
                if flags:
                    # Sensitivity check: with only the previous late guard,
                    # the real forced cleanup DOES select the private cache.
                    baseline, removed, _, _ = self.invoke_framework_start(root, guarded=False, flags=flags)
                    self.assertEqual(baseline.returncode, 0, baseline.stdout + baseline.stderr)
                    self.assertIn(str(private), removed.splitlines())
                    self.assertNotIn(str(old), removed.splitlines())
                    self.assertTrue(marker.is_file())  # rm is mocked, never executed.

    def test_real_framework_early_symlink_and_continue_checks_prevent_cleanup(self):
        for case in ("dangling-symlink", "continue"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as location:
                root = Path(location)
                private = root / ("host-build" + variant.HOSTBUILD_SUFFIX)
                if case == "dangling-symlink":
                    private.symlink_to(root / "missing-host", target_is_directory=True)
                result, cleanup, _, _ = self.invoke_framework_start(
                    root, flags=("-f", "-r"), continued="true" if case == "continue" else "false")
                self.assertEqual(result.returncode, 93, result.stdout + result.stderr)
                self.assertIn("continued" if case == "continue" else "host cache", result.stderr)
                self.assertEqual(cleanup, "")
                if case == "dangling-symlink":
                    self.assertTrue(private.is_symlink())
                    self.assertFalse((root / "missing-host").exists())

    def invoke_metadata(self, root, mode):
        """Use the real fixed extractor against the full transformed recipe."""
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("Bash unavailable; metadata source-context regression NOT run")
        write_recipe(root, variant.transform(ORIGINAL_FILES))
        directory = root / variant.RECIPE_PATH
        existing = root / ("caller-host-build" + variant.HOSTBUILD_SUFFIX)
        existing.mkdir()
        marker = existing / "keep-caller-marker"
        marker.write_text("do not touch caller cache\n")
        env = dict(os.environ, TERMUX_ARCH="aarch64", TERMUX_INSTALL_DEPS="false",
                   TERMUX_CONTINUE_BUILD="true", TERMUX_PREFIX=str(root / "prefix"))
        env.pop("BASH_ENV", None)
        if mode == "standalone":
            for key in ("TERMUX_PKG_HOSTBUILD_DIR", "TERMUX_PKG_BUILDER_SCRIPT", "TERMUX_PKG_NAME"):
                env.pop(key, None)
            arguments = [bash, "--noprofile", "--norc",
                         str(self.root / "scripts/build/termux_extract_dep_info.sh"),
                         "mariadb", str(directory)]
        else:
            env["TERMUX_PKG_HOSTBUILD_DIR"] = str(existing)
            env["TERMUX_PKG_NAME"] = "mariadb" if mode == "same-mariadb" else "other-package"
            env["TERMUX_PKG_BUILDER_SCRIPT"] = str(
                directory / "build.sh" if mode == "same-mariadb" else root / "other/build.sh")
            # Real metadata is a subshell: output must be only its four fields.
            # In the same-Maria case both inherited path and name match the
            # recipe, so a path/name-only gate would incorrectly reject cache.
            script = r'''set -e
source "$1/scripts/build/termux_extract_dep_info.sh"
termux_error_exit() { printf '%s\n' "$*" >&2; exit 93; }
command() {
  if [[ "$1" == "-v" ]]; then printf '/mock/%s\n' "$2"; else builtin command "$@"; fi
}
termux_extract_dep_info mariadb "$2"
'''
            arguments = [bash, "--noprofile", "--norc", "-c", script,
                         "mariadb-metadata-test", str(self.root), str(directory)]
        before = tree_bytes(root)
        result = subprocess.run(arguments, cwd=root, env=env, text=True,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "aarch64 2:13.1.2-2 2:13.1.2-2 false")
        self.assertEqual(tree_bytes(root), before)
        self.assertEqual(marker.read_text(), "do not touch caller cache\n")
        self.assertEqual(sorted(p.name for p in root.glob("*host-build*")), [existing.name])

    def test_different_package_metadata_does_not_apply_host_policy(self):
        with tempfile.TemporaryDirectory() as location:
            self.invoke_metadata(Path(location), "different-package")

    def test_same_mariadb_inherited_metadata_does_not_apply_host_policy(self):
        with tempfile.TemporaryDirectory() as location:
            self.invoke_metadata(Path(location), "same-mariadb")

    def test_standalone_metadata_works_without_hostbuild_environment(self):
        with tempfile.TemporaryDirectory() as location:
            self.invoke_metadata(Path(location), "standalone")


if __name__ == "__main__":
    unittest.main()
