#!/usr/bin/env python3
"""Offline fixtures for the license-only util-linux transformation.

Pure tests use explicitly synthetic recipe/source bytes and patched SHA pins;
production pins are never derived from those fixtures. Optional integration tests
compare all real recipe pins and invoke the real Termux license/subpackage stages.
No downloads, compiler, build-package entry point, or target executable is used.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import util_linux_variant as variant


ORIGINAL_BUILD = b'''TERMUX_PKG_HOMEPAGE=https://en.wikipedia.org/wiki/Util-linux
TERMUX_PKG_DESCRIPTION="Miscellaneous system utilities"
TERMUX_PKG_LICENSE="GPL-3.0-or-later, GPL-2.0-or-later, LGPL-2.1-or-later, BSD 3-Clause, BSD, ISC"
TERMUX_PKG_LICENSE_FILE="
\tDocumentation/licenses/COPYING.GPL-3.0-or-later
\tDocumentation/licenses/COPYING.GPL-2.0-or-later
\tDocumentation/licenses/COPYING.LGPL-2.1-or-later
\tDocumentation/licenses/COPYING.BSD-3-Clause
\tDocumentation/licenses/COPYING.BSD-4-Clause-UC
\tDocumentation/licenses/COPYING.ISC
"
TERMUX_PKG_MAINTAINER="@termux"
TERMUX_PKG_VERSION="2.42.4"
TERMUX_PKG_REVISION=1
TERMUX_PKG_SRCURL="https://www.kernel.org/pub/linux/utils/util-linux/v${TERMUX_PKG_VERSION:0:4}/util-linux-${TERMUX_PKG_VERSION}.tar.xz"
TERMUX_PKG_SHA256=fbd62a100ab7bb8746ba0661255c3c48185b1e9021507c624da01fbc696330ec
# <dependency>: <binaries linking to that dependency>
# libandroid-glob: lsclocks
# libandroid-posix-semaphore: lsipc, lsns and the lib{blkid,smartcols,uuid} subpackages
# libcap-ng: setpriv
# libmount: lsns
# libsmartcols: cal, column, fincore, irqtop, losetup, lsclocks, lscpu, lsfd, lsipc, lsirq, lsns, prlimit, wdctl, zramctl
# ncurses: cal, dmesg, hexdump, irqtop, setterm, ul
# zlib: fsck.cramfs
#
# libcrypt would be required for newgrp and sulogin, which we are not building
TERMUX_PKG_DEPENDS="libandroid-glob, libandroid-posix-semaphore, libcap-ng, libmount, libsmartcols, ncurses, zlib"
TERMUX_PKG_ESSENTIAL=true
TERMUX_PKG_BREAKS="util-linux-dev"
TERMUX_PKG_REPLACES="util-linux-dev"
TERMUX_PKG_EXTRA_CONFIGURE_ARGS="
ac_cv_func_setns=yes
ac_cv_func_statx=no
ac_cv_func_unshare=yes
ac_cv_func_uselocale=no
ac_cv_type_struct_statx=no
ac_cv_type_struct_fanotify_event_info_header=no
--enable-setpriv
--disable-agetty
--disable-chmem
--disable-copyfilerange
--disable-eject
--disable-fdformat
--disable-hwclock-cmos
--disable-ipcmk
--disable-ipcrm
--disable-ipcs
--disable-kill
--disable-last
--disable-liblastlog2
--disable-logger
--disable-lsmem
--disable-makeinstall-chown
--disable-mesg
--disable-mountpoint
--disable-nologin
--disable-pivot_root
--disable-poman
--disable-raw
--disable-rfkill
--disable-switch_root
--disable-wall
"

termux_step_pre_configure() {
\tcase "$TERMUX_ARCH_BITS" in
\t\t#prlimit() is only available in 64-bit bionic.
\t\t64) TERMUX_PKG_EXTRA_CONFIGURE_ARGS+=" ac_cv_func_prlimit=yes";;
\t\t32) TERMUX_PKG_EXTRA_CONFIGURE_ARGS+=" --disable-year2038";;
\tesac

\tLDFLAGS+=" -landroid-posix-semaphore"
\tautoreconf -fi
}
'''
ORIGINAL_SUBPACKAGE = b'''TERMUX_SUBPKG_DESCRIPTION="Library for handling universally unique identifiers"
TERMUX_SUBPKG_BREAKS="libuuid-dev"
TERMUX_SUBPKG_REPLACES="libuuid-dev"
TERMUX_SUBPKG_DEPENDS="libandroid-posix-semaphore"
TERMUX_SUBPKG_DEPEND_ON_PARENT=false
TERMUX_SUBPKG_INCLUDE="
lib/pkgconfig/uuid.pc
lib/libuuid.so
include/uuid/uuid.h
"
'''
EXPECTED_NAMES = {
    "blk-utils.subpackage.sh", "build.sh", "configure.ac.patch", "fdisk.subpackage.sh",
    "fix-cachestat.patch", "fix-paths.patch", "lib-ismounted.c.patch", "lib-shells.c.patch",
    "lib-sysfs.c.patch", "libblkid.subpackage.sh", "libfdisk.subpackage.sh",
    "libmount.subpackage.sh", "libsmartcols.subpackage.sh", "libuuid.subpackage.sh",
    "misc-utils-Makemodule.am.patch", "misc-utils-lsfd-sock-xinfo.c.patch",
    "misc-utuls-lsfd-file.c.patch", "more.alternatives", "mount-utils.subpackage.sh",
    "schedutils-sched_attr.h.patch", "sys-utils-ipcmk.c.patch", "sys-utils-ipcutils.c.patch",
    "sys-utils-ipcutils.h.patch", "sys-utils-irq-common.patch", "sys-utils-nsenter.c.patch",
    "uuid-utils.subpackage.sh", "versionsort.patch",
}
REAL_RECIPE_ROOT = Path(os.environ.get(
    "NEKOPORT_TERMUX_FIXTURE", "/root/workspace/NekoPort-validation/termux-apache-prepare"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture_files():
    # Unchanged files are synthetic on purpose; build and libuuid are actual
    # fully read recipe contexts and additionally checked against production SHA.
    files = {variant.RECIPE_PATH + n: ("# synthetic fixture: " + n + "\n").encode()
             for n in EXPECTED_NAMES}
    files[variant.BUILD_PATH] = ORIGINAL_BUILD
    files[variant.SUBPACKAGE_PATH] = ORIGINAL_SUBPACKAGE
    return files


def write_files(root, files):
    for relative, data in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def tree_bytes(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


def source_files():
    paths = set(variant.LICENSE_PATHS) | {"COPYING", "libuuid/COPYING"} | \
        set(variant.UUID_NOTICE_PATHS) | set(variant.COMMON_NOTICE_PATHS) | \
        {"include/fixture.h", "include/fixture.h.in"}
    result = {p: ("Copyright Fixture, complete source: " + p + "\n").encode() for p in paths}
    result["include/fixture.h"] += b"/* raw bytes preserved: \xff\x00 */\n"
    return result


class SyntheticRecipeTests(unittest.TestCase):
    def setUp(self):
        self.files = fixture_files()
        fixture_pins = {p[len(variant.RECIPE_PATH):]: sha(data)
                        for p, data in self.files.items()}
        self.pin_patch = patch.object(variant, "PINNED_SHA256", fixture_pins)
        self.tree_patch = patch.object(variant, "PINNED_TREE_SHA256", variant.recipe_digest(self.files))
        self.pin_patch.start()
        self.tree_patch.start()
        self.addCleanup(self.pin_patch.stop)
        self.addCleanup(self.tree_patch.stop)

    def test_exactly_two_license_only_changes_and_no_input_mutation(self):
        snapshot = dict(self.files)
        after = variant.transform(self.files)
        self.assertEqual(self.files, snapshot)
        self.assertEqual(set(after), set(snapshot))
        self.assertEqual([p for p in sorted(after) if after[p] != snapshot[p]],
                         [variant.BUILD_PATH, variant.SUBPACKAGE_PATH])
        expected_build = ORIGINAL_BUILD.replace(variant.ORIGINAL_LICENSE_ASSIGNMENT.encode(),
                                               variant.LICENSE_ASSIGNMENT.encode(), 1) + \
            variant.POST_MAKE_INSTALL.encode()
        self.assertEqual(after[variant.BUILD_PATH], expected_build)
        self.assertEqual(after[variant.SUBPACKAGE_PATH], ORIGINAL_SUBPACKAGE.replace(
            b'include/uuid/uuid.h\n"\n', b'include/uuid/uuid.h\nshare/doc/libuuid/\n"\n'))
        for name in EXPECTED_NAMES:
            if name not in {"build.sh", "libuuid.subpackage.sh"}:
                self.assertEqual(after[variant.RECIPE_PATH + name], snapshot[variant.RECIPE_PATH + name])
        line = variant.LICENSE_ASSIGNMENT.strip().split('="', 1)[1][:-1]
        self.assertEqual(line.split(","), list(variant.LICENSE_PATHS))
        self.assertNotIn("\n", line)

    def test_missing_extra_all_byte_drift_and_repeat_fail_closed(self):
        for path in self.files:
            missing = dict(self.files)
            del missing[path]
            with self.subTest(missing=path), self.assertRaisesRegex(ValueError, "manifest"):
                variant.transform(missing)
            for suffix in (b"\n", b"\xff", b"\x00"):
                changed = dict(self.files)
                changed[path] += suffix
                snapshot = dict(changed)
                with self.subTest(drift=path, suffix=suffix), self.assertRaisesRegex(ValueError, "pinned"):
                    variant.transform(changed)
                self.assertEqual(changed, snapshot)
        for path in (variant.RECIPE_PATH + "extra", "../build.sh", "packages/other/build.sh"):
            with self.subTest(extra=path), self.assertRaisesRegex(ValueError, "manifest"):
                variant.transform(dict(self.files, **{path: b"extra"}))
        with self.assertRaisesRegex(ValueError, "already applied"):
            variant.transform(variant.transform(self.files))
        with patch.object(variant, "PINNED_TREE_SHA256", "0" * 64):
            with self.assertRaisesRegex(ValueError, "tree digest"):
                variant.transform(self.files)

    def test_types_fail_closed(self):
        for value in (None, [], "", b""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                variant.transform(value)
        for value in (None, "text", 12, bytearray(b"text")):
            changed = dict(self.files)
            changed[variant.BUILD_PATH] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                variant.transform(changed)

    def test_apply_evidence_and_all_preflights_before_writes(self):
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            write_files(root, self.files)
            write_files(root, {"packages/unrelated/build.sh": b"not touched\n"})
            before = tree_bytes(root)
            evidence = variant.apply_variant(root)
            after = tree_bytes(root)
            self.assertEqual(set(before), set(after))
            self.assertEqual(evidence["changedFiles"], [variant.BUILD_PATH, variant.SUBPACKAGE_PATH])
            self.assertEqual(evidence["sourceRecipes"]["util-linux"]["beforeSha256"],
                             variant.recipe_digest(self.files))
            self.assertEqual(evidence["sourceRecipes"]["util-linux"]["afterSha256"],
                             variant.recipe_digest(variant.transform(self.files)))
            self.assertEqual(evidence["files"], {
                p: {"beforeSha256": sha(data), "afterSha256": sha(after[p])}
                for p, data in self.files.items()})
            self.assertFalse(evidence["deviceTested"])
            self.assertFalse(evidence["sourceDependencyAllowlistChanged"])
            self.assertFalse(evidence["targetRepositoryGuardChanged"])
            self.assertEqual(after["packages/unrelated/build.sh"], b"not touched\n")
            self.assertEqual(evidence["deletedSubpackages"], [])
            json.dumps(evidence)
            with self.assertRaisesRegex(ValueError, "already applied"):
                variant.apply_variant(root)
            self.assertEqual(tree_bytes(root), after)

    def test_apply_late_drift_and_any_invalid_entry_cannot_write_build(self):
        for bad in ("missing", "byte drift", "extra", "empty directory", "symlink", "dangling symlink"):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as location:
                root = Path(location)
                write_files(root, self.files)
                path = root / variant.RECIPE_PATH / "versionsort.patch"
                if bad == "missing":
                    path.unlink()
                elif bad == "byte drift":
                    path.write_bytes(path.read_bytes() + b"\n")
                elif bad == "extra":
                    path.with_name("new.patch").write_bytes(b"extra")
                elif bad == "empty directory":
                    path.with_name("empty").mkdir()
                else:
                    outside = root / "external"
                    if bad == "symlink":
                        outside.write_bytes(b"external")
                    path.unlink()
                    path.symlink_to(outside)
                before = tree_bytes(root)
                with self.assertRaises(ValueError):
                    variant.apply_variant(root)
                self.assertEqual(tree_bytes(root), before)
                self.assertEqual((root / variant.BUILD_PATH).read_bytes(), ORIGINAL_BUILD)
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            write_files(root, self.files)
            real_reader = variant._read_recipe
            calls = 0

            def changing_reader(directory):
                nonlocal calls
                calls += 1
                result = real_reader(directory)
                if calls == 2:
                    result[variant.SUBPACKAGE_PATH] += b"\n"
                return result

            with patch.object(variant, "_read_recipe", side_effect=changing_reader):
                with self.assertRaisesRegex(ValueError, "during variant preflight"):
                    variant.apply_variant(root)
            self.assertEqual(tree_bytes(root), self.files)

    def test_root_packages_recipe_and_extra_directory_symlinks_rejected(self):
        for relative in ("checkout", "checkout/packages", "checkout/packages/util-linux"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as location:
                base = Path(location)
                actual = base / "actual"
                actual.mkdir()
                target = base / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(actual, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, "symlink"):
                    variant.apply_variant(base / "checkout")
                self.assertEqual(list(actual.iterdir()), [])

    @unittest.skipUnless(shutil.which("bash"), "host Bash unavailable")
    def test_transformed_bash_syntax(self):
        after = variant.transform(self.files)
        for relative in (variant.BUILD_PATH, variant.SUBPACKAGE_PATH):
            result = subprocess.run(["bash", "-n"], input=after[relative], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())


class SourceLicenseFixtureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.prefix = self.root / "prefix"
        self.prefix.mkdir()
        self.inputs = source_files()
        write_files(self.source, self.inputs)
        write_files(self.prefix, {"share/doc/util-linux/parent-notice": b"keep parent bytes\n"})

    def invoke(self):
        with patch.object(sys, "argv", ["license-helper", str(self.source), str(self.prefix)]):
            exec(compile(variant.LICENSE_INSTALL_PYTHON, "util-linux-license-helper", "exec"), {})

    def test_source_bytes_paths_order_copyright_and_parent_retained(self):
        before = tree_bytes(self.source)
        self.invoke()
        doc = self.prefix / "share/doc/libuuid"
        self.assertEqual((doc / "COPYING").read_bytes(), self.inputs["libuuid/COPYING"])
        self.assertEqual((doc / "COPYING.util-linux").read_bytes(), self.inputs["COPYING"])
        for relative in variant.LICENSE_PATHS:
            self.assertEqual((doc / "licenses" / Path(relative).name).read_bytes(), self.inputs[relative])
        notices = (doc / "COPYING.source-notices").read_bytes()
        paths = sorted(set(variant.UUID_NOTICE_PATHS) | set(variant.COMMON_NOTICE_PATHS) |
                       {"include/fixture.h", "include/fixture.h.in"})
        positions = []
        for relative in paths:
            start = b"\n===== BEGIN SOURCE " + relative.encode() + b" =====\n"
            end = b"\n===== END SOURCE " + relative.encode() + b" =====\n"
            self.assertIn(start + self.inputs[relative] + end, notices)
            positions.append(notices.index(start))
        self.assertEqual(positions, sorted(positions))
        self.assertIn(b"not a claim libuuid is GPL", notices)
        evidence = json.loads((doc / "COPYING.source-manifest.json").read_bytes())
        self.assertEqual(evidence["upstreamArchiveSha256Required"], variant.SOURCE_SHA256)
        self.assertEqual(evidence["files"], {
            p: {"sha256": sha(data), "bytes": len(data)} for p, data in self.inputs.items()})
        self.assertEqual(tree_bytes(self.source), before)
        self.assertEqual((self.prefix / "share/doc/util-linux/parent-notice").read_bytes(),
                         b"keep parent bytes\n")
        for path in doc.rglob("*"):
            if path.is_file():
                self.assertEqual(path.stat().st_mode & 0o777, 0o644)

    def test_every_missing_required_license_or_notice_and_empty_input_fails(self):
        for relative, data in self.inputs.items():
            path = self.source / relative
            before = tree_bytes(self.prefix)
            # Header filenames are deliberately selected by glob from the
            # archive, not individually pinned; all explicit paths are required.
            if not relative.startswith("include/"):
                path.unlink()
                with self.subTest(missing=relative), self.assertRaises(SystemExit):
                    self.invoke()
                self.assertEqual(tree_bytes(self.prefix), before)
                path.write_bytes(data)
            path.write_bytes(b" \t\n")
            with self.subTest(empty=relative), self.assertRaises(SystemExit):
                self.invoke()
            self.assertEqual(tree_bytes(self.prefix), before)
            path.write_bytes(data)
        for relative in ("include/fixture.h", "include/fixture.h.in"):
            (self.source / relative).unlink()
        before = tree_bytes(self.prefix)
        with self.assertRaisesRegex(SystemExit, "missing upstream include"):
            self.invoke()
        self.assertEqual(tree_bytes(self.prefix), before)

    def test_extra_uuid_source_and_missing_copyright_rejected(self):
        extra = self.source / "libuuid/src/unreviewed.c"
        extra.write_bytes(b"Copyright new file\n")
        before = tree_bytes(self.prefix)
        with self.assertRaisesRegex(SystemExit, "filename set"):
            self.invoke()
        self.assertEqual(tree_bytes(self.prefix), before)
        extra.unlink()
        for relative in variant.UUID_NOTICE_PATHS:
            (self.source / relative).write_bytes(b"no attribution\n")
        with self.assertRaisesRegex(SystemExit, "copyright"):
            self.invoke()
        self.assertEqual(tree_bytes(self.prefix), before)

    def test_source_license_and_destination_symlinks_fail_without_writes(self):
        for relative in ("libuuid/COPYING", "include/fixture.h", "lib/randutils.c"):
            path = self.source / relative
            original = path.read_bytes()
            outside = self.root / "outside"
            outside.write_bytes(original)
            path.unlink()
            path.symlink_to(outside)
            before = tree_bytes(self.prefix)
            with self.subTest(source=relative), self.assertRaisesRegex(SystemExit, "symlink"):
                self.invoke()
            self.assertEqual(tree_bytes(self.prefix), before)
            self.assertEqual(outside.read_bytes(), original)
            path.unlink()
            path.write_bytes(original)
        outside = self.root / "outside-doc"
        outside.mkdir()
        (self.prefix / "share/doc/libuuid").symlink_to(outside, target_is_directory=True)
        before = tree_bytes(self.prefix)
        with self.assertRaisesRegex(SystemExit, "symlink"):
            self.invoke()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(tree_bytes(self.prefix), before)


class ProductionPinTests(unittest.TestCase):
    def test_real_full_context_bytes_and_filename_manifest_pins(self):
        self.assertEqual(set(variant.PINNED_SHA256), EXPECTED_NAMES)
        self.assertEqual(len(variant.PINNED_SHA256), 27)
        self.assertEqual(sha(ORIGINAL_BUILD), variant.PINNED_SHA256["build.sh"])
        self.assertEqual(sha(ORIGINAL_SUBPACKAGE), variant.PINNED_SHA256["libuuid.subpackage.sh"])
        self.assertEqual(variant.PINNED_TREE_SHA256,
                         "b6ba0b1bef0204707f3b46d765dbc087f1c973f586052b3ce6328507154c633a")

    def test_optional_real_complete_recipe_and_independent_prepare_digest(self):
        if not (REAL_RECIPE_ROOT / variant.RECIPE_PATH).is_dir():
            self.skipTest("optional pinned Termux recipe checkout not available")
        import prepare
        files = variant._read_recipe(REAL_RECIPE_ROOT)
        after = variant.transform(files)
        self.assertEqual(variant.recipe_digest(files), prepare.digest_tree(
            REAL_RECIPE_ROOT / variant.RECIPE_PATH))
        for path in files:
            if path not in (variant.BUILD_PATH, variant.SUBPACKAGE_PATH):
                self.assertEqual(after[path], files[path])
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            write_files(root, files)
            evidence = variant.apply_variant(root)
            self.assertEqual(evidence["sourceRecipes"]["util-linux"]["afterSha256"],
                             prepare.digest_tree(root / variant.RECIPE_PATH))

    def test_optional_real_upstream_source_notice_bytes(self):
        location = os.environ.get("NEKOPORT_UTIL_LINUX_SOURCE_FIXTURE")
        if not location:
            self.skipTest("set NEKOPORT_UTIL_LINUX_SOURCE_FIXTURE to the verified extracted source")
        source = Path(location)
        with tempfile.TemporaryDirectory() as temporary:
            prefix = Path(temporary)
            with patch.object(sys, "argv", ["license-helper", str(source), str(prefix)]):
                exec(compile(variant.LICENSE_INSTALL_PYTHON, "license-helper", "exec"), {})
            doc = prefix / "share/doc/libuuid"
            self.assertEqual((doc / "COPYING").read_bytes(), (source / "libuuid/COPYING").read_bytes())
            self.assertEqual(sha((doc / "COPYING").read_bytes()),
                             "5068749ee9c2f2c545af4a4de9fde3c39dc8d90af47cc0b3a42700116f9b7e71")
            notices = (doc / "COPYING.source-notices").read_bytes()
            for path in (*variant.UUID_NOTICE_PATHS, *variant.COMMON_NOTICE_PATHS):
                self.assertIn((source / path).read_bytes(), notices)
            self.assertIn(b"Copyright", notices)

    def test_real_framework_license_install_and_subpackage_file_ownership(self):
        scripts = REAL_RECIPE_ROOT / "scripts/build"
        if not (scripts / "termux_create_debian_subpackages.sh").is_file():
            self.skipTest("optional real Termux framework fixture unavailable")
        if not all(shutil.which(command) for command in ("bash", "ar", "tar", "xz", "awk", "find")):
            self.skipTest("host Debian archive tools unavailable")
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            source = root / "source"
            write_files(source, source_files())
            builder = root / "builder"
            write_files(builder, {"build.sh": ORIGINAL_BUILD.replace(
                variant.ORIGINAL_LICENSE_ASSIGNMENT.encode(), variant.LICENSE_ASSIGNMENT.encode(), 1) +
                variant.POST_MAKE_INSTALL.encode(),
                "libuuid.subpackage.sh": ORIGINAL_SUBPACKAGE.replace(
                    b'include/uuid/uuid.h\n"\n', b'include/uuid/uuid.h\nshare/doc/libuuid/\n"\n')})
            prefix = root / "massage/prefix"
            write_files(prefix, {"lib/libuuid.so": b"synthetic, not ELF\n",
                                 "lib/pkgconfig/uuid.pc": b"fixture uuid pc\n",
                                 "include/uuid/uuid.h": b"fixture installed header\n"})
            script = r'''set -e
work="$1"
framework="$2"
export TERMUX_PKG_SRCDIR="$work/source"
export TERMUX_PREFIX="$work/massage/prefix"
export TERMUX_PKG_NAME=util-linux
export TERMUX_PKG_METAPACKAGE=false
export TERMUX_PKG_BUILDER_DIR="$work/builder"
export TERMUX_PKG_TMPDIR="$work/tmp"
export TERMUX_TOPDIR="$work/top"
export TERMUX_PKG_MASSAGEDIR="$work/massage"
export TERMUX_PREFIX_CLASSICAL=prefix
export TERMUX_SCRIPTDIR="$framework"
export TERMUX_PACKAGE_LIBRARY=bionic
export TERMUX_PKG_NO_STATICSPLIT=true
export TERMUX_PKG_PLATFORM_INDEPENDENT=false
export TERMUX_ARCH=aarch64
export TERMUX_PKG_FULLVERSION=2.42.4-1
export TERMUX_PKG_MAKE_PROCESSES=1
export TERMUX_COMMON_CACHEDIR="$work/cache"
export TERMUX_OUTPUT_DIR="$work/output"
export SOURCE_DATE_EPOCH=0
mkdir -p "$TERMUX_PKG_TMPDIR" "$TERMUX_COMMON_CACHEDIR" "$TERMUX_OUTPUT_DIR"
termux_error_exit() { echo "$*" >&2; exit 80; }
termux_step_create_python_debscripts() { :; }
source "$TERMUX_PKG_BUILDER_DIR/build.sh"
source "$framework/scripts/build/termux_step_install_license.sh"
source "$framework/scripts/build/termux_create_debian_subpackages.sh"
termux_step_post_make_install
termux_step_install_license
cd "$TERMUX_PREFIX"
termux_create_debian_subpackages
'''
            result = subprocess.run(["bash", "-c", script, "--", str(root), str(REAL_RECIPE_ROOT)],
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for path in variant.LICENSE_PATHS:
                self.assertEqual((prefix / "share/doc/util-linux" / Path(path).name).read_bytes(),
                                 (source / path).read_bytes())
            self.assertFalse((prefix / "share/doc/libuuid").exists())
            split = root / "top/util-linux/subpackages/libuuid"
            split_doc = split / "massage/prefix/share/doc/libuuid"
            self.assertEqual((split_doc / "COPYING").read_bytes(),
                             (source / "libuuid/COPYING").read_bytes())
            self.assertTrue((root / "output/libuuid_2.42.4-1_aarch64.deb").is_file())
            with tarfile.open(split / "package/data.tar.xz") as archive:
                names = set(archive.getnames())
                self.assertIn("./prefix/share/doc/libuuid/COPYING", names)
                self.assertIn("./prefix/share/doc/libuuid/COPYING.source-notices", names)
                self.assertIn("./prefix/lib/libuuid.so", names)
                self.assertFalse(any("share/doc/util-linux" in name for name in names))
                self.assertEqual(archive.extractfile("./prefix/share/doc/libuuid/COPYING").read(),
                                 (source / "libuuid/COPYING").read_bytes())


if __name__ == "__main__":
    unittest.main()
