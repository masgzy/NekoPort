#!/usr/bin/env python3
"""Offline pure/preflight and real generated-hook tests; no downloads or builds.

The production transform is never given a caller pin. Synthetic recipe tests
patch its internal static pin in test scope only; an optional pristine checkout
test exercises the real unmodified pin. Synthetic hook tests likewise substitute
only embedded test-data hashes. The optional downloaded notice fixture exercises
the actual production hook and hashes, read-only (all output is in a tempdir).

Optional fixtures: NEKOPORT_PHP_PRISTINE_CHECKOUT and
NEKOPORT_PHP_NOTICE_FIXTURE; their known validation-directory defaults are used
when present. Bash is only executed when the test runner invokes these tests.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

import php_notices_variant as variant
import php_variant


PRISTINE = Path(os.environ.get(
    "NEKOPORT_PHP_PRISTINE_CHECKOUT",
    "/root/workspace/NekoPort-validation/termux-audit-c4325fc"))
NOTICE_FIXTURE = Path(os.environ.get(
    "NEKOPORT_PHP_NOTICE_FIXTURE",
    "/root/workspace/NekoPort-validation/php-source-check/notices"))

FPM_LICENSE = b'''Copyright (c) 2007-2009, Andrei Nigmatulin
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:
1. Redistributions of source code must retain the above copyright
   notice, this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright
   notice, this list of conditions and the following disclaimer in the
   documentation and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY AUTHOR AND CONTRIBUTORS ``AS IS'' AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED.  IN NO EVENT SHALL AUTHOR OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
SUCH DAMAGE.
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def synthetic_recipe():
    before = {p: text for p, text in php_variant.PINNED_FILES.items()
              if p.startswith(variant.RECIPE_PATH)}
    before.update({variant.RECIPE_PATH + name: "# synthetic inert patch: " + name + "\n"
                   for name in php_variant.UNCHANGED_PATCHES["php"]})
    after, _ = php_variant.transform(before, dependencies=False)
    return ({p: text.encode() for p, text in before.items()},
            {p: text.encode() for p, text in after.items()})


def write_files(root, files):
    for relative, data in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def snapshot(root):
    result = {}
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        relative = path.relative_to(root).as_posix()
        if stat.S_ISLNK(mode):
            result[relative] = ("symlink", os.readlink(path))
        elif stat.S_ISREG(mode):
            result[relative] = ("file", path.read_bytes())
        else:
            result[relative] = ("directory" if stat.S_ISDIR(mode) else "special",)
    return result


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.pristine, self.before = synthetic_recipe()
        self.pin = mock.patch.object(variant, "ORIGINAL_TREE_SHA256",
                                     variant.recipe_digest(self.pristine))
        self.pin.start()
        self.addCleanup(self.pin.stop)

    def test_pure_exact_four_file_delta_and_no_dependency_or_license_change(self):
        state = dict(self.before)
        after = variant.transform(self.before)
        self.assertEqual(self.before, state)
        expected_changed = {variant.BUILD_PATH} | {
            variant.RECIPE_PATH + name + ".subpackage.sh" for name in variant.RUNTIME_ROOTS[1:]}
        self.assertEqual(set(after), set(self.before))
        self.assertEqual({p for p in after if after[p] != self.before[p]}, expected_changed)
        self.assertEqual(after[variant.BUILD_PATH],
                         self.before[variant.BUILD_PATH] + variant.POST_MAKE_INSTALL.encode())
        for package in variant.RUNTIME_ROOTS[1:]:
            path = variant.RECIPE_PATH + package + ".subpackage.sh"
            old_lines, new_lines = self.before[path].splitlines(), after[path].splitlines()
            self.assertEqual(old_lines[1:], new_lines[1:])
            self.assertIn((" share/doc/" + package + "/").encode(), new_lines[0])
            self.assertNotIn(b"tmp", new_lines[0], "split must not steal PHP-owned usr/tmp")
            self.assertNotIn(b"share/doc/php/", new_lines[0])

    def test_every_file_byte_drift_missing_extra_and_repeat_rejected(self):
        for path in self.before:
            with self.subTest(drift=path):
                files = dict(self.before)
                files[path] += b"\n# drift\n"
                with self.assertRaises(ValueError):
                    variant.transform(files)
            with self.subTest(missing=path):
                files = dict(self.before)
                del files[path]
                with self.assertRaises(ValueError):
                    variant.transform(files)
        for path in ("packages/php/new.patch", "../outside", "/absolute",
                     "packages/php/php-apache.subpackage.sh"):
            with self.subTest(extra=path), self.assertRaises(ValueError):
                variant.transform(dict(self.before, **{path: b"extra"}))
        with self.assertRaises(ValueError):
            variant.transform(variant.transform(self.before))
        with self.assertRaises(ValueError):
            variant.transform({p: data.decode() for p, data in self.before.items()})

    def test_apply_evidence_and_preflight_no_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_files(root, self.before)
            evidence = variant.apply_variant(root)
            after = variant.transform(self.before)
            self.assertEqual({p: (root / p).read_bytes() for p in after}, after)
            self.assertEqual(evidence["sourceRecipes"]["php"], {
                "beforeSha256": variant.recipe_digest(self.before),
                "afterSha256": variant.recipe_digest(after)})
            for path, hashes in evidence["files"].items():
                self.assertEqual(hashes, {"beforeSha256": sha(self.before[path]),
                                          "afterSha256": sha(after[path])})
            self.assertFalse(evidence["sourceOfferComplete"])
            self.assertFalse(evidence["legalVerified"])
            json.dumps(evidence)
            previous = snapshot(root)
            with self.assertRaises(ValueError):
                variant.apply_variant(root)
            self.assertEqual(snapshot(root), previous)
        for path in self.before:
            with self.subTest(path=path), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                files = dict(self.before)
                files[path] += b"drift"
                write_files(root, files)
                with mock.patch.object(Path, "write_bytes") as write:
                    with self.assertRaises(ValueError):
                        variant.apply_variant(root)
                    write.assert_not_called()

    def test_apply_symlinks_special_directory_and_second_read_rejected(self):
        for kind in ("leaf-symlink", "ancestor-symlink", "directory", "fifo"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary) / "checkout"
                write_files(root, self.before)
                if kind == "leaf-symlink":
                    path = root / variant.BUILD_PATH
                    self.assertEqual(path.resolve(), root / variant.BUILD_PATH)
                    path.unlink()
                    path.symlink_to("php-fpm.subpackage.sh")
                elif kind == "ancestor-symlink":
                    alias = Path(temporary) / "alias"
                    alias.symlink_to(root, target_is_directory=True)
                    root = alias
                elif kind == "directory":
                    (root / "packages/php/unexpected").mkdir()
                else:
                    os.mkfifo(root / "packages/php/unexpected")
                with mock.patch.object(Path, "write_bytes") as write:
                    with self.assertRaises(ValueError):
                        variant.apply_variant(root)
                    write.assert_not_called()
        drift = dict(self.before)
        drift[variant.BUILD_PATH] += b"drift"
        with mock.patch.object(variant, "_read_recipe", side_effect=[self.before, drift]), \
                mock.patch.object(Path, "write_bytes") as write:
            with self.assertRaisesRegex(ValueError, "changed during"):
                variant.apply_variant("/does-not-need-to-exist-in-mocked-read")
            write.assert_not_called()

    def test_synthetic_cannot_pass_real_production_pin(self):
        with mock.patch.object(variant, "ORIGINAL_TREE_SHA256",
                               "8ad970d2e8075b6624a50ab3c8e1e5b93f0544f0696d30673141d05c2ceb9485"):
            with self.assertRaisesRegex(ValueError, "full-tree pin mismatch"):
                variant.transform(self.before)

    @unittest.skipUnless(shutil.which("bash"), "Bash unavailable")
    def test_complete_generated_build_bash_syntax(self):
        after = variant.transform(self.before)
        for path in (variant.BUILD_PATH, *(variant.RECIPE_PATH + package + ".subpackage.sh"
                                         for package in variant.RUNTIME_ROOTS[1:])):
            result = subprocess.run(["bash", "-n"], input=after[path], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())


@unittest.skipUnless(shutil.which("bash") and shutil.which("python3"), "host tools unavailable")
class HookTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source, self.prefix = self.root / "source", self.root / "prefix"
        self.inputs = {path: (FPM_LICENSE if path == "sapi/fpm/LICENSE" else
                              ("Synthetic test-only notice: " + path + "\n").encode())
                       for path, name, digest in variant.NOTICE_FILES}
        write_files(self.source, self.inputs)
        self.prefix.mkdir()
        self.test_notices = tuple((path, name, sha(self.inputs[path]))
                                  for path, name, digest in variant.NOTICE_FILES)
        python = variant.INSTALL_PYTHON.replace(repr(variant.NOTICE_FILES),
                                                repr(self.test_notices), 1)
        self.hook = variant.POST_MAKE_INSTALL.replace(variant.INSTALL_PYTHON, python, 1)

    def run_hook(self, *, hook=None, source=None, prefix=None):
        env = dict(os.environ, TERMUX_PKG_SRCDIR=str(source or self.source),
                   TERMUX_PREFIX=str(prefix or self.prefix))
        # Deliberately no set -e: verify explicit termux_error_exit and nonzero
        # return propagation, even when that helper itself returns to its caller.
        script = ('termux_error_exit() { printf "ERROR_EXIT:%s\\n" "$*" >&2; return 72; }\n' +
                  (self.hook if hook is None else hook) + "\ntermux_step_post_make_install\n")
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True)

    def assert_failure_unchanged(self, *, source=None, prefix=None, hook=None):
        before = snapshot(self.root)
        result = self.run_hook(source=source, prefix=prefix, hook=hook)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"ERROR_EXIT:PHP notice/runtime-directory installation failed", result.stderr)
        self.assertEqual(snapshot(self.root), before)
        return result

    def assert_installed(self, inputs):
        expected_names = {name for path, name, digest in variant.NOTICE_FILES} | {
            "NOTICE.NEKOPORT", "NOTICE.source-manifest.json"}
        for package in variant.RUNTIME_ROOTS:
            doc = self.prefix / "share/doc" / package
            self.assertTrue(expected_names.issubset({p.name for p in doc.iterdir()}))
            for path, name, digest in variant.NOTICE_FILES:
                target = doc / name
                self.assertEqual(target.read_bytes(), inputs[path])
                self.assertTrue(stat.S_ISREG(target.lstat().st_mode))
            # A real copyright-bearing FPM BSD license, not CREDITS, generic BSD
            # boilerplate, or PHP's top-level license borrowed from parent deb.
            self.assertEqual((doc / "LICENSE.FPM").read_bytes(), FPM_LICENSE)
            self.assertIn(b"Andrei Nigmatulin", (doc / "LICENSE.FPM").read_bytes())
            manifest = json.loads((doc / "NOTICE.source-manifest.json").read_bytes())
            self.assertFalse(manifest["sourceOfferComplete"])
            self.assertEqual(set(manifest["files"]), set(inputs))
            for path in inputs:
                self.assertEqual(manifest["files"][path]["sha256"], sha(inputs[path]))
            self.assertIn(b"intentional conservative superset", (doc / "NOTICE.NEKOPORT").read_bytes())
            self.assertIn(b"runtime/tmp", (doc / "NOTICE.NEKOPORT").read_bytes())
        marker = self.prefix / variant.RUNTIME_MARKER
        self.assertTrue(stat.S_ISREG(marker.lstat().st_mode))
        self.assertEqual(marker.read_bytes(), b"")
        self.assertFalse((self.prefix / "runtime/tmp").exists())

    def test_synthetic_install_independent_docs_ini_license_and_zero_marker(self):
        write_files(self.prefix, {"share/doc/php/php.ini-production": b"keep ini\n",
                                  "share/doc/php/LICENSE": b"framework existing license\n"})
        source_before = snapshot(self.source)
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(snapshot(self.source), source_before)
        self.assert_installed(self.inputs)
        self.assertEqual((self.prefix / "share/doc/php/LICENSE").read_bytes(),
                         b"framework existing license\n")
        self.assertEqual((self.prefix / "share/doc/php/php.ini-production").read_bytes(), b"keep ini\n")
        self.assert_failure_unchanged()

    def test_each_source_sha_drift_fails_before_any_write(self):
        for relative in self.inputs:
            with self.subTest(relative=relative):
                path = self.source / relative
                path.write_bytes(self.inputs[relative] + b"drift")
                result = self.assert_failure_unchanged()
                self.assertIn(b"source SHA256 changed", result.stderr)
                path.write_bytes(self.inputs[relative])
        self.assertEqual(list(self.prefix.iterdir()), [])

    def test_missing_symlink_and_special_source_fail_before_write(self):
        path = self.source / "sapi/fpm/LICENSE"
        self.assertEqual(path.resolve(), self.source / "sapi/fpm/LICENSE")
        path.unlink()
        self.assert_failure_unchanged()
        path.symlink_to("CREDITS")
        self.assert_failure_unchanged()
        self.assertEqual(path.parent.resolve(), self.source / "sapi/fpm")
        path.unlink()
        os.mkfifo(path)
        self.assert_failure_unchanged()

    def test_existing_destination_symlink_special_and_marker_fail_closed(self):
        for kind in ("file", "symlink", "fifo", "marker-file", "marker-directory", "marker-symlink"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory(dir=self.root) as temporary:
                prefix = Path(temporary)
                target = prefix / (variant.RUNTIME_MARKER if kind.startswith("marker") else
                                   "share/doc/php-sodium/NOTICE.Sodium")
                target.parent.mkdir(parents=True)
                if kind == "marker-directory":
                    target.mkdir()
                elif kind in ("symlink", "marker-symlink"):
                    target.symlink_to(self.source / "LICENSE")
                elif kind == "fifo":
                    os.mkfifo(target)
                else:
                    target.write_bytes(b"")
                self.assert_failure_unchanged(prefix=prefix)

    def test_source_and_destination_ancestors_reject_symlink_and_file(self):
        source_alias = self.root / "source-alias"
        source_alias.symlink_to(self.source, target_is_directory=True)
        self.assert_failure_unchanged(source=source_alias)
        for relative in ("share", "share/doc", "share/doc/php-gd", "tmp"):
            for kind in ("symlink", "file"):
                with self.subTest(relative=relative, kind=kind), \
                        tempfile.TemporaryDirectory(dir=self.root) as temporary:
                    prefix = Path(temporary)
                    target = prefix / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if kind == "symlink":
                        target.symlink_to(self.source, target_is_directory=True)
                    else:
                        target.write_bytes(b"not a directory")
                    self.assert_failure_unchanged(prefix=prefix)

    @unittest.skipUnless(NOTICE_FIXTURE.is_dir(), "verified downloaded notice fixture unavailable")
    def test_actual_verified_notices_production_hook_read_only(self):
        inputs = {path: (NOTICE_FIXTURE / path).read_bytes()
                  for path, name, digest in variant.NOTICE_FILES}
        for path, name, digest in variant.NOTICE_FILES:
            self.assertEqual(sha(inputs[path]), digest, path)
        self.assertEqual(sha(inputs["sapi/fpm/LICENSE"]), sha(FPM_LICENSE))
        before = snapshot(NOTICE_FIXTURE)
        result = self.run_hook(hook=variant.POST_MAKE_INSTALL, source=NOTICE_FIXTURE)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(snapshot(NOTICE_FIXTURE), before)
        self.assert_installed(inputs)


@unittest.skipUnless((PRISTINE / "packages/php").is_dir(), "pristine PHP checkout unavailable")
class RealPinnedRecipeTests(unittest.TestCase):
    def test_pristine_static_pin_and_mechanical_post_php_tree(self):
        root = PRISTINE / "packages/php"
        original = {variant.RECIPE_PATH + p.relative_to(root).as_posix(): p.read_bytes()
                    for p in root.rglob("*") if p.is_file()}
        self.assertEqual(variant.recipe_digest(original), variant.ORIGINAL_TREE_SHA256)
        post_php, _ = php_variant.transform({p: data.decode() for p, data in original.items()},
                                            dependencies=False)
        files = {p: text.encode() for p, text in post_php.items()}
        after = variant.transform(files)
        with tempfile.TemporaryDirectory() as temporary:
            checkout = Path(temporary)
            write_files(checkout, files)
            evidence = variant.apply_variant(checkout)
            self.assertEqual(evidence["sourceRecipes"]["php"]["afterSha256"],
                             variant.recipe_digest(after))
        # No fixture bytes are edited; every retained original patch is pinned
        # via the full original-tree hash, then retained unchanged by this variant.
        for path in files:
            if path.endswith(".patch"):
                self.assertEqual(original[path], after[path])
        for path in files:
            changed = dict(files)
            changed[path] += b"drift"
            with self.subTest(path=path), self.assertRaises(ValueError):
                variant.transform(changed)


if __name__ == "__main__":
    unittest.main()
