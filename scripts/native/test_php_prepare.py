#!/usr/bin/env python3
"""Offline prepare sequencing/negative tests; never mutate the audit fixture.

Mocks exercise orchestration, not recipe correctness or real graph membership.
The opt-in integration test requires NEKOPORT_PHP_PREPARE_DISPOSABLE_CHECKOUT to
name a dedicated NEW pristine Git checkout and NEKOPORT_PHP_PREPARE_ALLOW_MUTATION
to equal ``yes``. It refuses the fixed shared audit fixture (and its descendants).
This opt-in test transforms the explicitly supplied disposable tree in place.
"""

from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import php_prepare as prepare
import php_profile as profile


EXPECTED_SOURCES = frozenset("""
brotli ca-certificates capstone coreutils dash fontconfig freetype giflib
libandroid-glob libandroid-posix-semaphore libandroid-selinux libandroid-support
libaom libavif libbz2 libc++ libcurl libdav1d libde265 libexpat libffi libgcrypt
libgd libgmp libgpg-error libheif libiconv libicu libjpeg-turbo liblzma libnghttp2
libnghttp3 libngtcp2 libpng librav1e libresolv-wrapper libsodium libsqlite libssh2
libtiff libwebp libx264 libx265 libxml2 libxslt libzip ncurses oniguruma openssl
openssl3 pcre2 php readline resolv-conf sed svt-av1 tcl tidy ttf-dejavu zlib zstd
""".split())
ROOTS = ("php", "dash", "sed", "coreutils")
FIXED_AUDIT_TREE = Path("/root/workspace/NekoPort-validation/termux-audit-c4325fc")


def stdout(names):
    return "".join("%-30s packages/%s\n" % (name, name) for name in sorted(names))


class PrepareProfileTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.events = []
        self.arch = "aarch64"
        self.commit = profile.TERMUX_COMMIT + "\n"
        self.dirty = b""
        self.orders = {
            "php": stdout(EXPECTED_SOURCES - set(ROOTS) - {"tcl", "libgcrypt", "libgpg-error"}),
            "dash": stdout({"tcl", "libc++"}),
            "sed": stdout({"libgcrypt", "libc++"}),
            "coreutils": stdout({"libgpg-error", "libc++"}),
        }
        self.original = {name: pin["recipeSha256"] for name, pin in profile.SOURCE_PINS.items()}
        self.auxiliary = dict(profile.AUXILIARY_RECIPE_PINS)
        self.git = self.stack.enter_context(mock.patch.object(
            prepare.subprocess, "check_output", side_effect=self._process))
        self.pin_check = self.stack.enter_context(mock.patch.object(
            profile, "validate_pristine_sources", side_effect=self._pins))
        self.aux_check = self.stack.enter_context(mock.patch.object(
            profile, "validate_pristine_auxiliary", side_effect=self._aux))
        self.variants = {}
        self.evidence = {key: {"trustedFunction": key, "deviceTested": False}
                         for key in ("php", "phpNotices", "support", "libyuv", "sourceOffer", "sourceGraph")}
        for module, key in (
                (prepare.php_variant, "php"),
                (prepare.php_notices_variant, "phpNotices"),
                (prepare.support_source_variant, "support"),
                (prepare.libyuv_source_variant, "libyuv"),
                (prepare.source_offer_variant, "sourceOffer"),
                (prepare.source_graph_variant, "sourceGraph")):
            self.variants[key] = self.stack.enter_context(mock.patch.object(
                module, "apply_variant", side_effect=self._variant(key)))

    def _pins(self, root):
        self.assertEqual(root, self.root)
        self.events.append("pins:61+3")
        return dict(self.original)

    def _aux(self, root):
        self.assertEqual(root, self.root)
        self.events.append("auxiliary")
        return dict(self.auxiliary)

    def _variant(self, key):
        def apply(root, **kwargs):
            self.assertEqual(root, self.root)
            self.events.append("variant:" + key)
            return self.evidence[key]
        return apply

    def _process(self, command, **kwargs):
        self.assertEqual(kwargs["cwd"], self.root)
        if command[0] == "git":
            if "rev-parse" in command:
                self.events.append("git:commit")
                return self.commit
            self.assertEqual(command, ["git", "status", "--porcelain", "--untracked-files=no"])
            self.events.append("git:pristine")
            return self.dirty
        self.assertEqual(command[:2], ["python3", "scripts/buildorder.py"])
        self.assertEqual(command[3:], ["packages", "root-packages", "x11-packages"])
        root = command[2].removeprefix("packages/")
        self.assertIn(root, ROOTS)
        self.assertEqual(kwargs["env"]["TERMUX_ARCH"], self.arch)
        self.assertEqual(kwargs["env"]["TERMUX_ON_DEVICE_BUILD"], "false")
        self.assertEqual(kwargs["env"]["TERMUX_GLOBAL_LIBRARY"], "false")
        self.assertEqual(kwargs["env"]["TERMUX_PACKAGE_LIBRARY"], "bionic")
        self.assertIs(kwargs["text"], True)
        self.assertEqual([event for event in self.events if event.startswith("variant:")],
                         ["variant:php", "variant:phpNotices", "variant:support", "variant:libyuv",
                          "variant:sourceOffer", "variant:sourceGraph"])
        self.events.append("solver:" + root)
        result = self.orders[root]
        if isinstance(result, BaseException):
            raise result
        return result

    def _no_transforms(self):
        for variant in self.variants.values():
            variant.assert_not_called()
        self.assertFalse(any(event.startswith("solver:") for event in self.events))

    def test_fixed_sequence_and_json_evidence(self):
        with mock.patch.object(Path, "write_bytes") as write_bytes, \
                mock.patch.object(Path, "write_text") as write_text, \
                mock.patch.object(Path, "unlink") as unlink:
            result = prepare.prepare_profile(str(self.root), self.arch)
        for write in (write_bytes, write_text, unlink):
            write.assert_not_called()
        self.assertEqual(self.events, ["git:commit", "git:pristine", "pins:61+3", "auxiliary",
                                      "variant:php", "variant:phpNotices", "variant:support", "variant:libyuv",
                                      "variant:sourceOffer", "variant:sourceGraph", "solver:php", "solver:dash",
                                      "solver:sed", "solver:coreutils"])
        self.assertEqual(len(result["sourceNames"]), 61)
        self.assertEqual(result["sourceNames"], sorted(EXPECTED_SOURCES))
        self.assertIn("libc++", result["sourceNames"])
        self.assertEqual(result["sourceRoots"], list(ROOTS))
        self.assertEqual(result["runtimeRoots"], list(profile.RUNTIME_ROOTS))
        self.assertEqual(result["profile"], profile.profile_metadata())
        self.assertEqual(result["originalSourceRecipeSha256"], self.original)
        self.assertEqual(result["sourceVariants"], self.evidence)
        for key in self.evidence:
            self.assertIs(result["sourceVariants"][key], self.evidence[key])
        self.assertEqual(result["auxiliaryRecipeFiles"], sorted(self.auxiliary))
        self.assertEqual(result["auxiliaryRecipeSha256"], self.auxiliary)
        self.assertEqual(result["buildOrders"], self.orders)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.variants["php"].assert_called_once_with(self.root, dependencies=True)
        self.variants["phpNotices"].assert_called_once_with(self.root)
        self.variants["support"].assert_called_once_with(
            self.root, names=("libandroid-selinux", "librav1e"))
        self.variants["libyuv"].assert_called_once_with(self.root)
        self.variants["sourceOffer"].assert_called_once_with(self.root)
        self.variants["sourceGraph"].assert_called_once_with(self.root)

    def test_all_four_abis_and_host_environment_isolation(self):
        with mock.patch.dict(os.environ, {"TERMUX_ARCH": "riscv64", "TERMUX_ON_DEVICE_BUILD": "true",
                                         "TERMUX_GLOBAL_LIBRARY": "true", "TERMUX_PACKAGE_LIBRARY": "glibc",
                                         "GIT_DIR": "/not-this-checkout", "GIT_WORK_TREE": "/elsewhere"}):
            for arch in ("aarch64", "arm", "x86_64", "i686"):
                self.arch = arch
                self.events.clear()
                result = prepare.prepare_profile(self.root, arch)
                self.assertEqual(set(result["sourceNames"]), EXPECTED_SOURCES)
        for call in self.git.call_args_list:
            self.assertNotIn("GIT_DIR", call.kwargs["env"])
            self.assertNotIn("GIT_WORK_TREE", call.kwargs["env"])

    def test_reject_non_abi_before_process_or_writes(self):
        for arch in ("all", "riscv64", "arm64", "", None, True, ["arm"]):
            with self.subTest(arch=arch), self.assertRaisesRegex(ValueError, "ABI"):
                prepare.prepare_profile(self.root, arch)
        self.git.assert_not_called()
        self.pin_check.assert_not_called()
        self._no_transforms()

    def test_wrong_commit_rejected(self):
        self.commit = "0" * 40 + "\n"
        with self.assertRaisesRegex(ValueError, "commit mismatch"):
            prepare.prepare_profile(self.root, self.arch)
        self.assertEqual(self.events, ["git:commit"])
        self.pin_check.assert_not_called()
        self._no_transforms()

    def test_tracked_dirty_rejected(self):
        for status in (b" M packages/php/build.sh\n", b"M  packages/php/build.sh\n",
                       b" D scripts/buildorder.py\n"):
            self.dirty = status
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "pristine"):
                prepare.prepare_profile(self.root, self.arch)
        self.pin_check.assert_not_called()
        self._no_transforms()

    def test_git_failure_propagates_without_forged_success(self):
        self.git.side_effect = subprocess.CalledProcessError(128, ["git"])
        with self.assertRaises(subprocess.CalledProcessError):
            prepare.prepare_profile(self.root, self.arch)
        self.pin_check.assert_not_called()
        self._no_transforms()

    def test_original_pin_or_aux_failure_precedes_every_transform(self):
        for message in ("original recipe pin mismatch: php", "original recipe pin mismatch: zstd",
                        "original auxiliary recipe pin mismatch: x11-packages/foot/build.sh"):
            self.pin_check.side_effect = ValueError(message)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, "original"):
                prepare.prepare_profile(self.root, self.arch)
            self._no_transforms()
        self.pin_check.side_effect = self._pins
        self.aux_check.side_effect = ValueError("auxiliary changed during preflight")
        with self.assertRaisesRegex(ValueError, "auxiliary changed"):
            prepare.prepare_profile(self.root, self.arch)
        self._no_transforms()

    def test_real_validator_checks_every_original_tree_before_apply(self):
        (self.root / "packages").mkdir()
        # The real validator, with only byte/directory I/O mocked. The hashes
        # here are fixed profile pins, never digests generated from fake recipes.
        self.pin_check.side_effect = _REAL_PRISTINE_VALIDATOR

        def digest(directory):
            self.events.append("recipe:" + directory.name)
            return self.original[directory.name]

        with mock.patch.object(profile, "_recipe_digest", side_effect=digest):
            prepare.prepare_profile(self.root, self.arch)
        checks = [event.removeprefix("recipe:") for event in self.events if event.startswith("recipe:")]
        self.assertEqual(checks, list(profile.SOURCE_PINS))
        first_apply = self.events.index("variant:php")
        self.assertTrue(all(self.events.index("recipe:" + name) < first_apply for name in self.original))
        self.assertEqual(self.events[:2], ["git:commit", "git:pristine"])
        self.assertEqual(self.events[first_apply - 2:first_apply], ["auxiliary", "auxiliary"])

    def test_clean_git_does_not_bypass_original_bytes_or_prepared_rejection(self):
        self.pin_check.side_effect = _REAL_PRISTINE_VALIDATOR
        directory = self.root / "packages/brotli"
        directory.mkdir(parents=True)
        (directory / "build.sh").write_text("# already prepared or unreviewed\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "original recipe pin mismatch: brotli"):
            prepare.prepare_profile(self.root, self.arch)
        self._no_transforms()

    def test_extra_missing_and_ndk_names_fail_exact_membership(self):
        base = dict(self.orders)
        for changed in (
                {"php": base["php"] + stdout({"apache2"})},
                {"php": base["php"] + stdout({"postgresql"})},
                {"dash": stdout({"libc++"})},
                {root: order.replace(stdout({"libc++"}), "") for root, order in base.items()}):
            self.orders = dict(base, **changed)
            self.events.clear()
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "source set mismatch"):
                prepare.prepare_profile(self.root, self.arch)

    def test_strict_output_rejects_paths_fields_blank_and_duplicate_rows(self):
        original = self.orders["php"]
        for line in ("zlib", "zlib packages/zlib extra", "zlib root-packages/zlib",
                     "zlib x11-packages/zlib", "zlib packages/php", "zlib packages/zlib/",
                     "zlib packages/../zlib", "zlib /packages/zlib", "../zlib packages/../zlib",
                     "php-fpm packages/php", "../x packages/../x", "\x00 packages/\x00", ""):
            self.orders["php"] = original + line + "\n"
            self.events.clear()
            with self.subTest(line=line), self.assertRaises(ValueError):
                prepare.prepare_profile(self.root, self.arch)
        for extra in (stdout({"zlib"}), stdout({"php"})):
            self.orders["php"] = original + extra
            self.events.clear()
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "duplicate"):
                prepare.prepare_profile(self.root, self.arch)

    def test_empty_solver_output_cannot_manufacture_source_names(self):
        self.orders = {root: "" for root in ROOTS}
        with self.assertRaisesRegex(ValueError, "source set mismatch"):
            prepare.prepare_profile(self.root, self.arch)

    def test_each_transform_failure_stops_later_stages(self):
        keys = list(self.variants)
        for index, key in enumerate(keys):
            for variant in self.variants.values():
                variant.reset_mock()
            self.events.clear()
            self.variants[key].side_effect = RuntimeError("failed " + key)
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, "failed"):
                prepare.prepare_profile(self.root, self.arch)
            for later in keys[index + 1:]:
                self.variants[later].assert_not_called()
            self.assertFalse(any(event.startswith("solver:") for event in self.events))
            self.variants[key].side_effect = self._variant(key)

    def test_solver_failure_stops_and_propagates(self):
        self.orders["sed"] = subprocess.CalledProcessError(1, ["python3", "scripts/buildorder.py"])
        with self.assertRaises(subprocess.CalledProcessError):
            prepare.prepare_profile(self.root, self.arch)
        self.assertNotIn("solver:coreutils", self.events)

    def test_caller_cannot_supply_pins_or_variant_evidence(self):
        for kwargs in ({"pins": {}}, {"source_variants": {}}, {"original": {}}, {"recipes": {}}):
            with self.subTest(kwargs=kwargs), self.assertRaises(TypeError):
                prepare.prepare_profile(self.root, self.arch, **kwargs)
        self.git.assert_not_called()
        self._no_transforms()

    def test_symlink_checkout_rejected_before_git(self):
        link = self.root / "linked"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            prepare.prepare_profile(link, self.arch)
        self.git.assert_not_called()
        self._no_transforms()


