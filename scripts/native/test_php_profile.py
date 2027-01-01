#!/usr/bin/env python3
"""Offline metadata/negative tests; optional original checkout, never fake pins."""

import copy
import json
import os
from pathlib import Path
import re
import tempfile
import unittest

import php_profile as profile


# Deliberately independent expected memberships, not generated from production
# pin rows. These assertions test metadata consistency, not real recipe bytes.
EXPECTED_SOURCES = frozenset("""
brotli ca-certificates capstone coreutils dash fontconfig freetype giflib
libandroid-glob libandroid-posix-semaphore libandroid-selinux libandroid-support
libaom libavif libbz2 libc++ libcurl libdav1d libde265 libexpat libffi libgcrypt
libgd libgmp libgpg-error libheif libiconv libicu libjpeg-turbo liblzma libnghttp2
libnghttp3 libngtcp2 libpng librav1e libresolv-wrapper libsodium libsqlite libssh2
libtiff libwebp libx264 libx265 libxml2 libxslt libzip ncurses oniguruma openssl
openssl3 pcre2 php readline resolv-conf sed svt-av1 tcl tidy ttf-dejavu zlib zstd
""".split())
EXPECTED_TARGETS = (EXPECTED_SOURCES - {"tcl"}) | {"php-fpm", "php-gd", "php-sodium"}


def root_records(arch="aarch64"):
    # Fixed expectations, not copied from production target pins.
    return {
        "php": {"source": "php", "version": "8.5.14-2", "architecture": arch},
        "php-fpm": {"source": "php", "version": "8.5.14-2", "architecture": arch},
        "php-gd": {"source": "php", "version": "8.5.14-2", "architecture": arch},
        "php-sodium": {"source": "php", "version": "8.5.14-2", "architecture": arch},
        "dash": {"source": "dash", "version": "0.5.13.6", "architecture": arch},
        "sed": {"source": "sed", "version": "4.10", "architecture": arch},
        "coreutils": {"source": "coreutils", "version": "9.13", "architecture": arch},
    }


