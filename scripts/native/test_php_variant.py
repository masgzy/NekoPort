#!/usr/bin/env python3
"""Offline recipe/context tests, not native compilation or device evidence."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import php_variant as variant


def fixture(*, dependencies=True):
    names = variant.RECIPE_NAMES if dependencies else ("php",)
    # The whole-file inputs are explicit reviewed fixtures in the module, not
    # generated from a transformed output. Fake inert patches exercise byte and
    # complete-tree provenance without downloading an upstream checkout.
    files = {p: t for p, t in variant.PINNED_FILES.items() if p.split("/")[1] in names}
    for name in names:
        for patch in variant.UNCHANGED_PATCHES[name]:
            files["packages/" + name + "/" + patch] = "# inert offline patch fixture: " + patch + "\n"
    return files


def write_fixture(root, files):
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def independent_digest(root, name):
    digest = hashlib.sha256()
    directory = root / "packages" / name
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            digest.update(path.relative_to(directory).as_posix().encode() + b"\0")
            digest.update(str(len(data)).encode() + b"\0" + data)
    return digest.hexdigest()


class PhpVariantTests(unittest.TestCase):
    def test_php_features_and_module_pairing_preserved(self):
        before = fixture()
        after, deleted = variant.transform(before)
        self.assertEqual(before, fixture(), "pure transform mutated the input")
        php = after["packages/php/build.sh"]
        for option in ("--enable-fpm", "--enable-pcntl", "--with-ffi",
                       "--with-mysqli=mysqlnd", "--with-pdo-mysql=mysqlnd",
                       "--enable-gd=shared,$TERMUX_PREFIX", "--with-external-gd",
                       "--with-sodium=shared,$TERMUX_PREFIX", "--enable-bcmath",
                       "--enable-calendar", "--enable-exif", "--enable-mbstring",
                       "--enable-sockets", "--with-curl=$TERMUX_PREFIX",
                       "--with-zip", "--with-xsl", "--with-gmp", "--enable-intl",
                       "--with-openssl=$TERMUX_PREFIX", "--with-capstone",
                       "--with-config-file-scan-dir=$TERMUX_PREFIX/etc/$TERMUX_PKG_NAME/conf.d",
                       "php_cv_lib_gd_gdImageCreateFromAvif=yes"):
            with self.subTest(option=option):
                self.assertIn(option + "\n", php)
        for name in ("php-fpm", "php-gd", "php-sodium"):
            path = "packages/php/" + name + ".subpackage.sh"
            self.assertEqual(after[path], before[path])
        self.assertIn('\tfor ext in gd sodium; do\n', php)
        self.assertEqual(set(p for p in after if p.startswith("packages/php/") and
                             p.endswith(".subpackage.sh")), {
                                 "packages/php/php-fpm.subpackage.sh",
                                 "packages/php/php-gd.subpackage.sh",
                                 "packages/php/php-sodium.subpackage.sh"})
        self.assertEqual(set(deleted), set(variant.DELETE_SUBPACKAGES))
        self.assertEqual(set(before) - set(after), set(deleted))
        self.assertEqual(variant.RUNTIME_ROOTS, ("php", "php-fpm", "php-gd", "php-sodium"))
        for patch in variant.UNCHANGED_PATCHES["php"]:
            path = "packages/php/" + patch
            self.assertEqual(after[path], before[path])

    def test_no_mod_php_ldap_postgresql_left_in_php_shell_recipes(self):
        after, _ = variant.transform(fixture())
        for path, text in after.items():
            if path.startswith("packages/php/") and path.endswith(".sh"):
                for forbidden in ("apxs", "php-apache", "libphp.so", "ldap", "pgsql", "postgresql"):
                    with self.subTest(path=path, forbidden=forbidden):
                        self.assertNotIn(forbidden, text)
        php = after["packages/php/build.sh"]
        # One target configure/install pass, not a two-SAPI build with unused
        # outputs hidden from packaging. Host PHP/phar/minilua stay distinct.
        self.assertEqual(php.count("\ttermux_step_configure_autotools\n"), 1)
        self.assertEqual(php.count('TERMUX_PKG_BUILDDIR+="/php"'), 1)
        self.assertEqual(php.count('make -j"${TERMUX_PKG_MAKE_PROCESSES}" install'), 1)
        self.assertIn('EXTENSION_DIR="${TERMUX_PREFIX}/lib/php"', php)
        self.assertIn("TERMUX_PKG_HOSTBUILD=true\n", php)
        self.assertIn("NATIVE_PHP_EXECUTABLE=", php)
        self.assertIn("NATIVE_MINILUA_EXECUTABLE=", php)
        self.assertIn('local wrapper_bin="$TERMUX_PKG_BUILDDIR/_wrapper/bin" _cc', php)
        for workaround in ("HAVE_GD_XPM", "HAVE_RES_NSEARCH", "HAVE_USERFAULTFD_WRITEFAULT"):
            self.assertIn(workaround, php)

    def test_dependency_variants_preserve_xml_and_codecs(self):
        before = fixture()
        after, _ = variant.transform(before)
        xml = after["packages/libxml2/build.sh"]
        for option in ("docs", "python", "history", "readline"):
            self.assertIn("-D" + option + "=disabled\n", xml)
        self.assertIn("-Dhttp=enabled\n", xml)
        self.assertIn("-Dlegacy=enabled\n", xml)
        for removed in ("TERMUX_PKG_HOSTBUILD", "TERMUX_PKG_SETUP_PYTHON",
                        "TERMUX_PKG_BUILD_DEPENDS", "doxygen", "ubuntu_packages", "python/doc/xml"):
            self.assertNotIn(removed, xml)
        self.assertIn("TERMUX_MESON_ENABLE_SOVERSION=1", xml)
        self.assertIn("local _SOVERSION=16", xml)
        utils = after["packages/libxml2/libxml2-utils.subpackage.sh"]
        self.assertIn("bin/xmllint\nbin/xmlcatalog\n", utils)
        self.assertNotIn("readline", utils)
        self.assertNotIn("share/man", utils)
        heif = after["packages/libheif/build.sh"]
        for option in ("WITH_GDK_PIXBUF", "WITH_EXAMPLES", "BUILD_TESTING", "BUILD_DOCUMENTATION"):
            self.assertIn("-D" + option + "=OFF\n", heif)
        self.assertIn('TERMUX_PKG_DEPENDS="libaom, libc++, libdav1d, libde265, librav1e, libx264, libx265"', heif)
        self.assertIn('TERMUX_PKG_BUILD_DEPENDS="libaom-static"', heif)
        self.assertNotIn('TERMUX_PKG_DEPENDS="gdk-pixbuf', heif)
        avif = after["packages/libavif/build.sh"]
        for option in ("APPS", "MAN_PAGES", "GDK_PIXBUF", "TESTS"):
            self.assertIn("-DAVIF_BUILD_" + option + "=OFF\n", avif)
        for codec in ("AOM", "DAV1D", "RAV1E", "SVT"):
            self.assertIn("-DAVIF_CODEC_" + codec + "=SYSTEM\n", avif)
        self.assertIn("-DAVIF_LIBYUV=LOCAL\n", avif)
        self.assertEqual([l for l in before["packages/libavif/build.sh"].splitlines()
                          if l.startswith("TERMUX_PKG_DEPENDS=")],
                         [l for l in avif.splitlines() if l.startswith("TERMUX_PKG_DEPENDS=")])

    def test_source_pins_licenses_and_common_runtime_deps_unchanged(self):
        before = fixture()
        after, _ = variant.transform(before)
        fields = ("TERMUX_PKG_VERSION=", "TERMUX_PKG_REVISION=", "TERMUX_PKG_SRCURL=",
                  "TERMUX_PKG_SHA256=", "TERMUX_PKG_LICENSE=", "TERMUX_PKG_LICENSE_FILE=")
        for name in variant.RECIPE_NAMES:
            path = "packages/" + name + "/build.sh"
            self.assertEqual([l for l in before[path].splitlines() if l.startswith(fields)],
                             [l for l in after[path].splitlines() if l.startswith(fields)])
        self.assertEqual([l for l in before["packages/php/build.sh"].splitlines()
                           if l.startswith("TERMUX_PKG_DEPENDS=")],
                          [l for l in after["packages/php/build.sh"].splitlines()
                           if l.startswith("TERMUX_PKG_DEPENDS=")])

    def test_icu_preserves_verified_tar_license_without_unchecked_download(self):
        after, _ = variant.transform(fixture())
        recipe = after["packages/libicu/build.sh"]
        self.assertNotIn("curl ", recipe)
        self.assertNotIn('\trm "$TERMUX_PKG_SRCDIR/LICENSE"', recipe)
        self.assertIn("e09827667e0bb3c808b2a463548ba814a5e6249b67353234d70c8dfc2bcc417d", recipe)
        self.assertIn('sha256sum -c - || termux_error_exit', recipe)
        self.assertLess(recipe.index('sha256sum -c -'), recipe.index('TERMUX_PKG_SRCDIR+="/source"'))
        self.assertIn('TERMUX_PKG_LICENSE_FILE="../LICENSE"', recipe)

    def test_each_exact_context_drift_is_rejected(self):
        for path in variant.PINNED_FILES:
            files = fixture()
            files[path] += "# drift\n"
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "context changed"):
                variant.transform(files)
        for path, old, new in (
            ("packages/php/build.sh", "--with-ffi\n", "--without-ffi\n"),
            ("packages/php/build.sh", "--enable-pcntl\n", "--disable-pcntl\n"),
            ("packages/libavif/build.sh", "AVIF_LIBYUV=LOCAL", "AVIF_LIBYUV=OFF"),
        ):
            files = fixture()
            files[path] = files[path].replace(old, new)
            with self.subTest(path=path, old=old), self.assertRaises(ValueError):
                variant.transform(files)

    def test_manifest_drift_missing_extra_and_reapplication_rejected(self):
        files = fixture()
        for path in files:
            invalid = dict(files)
            del invalid[path]
            with self.subTest(missing=path), self.assertRaisesRegex(ValueError, "manifest changed"):
                variant.transform(invalid)
        for extra in ("packages/php/php-apache-new.subpackage.sh",
                      "packages/php/unreviewed.patch", "packages/libheif/new/config.sh",
                      "../outside", "/tmp/absolute"):
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "manifest changed"):
                variant.transform(dict(files, **{extra: "unreviewed\n"}))
        after, _ = variant.transform(files)
        with self.assertRaises(ValueError):
            variant.transform(after)
        with self.assertRaises(ValueError):
            variant.transform(files, dependencies="yes")
        with self.assertRaises(ValueError):
            variant.transform({p: t.encode() for p, t in files.items()})

    def test_php_only_is_independent(self):
        files = fixture(dependencies=False)
        after, deleted = variant.transform(files, dependencies=False)
        self.assertTrue(all(p.startswith("packages/php/") for p in after))
        self.assertEqual(len(deleted), 7)
        for invalid in (fixture(), {p: t for p, t in files.items() if "php-gd" not in p}):
            with self.assertRaises(ValueError):
                variant.transform(invalid, dependencies=False)

    def test_apply_digest_evidence_and_unchanged_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            before = fixture()
            write_fixture(root, before)
            original_digests = {n: independent_digest(root, n) for n in variant.RECIPE_NAMES}
            expected, deleted = variant.transform(before)
            evidence = variant.apply_variant(root)
            self.assertEqual(snapshot(root), {p: t.encode() for p, t in expected.items()})
            self.assertEqual(evidence["deletedSubpackages"], list(deleted))
            self.assertEqual(set(evidence["files"]), set(before))
            self.assertEqual(evidence["verification"], "candidate")
            self.assertFalse(evidence["deviceTested"])
            self.assertIn("libyuv", " ".join(evidence["reviewNotes"]))
            self.assertIn("WITH_LIBFMT=system", " ".join(evidence["reviewNotes"]))
            for name in variant.RECIPE_NAMES:
                self.assertEqual(evidence["sourceRecipes"][name], {
                    "beforeSha256": original_digests[name],
                    "afterSha256": independent_digest(root, name)})
            for path, hashes in evidence["files"].items():
                self.assertEqual(hashes["beforeSha256"], hashlib.sha256(before[path].encode()).hexdigest())
                self.assertEqual(hashes["afterSha256"], hashlib.sha256(expected[path].encode()).hexdigest()
                                 if path in expected else None)
            state = snapshot(root)
            with self.assertRaises(ValueError):
                variant.apply_variant(root)
            self.assertEqual(snapshot(root), state)

    def test_apply_preflights_all_recipes_before_any_write(self):
        # Damage the last dependency and a would-be deleted file independently:
        # neither is allowed to leave earlier PHP edits/deletions behind.
        for damaged in ("packages/libavif/build.sh", "packages/php/php-apache.subpackage.sh"):
            with self.subTest(damaged=damaged), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                files = fixture()
                files[damaged] += "# drift\n"
                write_fixture(root, files)
                state = snapshot(root)
                with mock.patch.object(Path, "write_bytes") as write, mock.patch.object(Path, "unlink") as unlink:
                    with self.assertRaises(ValueError):
                        variant.apply_variant(root)
                    write.assert_not_called()
                    unlink.assert_not_called()
                self.assertEqual(snapshot(root), state)

    def test_apply_rejects_changed_tree_between_preflight_and_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = fixture()
            write_fixture(root, files)
            drifted = dict(files)
            drifted["packages/php/php-fpm.patch"] += "# concurrent edit\n"
            with mock.patch.object(variant, "_read_selection", side_effect=[files, drifted]), \
                    mock.patch.object(Path, "write_bytes") as write, \
                    mock.patch.object(Path, "unlink") as unlink:
                with self.assertRaisesRegex(ValueError, "changed during"):
                    variant.apply_variant(root)
                write.assert_not_called()
                unlink.assert_not_called()

    def test_apply_rejects_symlink_and_missing_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_fixture(root, fixture())
            path = root / "packages/php/php-fpm.patch"
            # This exact fixture path was created and is being checked here.
            self.assertEqual(path.resolve(), root / "packages/php/php-fpm.patch")
            path.unlink()
            path.symlink_to("build.sh")
            with self.assertRaisesRegex(ValueError, "symlink"):
                variant.apply_variant(root)
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "real directory"):
                variant.apply_variant(Path(temporary))


if __name__ == "__main__":
    unittest.main()
