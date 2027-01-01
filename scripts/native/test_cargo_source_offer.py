"""Synthetic offline tests. No Cargo, subprocess, target execution or network.

Only synthetic tests mock the module's INTERNAL pins to exercise archive
validation; production collect() has no caller-supplied-pin mechanism.
Run with Python 3.11+: python3.11 -m unittest discover -s scripts/native
  -p test_cargo_source_offer.py
"""

import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import tarfile
import tempfile
import unittest
from unittest import mock

import cargo_source_offer as offer


REAL_LOCK_SHA256 = "861482385bdef579e207bb371937dd49cb9ff47d9406c40660b760fa672d0589"
REAL_PINS = dict(offer._PINNED_SHA256)
EVIDENCE = Path("/root/workspace/NekoPort-validation/rav1e-source-check")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def crate_bytes(name, version, *, license_line='license = "MIT OR Apache-2.0"',
                extra=(), cargo=None, archive_format=tarfile.GNU_FORMAT):
    root = name + "-" + version
    if cargo is None:
        cargo = ('[package]\nname = "' + name + '"\nversion = "' + version + '"\n'
                 + license_line + '\n').encode()
    members = [(root + "/Cargo.toml", cargo, tarfile.REGTYPE),
               (root + "/src/lib.rs", b"pub fn complete_source() {}\n", tarfile.REGTYPE)]
    members.extend(extra)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=archive_format) as archive:
        for path, content, kind in members:
            info = tarfile.TarInfo(path)
            info.type = kind
            info.size = len(content)
            if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                info.linkname = "../../outside"
                info.size = 0
            archive.addfile(info, io.BytesIO(content))
    return gzip.compress(stream.getvalue(), mtime=0)


