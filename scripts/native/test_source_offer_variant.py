"""Offline exact-transform tests; shell checks only run host stubs, never Cargo."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import source_offer_variant as variant


class SourceOfferVariantTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.before = variant.expected_inputs()
        for relative, data in self.before.items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def test_exact_transform_preserves_non_build_files_and_collector_bytes(self):
        after = variant.transform(self.before)
        self.assertEqual(len(after), len(self.before) + 4)
        for path, data in self.before.items():
            if not path.endswith("/build.sh"):
                self.assertEqual(after[path], data)
        for name in variant.NAMES:
            self.assertEqual(after["packages/" + name + "/" + variant.HELPER],
                             variant._collector_bytes("extra_source_offer.py"))
        self.assertEqual(after["packages/librav1e/" + variant.CARGO_HELPER],
                         variant._collector_bytes("cargo_source_offer.py"))
        self.assertEqual(self.before, variant.expected_inputs())

    def test_all_shells_parse_and_hooks_follow_their_source_guards(self):
        after = variant.transform(self.before)
        for name in variant.NAMES:
            text = after["packages/" + name + "/build.sh"].decode()
            result = subprocess.run(["bash", "-n"], input=text, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        selinux = after["packages/libandroid-selinux/build.sh"]
        self.assertLess(selinux.index(b"NEKOPORT_SELINUX_GUARD_PY\n"), selinux.index(b"--kind selinux"))
        self.assertLess(selinux.index(b"--kind selinux"), selinux.index(b'\tcp -f'))
        avif = after["packages/libavif/build.sh"]
        self.assertIn(("nekoport-libyuv-" + variant.libyuv.LIBYUV_COMMIT + "/source-offer/libyuv").encode(), avif)
        self.assertLess(avif.index(b"\tnekoport_libyuv_source_guard supply"), avif.index(b"--kind libyuv"))
        rav1e = after["packages/librav1e/build.sh"]
        self.assertLess(rav1e.index(b"\tnekoport_rav1e_source_guard snapshot"), rav1e.index(b"--kind rav1e"))
        self.assertIn(b'$TERMUX_PKG_CACHEDIR/v0.8.1.tar.gz', rav1e)
        self.assertIn(b'--cargo-home "${CARGO_HOME:-$HOME/.cargo}"', rav1e)

    def test_apply_evidence_and_exact_replay_rejects_second_application(self):
        result = variant.apply_variant(self.root)
        self.assertEqual(variant._read(self.root), variant.transform(self.before))
        self.assertEqual(len(result["changedFiles"]), 7)
        for key in ("sourceOfferComplete", "sourceOfferPackaged", "legalApproval",
                    "sourceDependencyAllowlistChanged", "targetRepositoryGuardChanged",
                    "staticLibsepolRelinkingMaterialsArranged"):
            self.assertIs(result[key], False)
        self.assertTrue(result["requiresFreshOutput"])
        with self.assertRaisesRegex(ValueError, "exact post-support"):
            variant.apply_variant(self.root)

    def test_every_manifest_or_byte_drift_precedes_writes(self):
        cases = [dict(self.before, unexpected=b"new"), dict(self.before)]
        cases[1].pop(next(iter(cases[1])))
        cases.append(dict(self.before))
        path = "packages/libavif/build.sh"
        cases[-1][path] += b"# drift\n"
        for files in cases:
            with self.subTest(files=list(files)), mock.patch.object(Path, "write_bytes") as write:
                with self.assertRaisesRegex(ValueError, "exact post-support"):
                    variant.transform(files)
                write.assert_not_called()

    def test_existing_collector_cannot_be_overwritten(self):
        path = self.root / "packages/libavif" / variant.HELPER
        path.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "exact post-support"):
            variant.apply_variant(self.root)
        self.assertEqual(path.read_bytes(), b"keep")
        self.assertEqual((self.root / "packages/librav1e/build.sh").read_bytes(),
                         self.before["packages/librav1e/build.sh"])

    def test_symlinks_and_specials_rejected(self):
        path = self.root / "packages/libavif/unknown"
        path.symlink_to("missing")
        with self.assertRaisesRegex(ValueError, "link/special"):
            variant.apply_variant(self.root)
        link = self.root / "alias"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "real checkout"):
            variant.apply_variant(link)

    def test_full_lock_fetch_has_no_target_and_does_not_leak_environment(self):
        variant.apply_variant(self.root)
        recipe = self.root / "packages/librav1e/build.sh"
        # python3/cargo/setup are host stubs; none of the generated Python or
        # downloaded build scripts run in this sequencing-only test.
        shell = r'''
set -euo pipefail
termux_error_exit() { echo "$*" >&2; exit 91; }
termux_setup_rust() { :; }
termux_setup_cargo_c() { :; }
python3() { printf 'PY %s\n' "$*"; }
cargo() { printf 'CARGO target=%s args=%s\n' "${CARGO_BUILD_TARGET-unset}" "$*"; }
export TERMUX_PKG_SRCDIR=/fixed/source TERMUX_PKG_CACHEDIR=/fixed/cache
export TERMUX_PKG_BUILDER_DIR=/fixed/recipe TERMUX_OUTPUT_DIR=/fixed/output
export CARGO_TARGET_NAME=aarch64-linux-android CARGO_BUILD_TARGET=before
source "$1"
termux_step_pre_configure
printf 'AFTER target=%s\n' "$CARGO_BUILD_TARGET"
'''
        result = subprocess.run(["bash", "-c", shell, "test", str(recipe)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CARGO target=aarch64-linux-android args=fetch --locked --target aarch64-linux-android", result.stdout)
        self.assertIn("CARGO target=unset args=fetch --locked\n", result.stdout)
        self.assertIn("AFTER target=aarch64-linux-android", result.stdout)
        self.assertEqual(result.stdout.count("CARGO target="), 2)
        self.assertIn("/fixed/output/nekoport-source-rav1e-crates", result.stdout)

    def test_full_fetch_failure_stops_collection(self):
        variant.apply_variant(self.root)
        shell = r'''
set -euo pipefail
termux_error_exit() { exit 91; }
termux_setup_rust() { :; }
termux_setup_cargo_c() { :; }
python3() { case "$*" in *--cargo-home*) echo UNEXPECTED_COLLECT;; esac; }
cargo() { if [ "${CARGO_BUILD_TARGET-unset}" = unset ]; then return 7; fi; }
export TERMUX_PKG_SRCDIR=/src TERMUX_PKG_CACHEDIR=/cache TERMUX_PKG_BUILDER_DIR=/recipe
export TERMUX_OUTPUT_DIR=/output CARGO_TARGET_NAME=aarch64-linux-android
source "$1"
termux_step_pre_configure
'''
        result = subprocess.run(["bash", "-c", shell, "test", str(self.root / "packages/librav1e/build.sh")],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 91, result.stderr)
        self.assertNotIn("UNEXPECTED_COLLECT", result.stdout)

    def test_each_snapshot_failure_stops_the_build_hook(self):
        variant.apply_variant(self.root)
        shell = r'''
set -euo pipefail
termux_error_exit() { exit 91; }
python3() { case "$*" in *--kind*) return 6;; esac; }
cp() { echo UNEXPECTED_COPY; }
export TERMUX_PKG_SRCDIR=/src TERMUX_PKG_CACHEDIR=/cache TERMUX_PKG_BUILDER_DIR=/recipe
export TERMUX_OUTPUT_DIR=/output
source "$1"
termux_step_post_get_source
echo UNEXPECTED_AFTER
'''
        for name in variant.NAMES:
            with self.subTest(name=name):
                result = subprocess.run(["bash", "-c", shell, "test",
                                         str(self.root / "packages" / name / "build.sh")],
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 91, result.stderr)
                self.assertNotIn("UNEXPECTED", result.stdout)

    def test_registry_collection_failure_stops_the_build_hook(self):
        variant.apply_variant(self.root)
        shell = r'''
set -euo pipefail
termux_error_exit() { exit 91; }
termux_setup_rust() { :; }
termux_setup_cargo_c() { :; }
python3() { case "$*" in *--cargo-home*) return 6;; esac; }
cargo() { :; }
export TERMUX_PKG_SRCDIR=/src TERMUX_PKG_CACHEDIR=/cache TERMUX_PKG_BUILDER_DIR=/recipe
export TERMUX_OUTPUT_DIR=/output CARGO_TARGET_NAME=aarch64-linux-android
source "$1"
termux_step_pre_configure
echo UNEXPECTED_AFTER
'''
        result = subprocess.run(["bash", "-c", shell, "test", str(self.root / "packages/librav1e/build.sh")],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 91, result.stderr)
        self.assertNotIn("UNEXPECTED", result.stdout)


if __name__ == "__main__":
    unittest.main()
