#!/usr/bin/env python3
"""Synthetic offline tests; fixed-evidence tests are explicitly opt-in.

Run: python3 -m unittest discover -s scripts/native -p test_extra_source_offer.py
EXTRA_SOURCE_SELINUX / EXTRA_SOURCE_LIBYUV / EXTRA_SOURCE_RAV1E may name the
original fixed inputs for additional integration tests. No fetch or tool runs.
"""

import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock

import extra_source_offer as offer


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "input"
        self.source.mkdir()
        self.output = self.root / "output"

    def tree(self, kind="libyuv"):
        files = {"LICENSE": b"synthetic license\n", "src/code.c": b"int example;\n",
                 "tool.sh": b"#!/bin/sh\nexit 0\n"}
        if kind == "selinux":
            files["python/audit2allow/audit2allow"] = b"#!/usr/bin/python3\npass\n"
        for relative, data in files.items():
            path = self.source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(0o755 if relative in ("tool.sh", "python/audit2allow/audit2allow") else 0o644)
        if kind == "selinux":
            (self.source / "python/audit2allow/audit2why").symlink_to("audit2allow")
        pins = copy.deepcopy(offer._PINS)
        pin = pins[kind]
        pin["regularFileCount"] = len(files)
        pin["sourceSha256"] = offer._tree_digest({p: (d, 0o644) for p, d in files.items()})
        if kind == "libyuv":
            pin["fileSha256"] = {"LICENSE": hashlib.sha256(files["LICENSE"]).hexdigest()}
        patch = mock.patch.object(offer, "_PINS", pins)
        patch.start()
        self.addCleanup(patch.stop)
        return pin

    def refuse(self, kind="libyuv", source=None, output=None):
        output = self.output if output is None else output
        with self.assertRaises((OSError, ValueError, UnicodeError)):
            offer.collect(kind, self.source if source is None else source, output)
        self.assertFalse(output.exists(), "preflight failure must not create output")
        self.assertFalse(output.is_symlink())

    def test_libyuv_all_files_modes_and_metadata_separation(self):
        pin = self.tree()
        result = offer.collect("libyuv", self.source, self.output)
        self.assertEqual(result["pins"], pin)
        self.assertFalse(result["sourceOfferComplete"])
        self.assertFalse(result["legalApproval"])
        self.assertEqual(result["counts"]["originalRegularFiles"], 3)
        self.assertEqual(result["counts"]["materializedRegularFiles"], 3)
        self.assertEqual((self.output / "source/src/code.c").read_bytes(), b"int example;\n")
        self.assertEqual(stat.S_IMODE((self.output / "source/tool.sh").stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((self.output / "source/LICENSE").stat().st_mode), 0o644)
        persisted = json.loads((self.output / "source-manifest.json").read_bytes())
        self.assertEqual(persisted, result)
        self.assertNotIn(str(self.root), json.dumps(persisted))
        self.assertFalse((self.output / "source/source-manifest.json").exists())
        self.assertEqual(sorted(str(p.relative_to(self.output / "source"))
                                for p in (self.output / "source").rglob("*") if p.is_file()),
                         ["LICENSE", "src/code.c", "tool.sh"])

    def test_selinux_exact_link_materialized_and_root_git_ignored(self):
        self.tree("selinux")
        git = self.source / ".git"
        git.mkdir()
        (git / "HEAD").write_bytes(b"not trusted git identity\n")
        (git / "untrusted-private-link").symlink_to("/nonexistent")
        result = offer.collect("selinux", self.source, self.output)
        destination = self.output / "source/python/audit2allow/audit2why"
        self.assertFalse(destination.is_symlink())
        self.assertEqual(destination.read_bytes(), (self.source / "python/audit2allow/audit2allow").read_bytes())
        self.assertTrue(result["rootGitExcluded"])
        self.assertFalse(result["gitIdentityTrusted"])
        self.assertFalse((self.output / "source/.git").exists())
        records = {item["path"]: item for item in result["files"]}
        link = records["python/audit2allow/audit2why"]
        self.assertEqual(link["originalType"], "symlink")
        self.assertEqual(link["target"], "audit2allow")
        self.assertEqual(link["sha256"], hashlib.sha256(b"audit2allow").hexdigest())
        self.assertEqual(link["materializedSha256"], hashlib.sha256(destination.read_bytes()).hexdigest())
        for path in (self.output / "source").rglob("*"):
            self.assertIn(stat.S_IFMT(path.lstat().st_mode), (stat.S_IFDIR, stat.S_IFREG))

    def test_no_git_needed_for_selinux(self):
        self.tree("selinux")
        self.assertFalse(offer.collect("selinux", self.source, self.output)["rootGitExcluded"])

    def test_rav1e_original_bytes_not_extracted(self):
        archive = self.root / "input.tar.gz"
        data = b"synthetic unmodified archive bytes\0\xff"
        archive.write_bytes(data)
        pins = copy.deepcopy(offer._PINS)
        pins["rav1e"].update(archiveBytes=len(data), sourceSha256=hashlib.sha256(data).hexdigest())
        with mock.patch.object(offer, "_PINS", pins):
            manifest = offer.collect("rav1e", archive, self.output)
        self.assertEqual((self.output / "source/rav1e-0.8.1.tar.gz").read_bytes(), data)
        self.assertFalse(manifest["archiveExtracted"])
        self.assertFalse(manifest["archiveMemberEvidenceIndependentlyChecked"])
        self.assertEqual(manifest["files"][0]["path"], "rav1e-0.8.1.tar.gz")

    def test_rav1e_wrong_length_and_digest(self):
        archive = self.root / "input.tar.gz"
        archive.write_bytes(b"wrong")
        self.refuse("rav1e", archive)
        pins = copy.deepcopy(offer._PINS)
        pins["rav1e"]["archiveBytes"] = 5
        with mock.patch.object(offer, "_PINS", pins):
            self.refuse("rav1e", archive)

    def test_drift(self):
        self.tree()
        (self.source / "src/code.c").write_bytes(b"changed")
        self.refuse()

    def test_extra(self):
        self.tree()
        (self.source / "extra").write_bytes(b"extra")
        self.refuse()

    def test_missing(self):
        self.tree()
        (self.source / "LICENSE").unlink()
        self.refuse()

    def test_extra_empty_directory(self):
        self.tree()
        (self.source / "empty").mkdir()
        self.refuse()

    def test_separate_license_pin_checked(self):
        pin = self.tree()
        pin["fileSha256"]["LICENSE"] = "0" * 64
        self.refuse()

    def test_unknown_link_and_directory_link_and_dangling_link(self):
        self.tree()
        link = self.source / "extra"
        for target in ("LICENSE", "src", "does-not-exist"):
            with self.subTest(target=target):
                link.symlink_to(target)
                self.refuse()
                link.unlink()

    def test_retargeted_or_missing_selinux_link(self):
        self.tree("selinux")
        link = self.source / "python/audit2allow/audit2why"
        link.unlink()
        self.refuse("selinux")
        link.symlink_to("../../LICENSE")
        self.refuse("selinux")
        link.unlink()
        link.write_bytes(b"ordinary replacement")
        self.refuse("selinux")

    def test_selinux_link_target_replaced_with_link(self):
        self.tree("selinux")
        target = self.source / "python/audit2allow/audit2allow"
        target.unlink()
        target.symlink_to("../../../LICENSE")
        self.refuse("selinux")

    def test_git_metadata_policy(self):
        self.tree()
        git = self.source / ".git"
        git.mkdir()
        self.refuse()
        git.rmdir()
        (self.source / "src/.git").mkdir()
        self.refuse()

    def test_selinux_git_must_be_real_root_directory(self):
        self.tree("selinux")
        git = self.source / ".git"
        git.symlink_to("src")
        self.refuse("selinux")
        git.unlink()
        git.write_bytes(b"gitdir: elsewhere")
        self.refuse("selinux")
        git.unlink()
        (self.source / "src/.git").mkdir()
        self.refuse("selinux")

    def test_gitmodules_rejected_at_any_depth(self):
        self.tree()
        for relative in (".gitmodules", "src/.gitmodules"):
            with self.subTest(relative=relative):
                path = self.source / relative
                path.write_bytes(b"[submodule]\n")
                self.refuse()
                path.unlink()

    def test_special_fifo(self):
        self.tree()
        os.mkfifo(self.source / "fifo")
        self.refuse()

    def test_elf_ar_and_thin_ar_magic(self):
        pin = self.tree()
        for magic in (b"\x7fELF", b"!<arch>\n", b"!<thin>\n"):
            with self.subTest(magic=magic):
                (self.source / "src/code.c").write_bytes(magic + b"payload")
                self.refuse()
        self.assertEqual(pin["regularFileCount"], 3)

    def test_unsafe_names(self):
        self.tree()
        for name in ("back\\slash", "new\nline", "control\x01"):
            with self.subTest(name=name):
                path = self.source / name
                path.write_bytes(b"unsafe")
                self.refuse()
                path.unlink()

    def test_caps(self):
        self.tree()
        for key, value in (("MAX_FILE_BYTES", 2), ("MAX_TOTAL_BYTES", 2),
                           ("MAX_ENTRIES", 1), ("MAX_DEPTH", 1), ("MAX_PATH_BYTES", 2)):
            with self.subTest(key=key), mock.patch.object(offer, key, value):
                self.refuse()

    def test_materialized_link_bytes_also_obey_total_cap(self):
        self.tree("selinux")
        total = sum(len(path.read_bytes()) for path in self.source.rglob("*")
                    if path.is_file() and not path.is_symlink())
        with mock.patch.object(offer, "MAX_TOTAL_BYTES", total):
            self.refuse("selinux")

    def test_input_root_and_ancestor_links(self):
        self.tree()
        link = self.root / "alias"
        link.symlink_to(self.source, target_is_directory=True)
        self.refuse(source=link)
        parent_alias = self.root / "parent-alias"
        parent_alias.symlink_to(self.root, target_is_directory=True)
        self.refuse(source=parent_alias / "input")
        self.refuse(source=parent_alias / "input/../input")

    def test_archive_input_symlink_and_ancestor_link(self):
        real = self.root / "archive"
        real.write_bytes(b"data")
        link = self.root / "archive-link"
        link.symlink_to(real)
        self.refuse("rav1e", source=link)
        alias = self.root / "parent-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.refuse("rav1e", source=alias / "archive")

    def test_output_parent_link_missing_or_traversal(self):
        self.tree()
        alias = self.root / "parent-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.refuse(output=alias / "new")
        self.refuse(output=self.root / "missing/new")
        self.refuse(output=self.root / "input/../new")

    def test_output_must_not_modify_input_tree(self):
        self.tree()
        self.refuse(output=self.source / "new-output")
        self.refuse(output=self.source / "src/new-output")
        self.assertEqual((self.source / "src/code.c").read_bytes(), b"int example;\n")

    def test_existing_output_any_type_preserved(self):
        self.tree()
        self.output.write_bytes(b"keep")
        with self.assertRaises((OSError, ValueError)):
            offer.collect("libyuv", self.source, self.output)
        self.assertEqual(self.output.read_bytes(), b"keep")
        self.output.unlink()
        self.output.mkdir()
        (self.output / "sentinel").write_bytes(b"keep")
        with self.assertRaises((OSError, ValueError)):
            offer.collect("libyuv", self.source, self.output)
        self.assertEqual((self.output / "sentinel").read_bytes(), b"keep")

    def test_dangling_output_refused_without_touching_link(self):
        self.tree()
        self.output.symlink_to("nonexistent")
        with self.assertRaises((OSError, ValueError)):
            offer.collect("libyuv", self.source, self.output)
        self.assertEqual(os.readlink(self.output), "nonexistent")
        self.assertFalse((self.root / "nonexistent").exists())

    def test_source_double_read_change_fails_without_any_writes(self):
        self.tree()
        original_reader = offer._read_tree
        calls = 0
        def mutate(source, pin):
            nonlocal calls
            calls += 1
            if calls == 2:
                (self.source / "src/code.c").write_bytes(b"drift before recheck")
            return original_reader(source, pin)
        with mock.patch.object(offer, "_read_tree", side_effect=mutate), \
                mock.patch.object(offer.os, "mkdir", side_effect=AssertionError("unexpected write")):
            self.refuse()
        self.assertEqual(calls, 2)

    def test_mode_only_recheck_drift(self):
        self.tree()
        original_reader = offer._read_tree
        calls = 0
        def mutate(source, pin):
            nonlocal calls
            calls += 1
            if calls == 2:
                (self.source / "src/code.c").chmod(0o755)
            return original_reader(source, pin)
        with mock.patch.object(offer, "_read_tree", side_effect=mutate):
            self.refuse()

    def test_output_appearing_during_preflight_is_not_overwritten(self):
        self.tree()
        original_reader = offer._read_tree
        calls = 0
        def appear(source, pin):
            nonlocal calls
            result = original_reader(source, pin)
            calls += 1
            if calls == 2:
                self.output.write_bytes(b"concurrent owner")
            return result
        with mock.patch.object(offer, "_read_tree", side_effect=appear):
            with self.assertRaises((OSError, ValueError)):
                offer.collect("libyuv", self.source, self.output)
        self.assertEqual(self.output.read_bytes(), b"concurrent owner")

    def test_invalid_kind_and_cli_failure(self):
        self.refuse("unsupported")
        with mock.patch("sys.stderr"):
            self.assertEqual(offer.main(["--kind", "libyuv", "--source", str(self.source),
                                         "--output", str(self.output)]), 1)
        self.assertFalse(self.output.exists())

    def test_cli_success_and_existing_output_nonzero(self):
        self.tree()
        args = ["--kind", "libyuv", "--source", str(self.source), "--output", str(self.output)]
        self.assertEqual(offer.main(args), 0)
        before = (self.output / "source-manifest.json").read_bytes()
        with mock.patch("sys.stderr"):
            self.assertEqual(offer.main(args), 1)
        self.assertEqual((self.output / "source-manifest.json").read_bytes(), before)

    def test_exclusive_writer_refuses_overwrite(self):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            offer._exclusive_file(fd, "once", b"first", 0o644)
            with self.assertRaises(FileExistsError):
                offer._exclusive_file(fd, "once", b"second", 0o644)
        finally:
            os.close(fd)
        self.assertEqual((self.root / "once").read_bytes(), b"first")

    def test_digest_sorts_full_lines_and_gnu_escapes(self):
        files = {"z": (b"first", 0o644), "a": (b"second", 0o755),
                 "new\nline": (b"third", 0o644), "back\\slash": (b"fourth", 0o644)}
        lines = []
        for path, (data, _) in files.items():
            name = ("./" + path).encode()
            transformed = name.replace(b"\\", b"\\\\").replace(b"\n", b"\\n")
            line = hashlib.sha256(data).hexdigest().encode() + b"  " + transformed + b"\n"
            lines.append((b"\\" if transformed != name else b"") + line)
        expected = hashlib.sha256(b"".join(sorted(lines))).hexdigest()
        self.assertEqual(offer._tree_digest(files), expected)
        path_sorted = hashlib.sha256(b"".join(line for _, line in sorted(zip(files, lines)))).hexdigest()
        self.assertNotEqual(expected, path_sorted)


class FixedInputTests(unittest.TestCase):
    def check_fixed(self, kind, environment):
        source = os.environ.get(environment)
        if not source:
            self.skipTest(environment + " not set: fixed upstream evidence not exercised")
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "snapshot"
            manifest = offer.collect(kind, source, output)
            self.assertEqual(manifest["pins"], offer._PINS[kind])
            self.assertFalse(manifest["sourceOfferComplete"])
            self.assertFalse(manifest["legalApproval"])
            self.assertTrue((output / "source-manifest.json").is_file())
            for entry in (output / "source").rglob("*"):
                self.assertFalse(entry.is_symlink())
                self.assertTrue(entry.is_file() or entry.is_dir())

    def test_selinux_fixed(self):
        self.check_fixed("selinux", "EXTRA_SOURCE_SELINUX")

    def test_libyuv_fixed(self):
        self.check_fixed("libyuv", "EXTRA_SOURCE_LIBYUV")

    def test_rav1e_fixed(self):
        self.check_fixed("rav1e", "EXTRA_SOURCE_RAV1E")


if __name__ == "__main__":
    unittest.main()