@unittest.skipIf(offer.tomllib is None, "synthetic archive tests require Python 3.11+ tomllib")
class SyntheticCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "source"
        self.source.mkdir()
        self.home = self.base / "cargo"
        self.cache = self.home / "registry" / "cache" / "index.crates.io-1949cf8c6b5b557f"
        self.cache.mkdir(parents=True)
        self.output = self.base / "offer"
        self.packages = []
        self.pins = {}
        # Internal-only fixture pins; never accepted by the production API.
        patcher = mock.patch.object(offer, "_PINNED_SHA256", self.pins)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, data in {
            "Cargo.toml": b'[package]\nname = "rav1e"\nversion = "0.8.1"\nlicense = "BSD-2-Clause"\n',
            "LICENSE": b"Synthetic root license\n",
            "PATENTS": b"Synthetic patent notice with non-UTF8 byte: \xff\n",
        }.items():
            (self.source / name).write_bytes(data)
            self.pins[name] = digest(data)
        self.add_crate("dep", "1.0.0", extra=[
            ("dep-1.0.0/LICENSE-MIT", b"Synthetic MIT notice\n", tarfile.REGTYPE),
            ("dep-1.0.0/nested/NOTICE.txt", b"Nested notice\n", tarfile.REGTYPE),
            ("dep-1.0.0/COPYING", b"Copying notice\n", tarfile.REGTYPE),
            ("dep-1.0.0/COPYRIGHT", b"Copyright notice\n", tarfile.REGTYPE),
            ("dep-1.0.0/tests/LICENSE", b"Test fixture; not an upstream notice\n", tarfile.REGTYPE),
        ])
        self.add_crate("dep", "2.0.0+build.1", license_line='license-file = "legal/terms"', extra=[
            ("dep-2.0.0+build.1/legal/terms", b"Actual declared custom terms\n", tarfile.REGTYPE),
        ])
        self.add_crate("host_only", "0.4.0")

    def write_lock(self, text=None):
        if text is None:
            text = ('version = 4\n\n[[package]]\nname = "rav1e"\nversion = "0.8.1"\n'
                    '\n[[package]]\nname = "ivf"\nversion = "0.1.4"\n')
            for package in self.packages:
                text += ('\n[[package]]\nname = "' + package["name"] + '"\nversion = "'
                         + package["version"] + '"\nsource = "' + offer.REGISTRY_SOURCE
                         + '"\nchecksum = "' + package["checksum"] + '"\n')
        data = text.encode()
        (self.source / "Cargo.lock").write_bytes(data)
        self.pins["Cargo.lock"] = digest(data)

    def add_crate(self, name, version, **kwargs):
        data = crate_bytes(name, version, **kwargs)
        package = {"name": name, "version": version, "checksum": digest(data)}
        self.packages.append(package)
        (self.cache / (name + "-" + version + ".crate")).write_bytes(data)
        self.write_lock()
        return data

    def replace_first(self, data):
        self.packages[0]["checksum"] = digest(data)
        (self.cache / "dep-1.0.0.crate").write_bytes(data)
        self.write_lock()

    def collect(self):
        return offer.collect(self.source, self.home, self.output)

    def reject(self, pattern=None):
        with self.assertRaisesRegex(offer.CargoSourceOfferError, pattern or ".+"):
            self.collect()
        self.assertFalse(os.path.lexists(self.output), "validation must not create output")

    def test_complete_exact_archive_copy_and_manifest_scope(self):
        # Any accidental network call would fail this otherwise successful test.
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network forbidden")):
            result = self.collect()
        self.assertEqual(result, json.loads((self.output / "manifest.json").read_bytes()))
        self.assertEqual(result["registryArchiveCount"], 3)
        self.assertFalse(result["sourceOfferComplete"])
        self.assertTrue(result["registryArchivesComplete"])
        self.assertFalse(result["phpSourceOfferComplete"])
        self.assertFalse(result["allSourceHostToolchain"])
        self.assertFalse(result["legalCompatibilityReviewed"])
        self.assertFalse(result["allPackagesLinkedIntoTarget"])
        self.assertFalse(result["rav1eReleaseSourceArchiveIncluded"])
        self.assertIn("host-build-test-target-superset", result["selection"])
        self.assertEqual([p["name"] for p in result["crates"]], ["dep", "dep", "host_only"])
        for name in self.pins:
            self.assertEqual((self.source / name).read_bytes(), (self.output / name).read_bytes())
        for record in result["crates"]:
            copied = (self.output / record["archive"]).read_bytes()
            self.assertEqual(copied, (self.cache / Path(record["archive"]).name).read_bytes())
            self.assertEqual(record["checksum"], digest(copied))
            self.assertEqual(record["size"], len(copied))
            self.assertEqual(record["sourceUrl"], "https://crates.io/api/v1/crates/"
                             + record["name"] + "/" + record["version"] + "/download")
        dep, custom, host = result["crates"]
        self.assertEqual(dep["licenseExpression"], "MIT OR Apache-2.0")
        self.assertEqual({p["path"] for p in dep["noticeFiles"]}, {
            "dep-1.0.0/LICENSE-MIT", "dep-1.0.0/COPYING", "dep-1.0.0/COPYRIGHT", "dep-1.0.0/nested/NOTICE.txt"})
        self.assertEqual(custom["licenseFile"], "legal/terms")
        self.assertIsNone(custom["licenseExpression"])
        self.assertEqual(custom["noticeFiles"][0]["path"], "dep-2.0.0+build.1/legal/terms")
        self.assertEqual(host["licenseMetadataStatus"], "expression-without-notices")
        self.assertFalse(host["noticeFilesPresent"])

    def test_copies_preflight_bytes_even_if_cache_later_changes(self):
        original = offer._inspect_crate
        expected = (self.cache / "dep-1.0.0.crate").read_bytes()

        def mutate_after_inspection(data, package):
            result = original(data, package)
            if package["name"] == "host_only":
                (self.cache / "dep-1.0.0.crate").write_bytes(b"changed after preflight")
            return result

        with mock.patch.object(offer, "_inspect_crate", side_effect=mutate_after_inspection):
            self.collect()
        self.assertEqual((self.output / "crates" / "dep-1.0.0.crate").read_bytes(), expected)

    def test_standalone_cli_flag_contract(self):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(offer.main(["--source", str(self.source), "--cargo-home", str(self.home),
                                         "--output", str(self.output)]), 0)
        self.assertIn("Collected 3 locked registry archives", output.getvalue())
        self.assertTrue((self.output / "manifest.json").is_file())

    def test_preserves_existing_output(self):
        self.output.mkdir()
        marker = self.output / "untouched"
        marker.write_bytes(b"keep")
        with self.assertRaisesRegex(offer.CargoSourceOfferError, "entirely new"):
            self.collect()
        self.assertEqual(marker.read_bytes(), b"keep")

    def test_dangling_output_symlink_rejected(self):
        self.output.symlink_to(self.base / "missing")
        with self.assertRaisesRegex(offer.CargoSourceOfferError, "entirely new"):
            self.collect()
        self.assertTrue(self.output.is_symlink())

    def test_output_parent_not_auto_created(self):
        self.output = self.base / "absent-parent" / "offer"
        self.reject("directory")
        self.assertFalse(self.output.parent.exists())

    def test_lock_drift_and_not_learned_from_cache(self):
        with (self.source / "Cargo.lock").open("ab") as stream:
            stream.write(b"\n# untrusted drift\n")
        self.reject("checksum drift")

    def test_all_four_fixed_inputs_are_checked(self):
        for name in ("Cargo.toml", "LICENSE", "PATENTS"):
            with self.subTest(name=name):
                path = self.source / name
                original = path.read_bytes()
                path.write_bytes(original + b"drift")
                self.reject("checksum drift")
                path.write_bytes(original)

    def test_registry_checksum_mismatch(self):
        (self.cache / "dep-1.0.0.crate").write_bytes(b"not locked bytes")
        self.reject("checksum mismatch")

    def test_missing_archive_even_for_unreferenced_host_superset(self):
        (self.cache / "host_only-0.4.0.crate").unlink()
        self.reject("missing or ambiguous")

    def test_multiple_matching_cache_archives_rejected(self):
        other = self.cache.parent / "index.crates.io-0000000000000000"
        other.mkdir()
        (other / "dep-1.0.0.crate").write_bytes((self.cache / "dep-1.0.0.crate").read_bytes())
        self.reject("ambiguous")

    def test_alternate_registry_cache_not_used(self):
        renamed = self.cache.with_name("unknown-registry-1949cf8c6b5b557f")
        self.cache.rename(renamed)
        self.reject("no index.crates.io")

    def test_missing_checksum_unknown_registry_git_and_duplicate_lock(self):
        original = (self.source / "Cargo.lock").read_text()
        mutations = [
            original.replace('checksum = "' + self.packages[0]["checksum"] + '"\n', "", 1),
            original.replace(offer.REGISTRY_SOURCE, "registry+https://example.invalid/index", 1),
            original.replace(offer.REGISTRY_SOURCE, "git+https://example.invalid/project#abcdef", 1),
            original + '\n[[package]]\nname = "dep"\nversion = "1.0.0"\n',
            original.replace('name = "dep"', 'name = "../dep"', 1),
            original.replace('version = "1.0.0"', 'version = "../../outside"', 1),
            original.replace('version = 4', 'version = 3', 1),
            original.replace('name = "ivf"', 'name = "unexpected-local"', 1),
            original.replace('version = 4', 'version = 4\nversion = 4', 1),
        ]
        for text in mutations:
            with self.subTest(text=text[:100]):
                self.write_lock(text)
                self.reject()

    def test_invalid_utf8_or_toml(self):
        for cargo in (b"\xff", b"[package\n", b'[package]\nname="dep"\nname="dup"\n'):
            with self.subTest(cargo=cargo):
                self.replace_first(crate_bytes("dep", "1.0.0", cargo=cargo))
                self.reject("TOML")

    def test_archive_metadata_identity_and_missing_license(self):
        for cargo in (
            b'[package]\nname="different"\nversion="1.0.0"\nlicense="MIT"\n',
            b'[package]\nname="dep"\nversion="9.0.0"\nlicense="MIT"\n',
            b'[package]\nname="dep"\nversion="1.0.0"\n',
            b'[package]\nname="dep"\nversion="1.0.0"\nlicense=""\n',
            b'[package]\nname="dep"\nversion="1.0.0"\nlicense=["MIT"]\n',
            b'[package]\nname="dep"\nversion="1.0.0"\nlicense-file="absent"\n',
            b'[package]\nname="dep"\nversion="1.0.0"\nlicense="MIT"\nlicense-file="absent"\n',
            b'[package]\nname="dep"\nversion="1.0.0"\nlicense-file="../LICENSE"\n',
            b'[package]\nname="dep"\nversion="1.0.0"\nlicense-file="/LICENSE"\n',
            b'[package]\nname="dep"\nversion="1.0.0"\nlicense-file=""\n',
        ):
            with self.subTest(cargo=cargo):
                self.replace_first(crate_bytes("dep", "1.0.0", cargo=cargo))
                self.reject()

    def test_empty_declared_license_rejected(self):
        self.replace_first(crate_bytes("dep", "1.0.0", license_line='license-file="LICENSE"', extra=[
            ("dep-1.0.0/LICENSE", b"", tarfile.REGTYPE)]))
        self.reject("license-file")

    def test_unsafe_paths_and_member_types(self):
        for path, kind in (
            ("../outside", tarfile.REGTYPE),
            ("/absolute", tarfile.REGTYPE),
            ("dep-1.0.0/../outside", tarfile.REGTYPE),
            ("dep-1.0.0/a//b", tarfile.REGTYPE),
            ("dep-1.0.0/./b", tarfile.REGTYPE),
            ("dep-1.0.0/back\\slash", tarfile.REGTYPE),
            ("dep-1.0.0/control\nchar", tarfile.REGTYPE),
            ("wrong-root/LICENSE", tarfile.REGTYPE),
            ("dep-1.0.0/C:/file", tarfile.REGTYPE),
            ("dep-1.0.0/link", tarfile.SYMTYPE),
            ("dep-1.0.0/hardlink", tarfile.LNKTYPE),
            ("dep-1.0.0/fifo", tarfile.FIFOTYPE),
            ("dep-1.0.0/device", tarfile.CHRTYPE),
        ):
            with self.subTest(path=path, kind=kind):
                self.replace_first(crate_bytes("dep", "1.0.0", extra=[(path, b"", kind)]))
                self.reject()
        self.assertFalse((self.base / "outside").exists())

    def test_duplicate_and_file_directory_conflict(self):
        for extra in (
            [("dep-1.0.0/src/lib.rs", b"duplicate", tarfile.REGTYPE)],
            [("dep-1.0.0/file", b"regular", tarfile.REGTYPE),
             ("dep-1.0.0/file/nested", b"conflict", tarfile.REGTYPE)],
            [("dep-1.0.0/same", b"", tarfile.DIRTYPE),
             ("dep-1.0.0/same", b"", tarfile.DIRTYPE)],
        ):
            with self.subTest(extra=extra):
                self.replace_first(crate_bytes("dep", "1.0.0", extra=extra))
                self.reject("duplicate|conflict")

    def test_truncated_bad_gzip_and_hidden_tar(self):
        good = crate_bytes("dep", "1.0.0")
        raw = gzip.decompress(good)
        for bad in (b"not gzip", good[:-8], gzip.compress(raw + b"hidden payload"),
                    gzip.compress(raw + raw), gzip.compress(raw[:600])):
            with self.subTest(length=len(bad)):
                self.replace_first(bad)
                self.reject()

    def test_no_extraction_regular_directory_allowed(self):
        self.replace_first(crate_bytes("dep", "1.0.0", extra=[
            ("dep-1.0.0/legal/", b"", tarfile.DIRTYPE),
            ("dep-1.0.0/legal/LICENSE", b"nested", tarfile.REGTYPE)]))
        result = self.collect()
        self.assertEqual(result["crates"][0]["noticeFiles"][0]["path"], "dep-1.0.0/legal/LICENSE")
        self.assertFalse((self.output / "dep-1.0.0").exists())
        self.assertFalse((self.source / "dep-1.0.0").exists())

    def test_pax_gnu_long_paths_are_metadata_not_filesystem_extraction(self):
        path = "dep-1.0.0/" + "nested" * 25 + "/NOTICE"
        for archive_format in (tarfile.PAX_FORMAT, tarfile.GNU_FORMAT):
            with self.subTest(archive_format=archive_format):
                data = crate_bytes("dep", "1.0.0", archive_format=archive_format,
                                   extra=[(path, b"long-name notice", tarfile.REGTYPE)])
                metadata, _ = offer._inspect_crate(data, self.packages[0])
                self.assertEqual(metadata["noticeFiles"][0]["path"], path)
                unsafe = "dep-1.0.0/" + "nested" * 25 + "/../NOTICE"
                with self.assertRaisesRegex(offer.CargoSourceOfferError, "unsafe"):
                    offer._inspect_crate(crate_bytes("dep", "1.0.0", archive_format=archive_format,
                                                    extra=[(unsafe, b"", tarfile.REGTYPE)]), self.packages[0])

    def test_symlink_archive_and_input_directories(self):
        path = self.cache / "dep-1.0.0.crate"
        actual = self.base / "actual.crate"
        path.rename(actual)
        path.symlink_to(actual)
        self.reject("symlink")

    def test_symlink_source_file(self):
        actual = self.base / "actual-license"
        path = self.source / "LICENSE"
        path.rename(actual)
        path.symlink_to(actual)
        self.reject("non-regular/symlink")

    def test_symlink_cache_directory(self):
        actual = self.base / "real-cache"
        self.cache.rename(actual)
        self.cache.symlink_to(actual, target_is_directory=True)
        self.reject("symlink")

    def test_symlink_ancestor_and_parent_traversal(self):
        alias = self.base / "alias"
        alias.symlink_to(self.base, target_is_directory=True)
        for source in (alias / "source", self.source / ".." / "source"):
            with self.subTest(source=source):
                with self.assertRaises(offer.CargoSourceOfferError):
                    offer.collect(source, self.home, self.output)
                self.assertFalse(self.output.exists())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "host does not support FIFO fixtures")
    def test_special_cache_file_rejected_without_opening(self):
        os.mkfifo(self.cache / "special.crate")
        self.reject("special")

    def test_all_resource_limits_fail_before_output(self):
        limits = {
            "MAX_SOURCE_BYTES": 1, "MAX_ARCHIVE_BYTES": 1,
            "MAX_ARCHIVE_TOTAL": 1, "MAX_TAR_BYTES": 512,
            "MAX_TAR_TOTAL": 1, "MAX_MEMBER_BYTES": 1,
            "MAX_TOML_BYTES": 1, "MAX_MEMBERS": 1,
            "MAX_PACKAGES": 1, "MAX_CACHE_DIRS": 0,
            "MAX_CACHE_ENTRIES": 1, "MAX_PATH_BYTES": 1,
        }
        for name, value in limits.items():
            with self.subTest(limit=name), mock.patch.object(offer, name, value):
                self.reject()

    def test_python310_explicit_error_no_fallback(self):
        with mock.patch.object(offer, "tomllib", None):
            self.reject("Python 3.11.*no fallback")