# Save before any test patch can replace the real callable.
_REAL_PRISTINE_VALIDATOR = profile.validate_pristine_sources


@unittest.skipUnless(
    os.environ.get("NEKOPORT_PHP_PREPARE_DISPOSABLE_CHECKOUT") and
    os.environ.get("NEKOPORT_PHP_PREPARE_ALLOW_MUTATION") == "yes",
    "explicit dedicated disposable checkout and mutation opt-in required")
class RealPrepareIntegrationTests(unittest.TestCase):
    def test_explicit_disposable_checkout(self):
        root = Path(os.environ["NEKOPORT_PHP_PREPARE_DISPOSABLE_CHECKOUT"]).resolve(strict=True)
        audit = FIXED_AUDIT_TREE.resolve()
        self.assertNotEqual(root, audit, "never mutate the shared original audit fixture")
        self.assertNotIn(audit, root.parents, "never mutate inside the shared original audit fixture")
        result = prepare.prepare_profile(root, "aarch64")
        self.assertEqual(result["sourceNames"], sorted(EXPECTED_SOURCES))
        self.assertEqual(list(result["buildOrders"]), list(ROOTS))
        self.assertEqual(set(result["sourceVariants"]),
                         {"php", "phpNotices", "support", "libyuv", "sourceOffer", "sourceGraph"})
        profile.validate_profile_metadata(result["profile"])
        json.dumps(result)


if __name__ == "__main__":
    unittest.main()