class ProfileMetadataTests(unittest.TestCase):
    def test_exact_membership(self):
        self.assertEqual(len(EXPECTED_SOURCES), 61)
        self.assertEqual(profile.AUDITED_SOURCES, EXPECTED_SOURCES)
        self.assertEqual(set(profile.SOURCE_PINS), EXPECTED_SOURCES)
        self.assertEqual(len(profile._SOURCE_ROWS), 61)
        self.assertEqual(set(profile.TARGET_PINS), EXPECTED_TARGETS)
        self.assertEqual(len(profile._TARGET_ROWS), 63)
        self.assertEqual(profile.SOURCE_ONLY, {"tcl"})
        for pin in profile.SOURCE_PINS.values():
            self.assertRegex(pin["recipeSha256"], r"\A[0-9a-f]{64}\Z")
        for name, pin in profile.TARGET_PINS.items():
            source = profile.SOURCE_PINS[pin["source"]]
            self.assertEqual(pin["version"], source["packageVersion"], name)
            self.assertEqual(pin["architecture"], source["architecture"], name)

    def test_fixed_profile(self):
        self.assertEqual(profile.SOURCE_ROOT, "php")
        self.assertEqual(profile.SOURCE_ROOTS, ("php", "dash", "sed", "coreutils"))
        self.assertEqual(profile.RUNTIME_ROOTS,
                         ("php", "php-fpm", "php-gd", "php-sodium", "dash", "sed", "coreutils"))
        self.assertEqual(profile.COMMAND_PATHS, {
            "bin/php", "bin/php-fpm", "bin/sh", "bin/dash", "bin/sed", "bin/dirname",
            "bin/uname", "bin/cat", "bin/mkdir", "bin/chmod"})
        self.assertEqual(len(profile.COMMANDS), 10)
        self.assertEqual(profile.COMPONENT, "php-fpm")
        self.assertEqual(profile.PACKAGE_VERSION, "8.5.14-2")
        self.assertEqual(profile.TERMUX_COMMIT, "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645")
        metadata = profile.profile_metadata()
        profile.validate_profile_metadata(json.loads(json.dumps(metadata)))
        self.assertEqual(metadata["verification"], "candidate")
        for flag in ("compiled", "deviceTested", "legalVerified"):
            self.assertIs(metadata[flag], False)
        metadata["runtimeRoots"].append("apache2")
        with self.assertRaises(ValueError):
            profile.validate_profile_metadata(metadata)
        self.assertNotIn("apache2", profile.profile_metadata()["runtimeRoots"])
        for flag in ("compiled", "deviceTested", "legalVerified"):
            bad = profile.profile_metadata()
            bad[flag] = 0  # Python equality alone treats 0 == False.
            with self.assertRaises(ValueError):
                profile.validate_profile_metadata(bad)

    def test_auxiliary_is_not_an_expanded_graph(self):
        self.assertEqual(set(profile.AUXILIARY_RECIPE_PINS), {
            "x11-packages/kitty/build.sh", "x11-packages/alacritty/build.sh",
            "x11-packages/foot/build.sh"})
        self.assertTrue({"kitty", "alacritty", "foot"}.isdisjoint(profile.AUDITED_SOURCES))
        self.assertTrue({"kitty", "alacritty", "foot"}.isdisjoint(profile.TARGET_PINS))
        for digest in profile.AUXILIARY_RECIPE_PINS.values():
            self.assertRegex(digest, r"\A[0-9a-f]{64}\Z")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "x11-packages/kitty"
            directory.mkdir(parents=True)
            (directory / "build.sh").write_text('TERMUX_PKG_VERSION="0.51.1"\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "original auxiliary recipe pin mismatch"):
                profile.validate_pristine_auxiliary(root)

    def test_kotlin_command_boundary(self):
        kotlin = Path(__file__).resolve().parents[2] / "app/src/main/java/io/github/masgzy/nekoport/runtime/NativeArchive.kt"
        text = kotlin.read_text(encoding="utf-8")
        section = text.split('if (component == "php-fpm") {', 1)[1]
        match = re.search(r"val commands = setOf\((.*?)\)\.map", section, re.S)
        self.assertIsNotNone(match)
        self.assertEqual(set(re.findall(r'"([a-z-]+)"', match.group(1))), set(profile.COMMANDS))

    def test_version_literals_and_revision_zero(self):
        self.assertEqual(profile.package_version("1:4.1.1", 0), "1:4.1.1")
        self.assertEqual(profile.package_version("8.5.14", 2), "8.5.14-2")
        self.assertEqual(profile.package_version("5.9.14-next", 3), "5.9.14-next-3")
        self.assertEqual(profile.SOURCE_PINS["libandroid-support"]["recipeVersion"], "29")
        self.assertEqual(profile.SOURCE_PINS["ncurses"]["recipeVersion"],
                         "6.6.20260307+really6.5.20250830")
        for version, revision in [("$(id)", 0), ("${VERSION}", 0), ("8.5", True),
                                  ("8.5", -1), ("8.5", "2"), ("8.5\n", 0),
                                  ("", 0), ("1:2:3", 0)]:
            with self.subTest(version=version, revision=revision), self.assertRaises(ValueError):
                profile.package_version(version, revision)

    def test_names_fail_closed(self):
        profile.validate_source_names(EXPECTED_SOURCES, sorted(EXPECTED_SOURCES))
        for bad in [EXPECTED_SOURCES - {"tcl"}, EXPECTED_SOURCES | {"apache2"},
                    list(EXPECTED_SOURCES) + ["php"], "php", {"php": {}},
                    [None], None]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                profile.validate_source_names(bad)
            with self.subTest(after=bad), self.assertRaises(ValueError):
                # None is the explicitly omitted after argument.
                if bad is None:
                    profile.validate_source_names([])
                else:
                    profile.validate_source_names(EXPECTED_SOURCES, bad)

    def test_target_identity_versions_and_abis(self):
        for arch in profile.ARCHITECTURES:
            profile.validate_target_records(root_records(arch), arch=arch)
            profile.validate_target_record("ca-certificates", {
                "source": "ca-certificates", "version": "1:2026.12.03", "architecture": "all"}, arch=arch)
            profile.validate_target_record("libc++", {
                "source": "libc++", "version": "30", "architecture": arch}, arch=arch)
        records = root_records()
        for target in ["tcl", "php-apache", "php-ldap", "php-pgsql", "php-mysql", "mysql",
                       "apache2", "postgresql", "libsqlite-tcl", "libgd-static", "coreutils-extra"]:
            bad = copy.deepcopy(records)
            bad[target] = {"source": target, "version": "1", "architecture": "aarch64"}
            with self.subTest(target=target), self.assertRaises(ValueError):
                profile.validate_target_records(bad, arch="aarch64")
        for field, value in [("source", "apache2"), ("source", "php-fpm"),
                             ("version", "8.5.14"), ("version", "8.5.14-3"),
                             ("architecture", "all"), ("architecture", "arm")]:
            bad = copy.deepcopy(records)
            bad["php-fpm"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                profile.validate_target_records(bad, arch="aarch64")
        for bad_arch in ["all", "riscv64", "", None]:
            with self.assertRaises(ValueError):
                profile.validate_target_records(records, arch=bad_arch)
        del records["php-gd"]
        with self.assertRaises(ValueError):
            profile.validate_target_records(records, arch="aarch64")
        for version in ("4.1.1", "1:4.1.1-0", "1:4.1.1-1"):
            with self.assertRaises(ValueError):
                profile.validate_target_record("openssl", {
                    "source": "openssl", "version": version, "architecture": "aarch64"}, arch="aarch64")
        with self.assertRaises(ValueError):
            profile.validate_target_record("ttf-dejavu", {
                "source": "ttf-dejavu", "version": "2.37-8", "architecture": "aarch64"}, arch="aarch64")

    def test_pins_are_immutable(self):
        with self.assertRaises(TypeError):
            profile.SOURCE_PINS["php"]["recipeSha256"] = "0" * 64
        with self.assertRaises(TypeError):
            profile.TARGET_PINS["tcl"] = {}

    def test_fake_checkout_cannot_supply_its_own_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = root / "packages/brotli"
            recipe.mkdir(parents=True)
            (recipe / "build.sh").write_text('TERMUX_PKG_VERSION="1.2.1"\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "original recipe pin mismatch: brotli"):
                profile.validate_pristine_sources(root)

    @unittest.skipUnless(os.environ.get("NEKOPORT_TERMUX_CHECKOUT"),
                         "set NEKOPORT_TERMUX_CHECKOUT for real pristine input checks")
    def test_optional_real_pristine_recipe_bytes(self):
        # No mocks, no rewriting pins and no auto-updating expected digests.
        result = profile.validate_pristine_sources(os.environ["NEKOPORT_TERMUX_CHECKOUT"])
        self.assertEqual(set(result), EXPECTED_SOURCES)
        self.assertEqual(result["php"], "8ad970d2e8075b6624a50ab3c8e1e5b93f0544f0696d30673141d05c2ceb9485")
        self.assertEqual(profile.validate_pristine_auxiliary(os.environ["NEKOPORT_TERMUX_CHECKOUT"]),
                         dict(profile.AUXILIARY_RECIPE_PINS))


if __name__ == "__main__":
    unittest.main()