class FixedPinTests(unittest.TestCase):
    def test_exact_production_lock_and_manifest_pins(self):
        self.assertEqual(offer.RAV1E_LOCK_SHA256, REAL_LOCK_SHA256)
        self.assertEqual(REAL_PINS["Cargo.lock"], REAL_LOCK_SHA256)
        self.assertEqual(REAL_PINS["Cargo.toml"], "1ebf698989fc1817e6c61f4293dea634cf5823f48c6bfccb615248257819a565")
        self.assertEqual(set(REAL_PINS), {"Cargo.lock", "Cargo.toml", "LICENSE", "PATENTS"})

    def test_caller_cannot_supply_or_learn_checksum_pins(self):
        with self.assertRaises(TypeError):
            offer.collect("source", "cargo", "output", expected_checksums={})
        with self.assertRaisesRegex(offer.CargoSourceOfferError, "checksum drift"):
            offer._parse_lock(b'version=4\n[[package]]\nname="attacker"\nversion="1.0.0"\n')

    def test_real_fixed_lock_and_four_source_bytes_when_available(self):
        if offer.tomllib is None:
            self.skipTest("real fixed TOML validation requires Python 3.11+")
        if not (EVIDENCE / "Cargo.lock").is_file():
            self.skipTest("local fixed rav1e evidence absent; no network fetch attempted")
        files = offer._source_files(EVIDENCE)
        packages = offer._parse_lock(files["Cargo.lock"])
        self.assertGreater(len(packages), 200)
        self.assertTrue(all(offer._CHECKSUM.fullmatch(p["checksum"]) for p in packages))
        self.assertIn("wasm-bindgen", {p["name"] for p in packages})
        self.assertIn("criterion", {p["name"] for p in packages})

    def test_optional_actual_fetched_cache_offline_only(self):
        cache_home = os.environ.get("NEKOPORT_RAV1E_FETCHED_CARGO_HOME")
        if not cache_home:
            self.skipTest("actual fetched cache not configured; set NEKOPORT_RAV1E_FETCHED_CARGO_HOME; no networking")
        if offer.tomllib is None:
            self.skipTest("actual cached-archive validation requires Python 3.11+")
        if not (Path(cache_home) / "registry" / "cache").is_dir():
            self.skipTest("configured actualfetch cache absent; no networking")
        if not (EVIDENCE / "Cargo.lock").is_file():
            self.skipTest("fixed rav1e source evidence absent; no networking")
        with tempfile.TemporaryDirectory() as directory:
            result = offer.collect(EVIDENCE, cache_home, Path(directory) / "offer")
            self.assertFalse(result["sourceOfferComplete"])
            self.assertTrue(result["registryArchivesComplete"])
            self.assertEqual(result["lockSha256"], REAL_LOCK_SHA256)
            self.assertGreater(result["registryArchiveCount"], 200)


if __name__ == "__main__":
    unittest.main()
