#!/usr/bin/env python3
"""Opt-in, offline support-source recipe transforms for Termux c4325fc.

``transform(files, names=...)`` accepts the COMPLETE original recipe file maps
for exactly the selected names, using checkout-relative POSIX keys and UTF-8
text values. It returns a new map, changing only the selected build.sh files.
``apply_variant(checkout, names=...)`` reads/rechecks the complete real recipe
trees before writing those build.sh files. No prepare/allowlist integration,
downloads, shell execution or builds occur in this module.

This is a candidate build-input guard, NOT a completed source offer, legal
approval, native-build verification or claim of all-source host toolchains.
"""

from collections.abc import Mapping
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat


TERMUX_COMMIT = "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645"
VARIANT_ID = "nekoport-support-source-pins-offline-lock-v1"
NAMES = ("libandroid-selinux", "librav1e")
UPSTREAM_TREE_SHA256 = {
    "libandroid-selinux": "0fa985fc90870dffe688743678ec2df5da25789053663ec261fa52c065e96a7f",
    "librav1e": "b23e0983ed371578623120fe3fad32b7e75394c3f420a66ce157f731d8f46735",
}
SELINUX_COMMIT = "1cbcdf624c248c66cd6153311d3e681ba1f9ff2a"
SELINUX_TREE = "b900913a09b6c9832c62daf414b87b747e06620d"
SELINUX_SOURCE_SHA256 = "92160197f10825c045d6e78d1832486ff1c16f9991cad76770ed29c7478d6553"
RAV1E_SOURCE_SHA256 = "06d1523955fb6ed9cf9992eace772121067cca7e8926988a1ee16492febbe01e"
RAV1E_LOCK_SHA256 = "861482385bdef579e207bb371937dd49cb9ff47d9406c40660b760fa672d0589"
RAV1E_LICENSE_SHA256 = "2dd0a109751e939dec3f80ddcfbc1ba91553f18c574399e85c159632182a2c0a"
RAV1E_PATENTS_SHA256 = "7b14a70c194b19dbd0625e7eac839a63200f67484521ce5e8d8244b127e8907a"

REVIEW_NOTES = (
    "Candidate only: no native build, ELF/device verification or legal approval. "
    "This module is not automatically integrated into prepare or any allowlist.",
    "SELinux is pinned to the complete Android external/selinux repository at "
    "1cbcdf624c248c66cd6153311d3e681ba1f9ff2a (2023.05.13). Every post_get_source, "
    "including a helper cache hit, checks HEAD, HEAD tree and all non-.git regular "
    "file bytes using the upstream helper's sha256sum-line/sort/SHA256 algorithm "
    "before the original workaround copies. No cache marker is trusted.",
    "SELinux evidence contains 1906 ordinary files plus the symlink "
    "python/audit2allow/audit2why -> audit2allow. The upstream-compatible source "
    "digest deliberately excludes symlinks, so every source guard separately "
    "walks all non-.git source entries without following links and requires "
    "the exact known symlink path/target set. Extra, missing, retargeted and "
    "directory symlinks fail; matching HEAD/tree alone is not trusted for this.",
    "SELinux license metadata includes Public Domain and LGPL-2.1, with comma-"
    "separated libselinux/LICENSE and libsepol/LICENSE. The original Makefile "
    "still links static libsepol into libandroid-selinux.so. Main integration "
    "MUST arrange the complete fixed repository, actual notices/copyright, all "
    "recipe/build/patch scripts and the object/relinking materials necessary "
    "to relink against modified libsepol; that source offer is NOT completed here.",
    "rav1e v0.8.1 archive was actually downloaded (3040879 bytes) and matched "
    "the pinned SHA256; Cargo.lock, LICENSE and PATENTS digests were read from "
    "the extracted archive evidence, not guessed from the recipe.",
    "rav1e snapshots the verified original Cargo.lock bytes in its package cache "
    "without replacing an existing snapshot. Every target cargo invocation "
    "checks before and after, including command failure, and restores a changed "
    "regular lock from the original snapshot before failing. fetch uses --locked; "
    "install and cbuild use --locked --offline. No cargo config is created or "
    "overwritten and no vendor command is added.",
    "rav1e source-offer integration MUST retain the complete pinned source archive "
    "and all fetched dependency sources/licenses and build recipes. A complete "
    "vendored/offered dependency source archive has NOT been arranged here; "
    "a warm cargo cache alone is not a complete distributable source offer.",
    "The existing generic host rust/cargo-c setup and its host-tool exceptions "
    "are unchanged. This does NOT claim an all-source host toolchain. Source "
    "dependency allowlists and repository/download guards remain unchanged.",
)

# Fully read originals, including every non-build recipe file. Full-tree digest
# pins below are independent of these embedded fixtures and protect all bytes.
PINNED_FILES = {
    "packages/libandroid-selinux/build.sh": '''TERMUX_PKG_HOMEPAGE=https://selinuxproject.org
TERMUX_PKG_DESCRIPTION="Android fork of libselinux, an SELinux userland library"
TERMUX_PKG_LICENSE="Public Domain"
TERMUX_PKG_MAINTAINER="@termux"
TERMUX_PKG_VERSION=14.0.0.11
TERMUX_PKG_REVISION=2
TERMUX_PKG_SRCURL="git+https://android.googlesource.com/platform/external/selinux"
TERMUX_PKG_GIT_BRANCH="android-${TERMUX_PKG_VERSION%.*}_r${TERMUX_PKG_VERSION##*.}"
TERMUX_PKG_SHA256=SKIP_CHECKSUM
TERMUX_PKG_DEPENDS="pcre2"
TERMUX_PKG_SKIP_SRC_EXTRACT=true
TERMUX_PKG_GENERATE_REPOLOGY_METADATA=false
TERMUX_PKG_BUILD_IN_SRC=true

termux_step_post_get_source() {
	# FIXME: We would like to enable checksums when downloading
	# tar files, but they change each time as the tar metadata
	# differs: https://github.com/google/gitiles/issues/84
	cp -f "$TERMUX_PKG_BUILDER_DIR/Makefile-android" "$TERMUX_PKG_SRCDIR/libselinux"
	cp -f "$TERMUX_PKG_BUILDER_DIR/termux_build.h" "$TERMUX_PKG_SRCDIR/libselinux/include"
}

termux_step_make() {
	make -C libselinux -f Makefile-android
}

termux_step_make_install() {
	make -C libselinux -f Makefile-android install
}
''',
    "packages/libandroid-selinux/Makefile-android": '''PREFIX ?= /usr
LIBDIR ?= $(PREFIX)/lib
INCLUDEDIR ?= $(PREFIX)/include

LIBSEPOL_BASE := ../libsepol

OBJS := src/android/android.o \\
        src/android/android_seapp.o \\
        src/avc.o \\
        src/avc_internal.o \\
        src/avc_sidtab.o \\
        src/booleans.o \\
        src/callbacks.o \\
        src/canonicalize_context.o \\
        src/checkAccess.o \\
        src/check_context.o \\
        src/compute_av.o \\
        src/compute_create.o \\
        src/compute_member.o \\
        src/context.o \\
        src/deny_unknown.o \\
        src/disable.o \\
        src/enabled.o \\
        src/fgetfilecon.o \\
        src/freecon.o \\
        src/fsetfilecon.o \\
        src/get_initial_context.o \\
        src/getenforce.o \\
        src/getfilecon.o \\
        src/getpeercon.o \\
        src/init.o \\
        src/label.o \\
        src/label_backends_android.o \\
        src/label_file.o \\
        src/label_support.o \\
        src/lgetfilecon.o \\
        src/load_policy.o \\
        src/lsetfilecon.o \\
        src/mapping.o \\
        src/matchpathcon.o \\
        src/policyvers.o \\
        src/procattr.o \\
        src/regex.o \\
        src/reject_unknown.o \\
        src/selinux_internal.o \\
        src/sestatus.o \\
        src/setenforce.o \\
        src/setfilecon.o \\
        src/setrans_client.o \\
        src/sha1.o \\
        src/stringrep.o

CFLAGS := -DNO_PERSISTENTLY_STORED_PATTERNS \\
          -DDISABLE_SETRANS \\
          -DDISABLE_BOOL \\
          -D_GNU_SOURCE \\
          -DNO_MEDIA_BACKEND \\
          -DNO_X_BACKEND \\
          -DNO_DB_BACKEND \\
          -DANDROID \\
          -Wall \\
          -Werror \\
          -Wno-error=missing-noreturn \\
          -Wno-error=unused-function \\
          -Wno-error=unused-variable \\
          -DUSE_PCRE2 \\
          '-DAUDITD_LOG_TAG="auditd"' \\
          -DPCRE2_CODE_UNIT_WIDTH=8 \\
          -fPIC \\
          -I include \\
          -I src \\
          -I $(LIBSEPOL_BASE)/include

LIBSELINUX := src/libandroid-selinux.so
LIBSEPOL := $(LIBSEPOL_BASE)/src/libsepol.a

$(LIBSELINUX): $(OBJS) $(LIBSEPOL)
	$(CC) -o $@ $^ -shared -lpcre2-8 -llog $(LDFLAGS)

$(LIBSEPOL):
	$(MAKE) -C $(LIBSEPOL_BASE)/src libsepol.a

install: $(LIBSELINUX)
	test -d $(PREFIX) || install -d -m 755 $(PREFIX)
	test -d $(LIBDIR) || install -d -m 755 $(LIBDIR)
	install -m 755 $(LIBSELINUX) $(LIBDIR)
	test -d $(INCLUDEDIR) || install -d -m 755 $(INCLUDEDIR)
	test -d $(INCLUDEDIR)/selinux || install -d -m 755 $(INCLUDEDIR)/selinux
	install -m 644 $(wildcard include/selinux/*.h) $(INCLUDEDIR)/selinux
''',
    "packages/libandroid-selinux/termux-build.patch": ('''--- a/libselinux/src/android/android.c
+++ b/libselinux/src/android/android.c
@@ -1,9 +1,10 @@
+#include <termux_build.h>
 #include <errno.h>
 #include <stdio.h>
 #include <stdlib.h>
 #include <unistd.h>
''' " \n" '''-#include <log/log.h>
+#include <android/log.h>
 #include <selinux/android.h>
 #include <selinux/label.h>
''' " \n" '''--- a/libselinux/src/android/android_seapp.c
+++ b/libselinux/src/android/android_seapp.c
@@ -1,3 +1,5 @@
+#include <termux_build.h>
+
 #include <ctype.h>
 #include <limits.h>
 #include <linux/magic.h>
@@ -8,7 +10,6 @@
 #include <string.h>
 #include <unistd.h>
''' " \n" '''-#include <private/android_filesystem_config.h>
 #include <selinux/android.h>
 #include <selinux/context.h>
 #include <selinux/selinux.h>
--- a/libselinux/src/label_file.c
+++ b/libselinux/src/label_file.c
@@ -1,3 +1,5 @@
+#include <termux_build.h>
+
 /*
  * File contexts backend for labeling system
  *
--- a/libselinux/src/regex.h
+++ b/libselinux/src/regex.h
@@ -1,6 +1,8 @@
 #ifndef SRC_REGEX_H_
 #define SRC_REGEX_H_
''' " \n" '''+#include <termux_build.h>
+
 #include <stdbool.h>
 #include <stdio.h>
''' " \n"),
    "packages/libandroid-selinux/termux_build.h": r'''#include <stdint.h>

#ifndef LOG_PRI
#define LOG_PRI(priority, tag, ...) \
  __android_log_print(priority, tag, __VA_ARGS__)
#endif

#ifndef LOG_EVENT_STRING
#define LOG_EVENT_STRING(_tag, _value) \
  (void)__android_log_buf_write(LOG_ID_EVENTS, ANDROID_LOG_DEFAULT, _tag, _value);
#endif

#define fgets_unlocked(buf, size, fp) fgets(buf, size, fp)

#define AID_USER_OFFSET 100000 /* offset for uid ranges for each user */
#define AID_APP_START 10000 /* first app user */
#define AID_SDK_SANDBOX_PROCESS_START 20000 /* start of uids allocated to sdk sandbox processes */
#define AID_ISOLATED_START 90000 /* start of uids for fully isolated sandboxed processes */
''',
    "packages/librav1e/build.sh": r'''TERMUX_PKG_HOMEPAGE=https://github.com/xiph/rav1e/
TERMUX_PKG_DESCRIPTION="An AV1 encoder library focused on speed and safety"
TERMUX_PKG_LICENSE="BSD 2-Clause"
TERMUX_PKG_MAINTAINER="@termux"
TERMUX_PKG_VERSION="0.8.1"
TERMUX_PKG_SRCURL="https://github.com/xiph/rav1e/archive/refs/tags/v${TERMUX_PKG_VERSION}.tar.gz"
TERMUX_PKG_SHA256=06d1523955fb6ed9cf9992eace772121067cca7e8926988a1ee16492febbe01e
TERMUX_PKG_AUTO_UPDATE=true
TERMUX_PKG_BUILD_IN_SRC=true

termux_step_post_get_source() {
	# Do not forget to bump revision of reverse dependencies and rebuild them
	# after SOVERSION is changed.
	local _SOVERSION=0

	local v=$(echo ${TERMUX_PKG_VERSION#*:} | cut -d . -f 1)
	if [ "${v}" != "${_SOVERSION}" ]; then
		termux_error_exit "SOVERSION guard check failed."
	fi
}

termux_step_pre_configure() {
	termux_setup_rust
	termux_setup_cargo_c

	export CARGO_BUILD_TARGET=$CARGO_TARGET_NAME

	# clash with rust host build
	unset CFLAGS

	cargo fetch \
		--target $CARGO_TARGET_NAME
}

termux_step_make_install() {
	cargo install \
		--jobs $TERMUX_PKG_MAKE_PROCESSES \
		--path . \
		--force \
		--locked \
		--no-track \
		--target $CARGO_TARGET_NAME \
		--root $TERMUX_PREFIX

	# `cargo cinstall` refuses to work with Android
	cargo cbuild \
		--release \
		--prefix $TERMUX_PREFIX \
		--jobs $TERMUX_PKG_MAKE_PROCESSES \
		--target $CARGO_TARGET_NAME

	cd target/$CARGO_TARGET_NAME/release/
	install -Dm644 -t $TERMUX_PREFIX/include/rav1e/ rav1e.h
	install -Dm644 -t $TERMUX_PREFIX/lib/pkgconfig/ rav1e.pc
	install -Dm644 -t $TERMUX_PREFIX/lib/ librav1e.a
	install -Dm644 librav1e.so $TERMUX_PREFIX/lib/librav1e.so.$TERMUX_PKG_VERSION
	ln -fs librav1e.so.$TERMUX_PKG_VERSION \
		$TERMUX_PREFIX/lib/librav1e.so.${TERMUX_PKG_VERSION%%.*}
	ln -fs librav1e.so.$TERMUX_PKG_VERSION $TERMUX_PREFIX/lib/librav1e.so
}
''',
    "packages/librav1e/rav1e.subpackage.sh": '''TERMUX_SUBPKG_DESCRIPTION="An AV1 encoder program focused on speed and safety"
TERMUX_SUBPKG_INCLUDE="bin/"
TERMUX_SUBPKG_DEPEND_ON_PARENT=false
''',
}

# The Python equivalent of:
# find . -type f ! -path '*/.git/*' -print0 | xargs -0 sha256sum |
# LC_ALL=C sort | sha256sum
# GNU sha256sum escapes backslashes/newlines and prefixes escaped lines with '\'.
# Sorting is by the ENTIRE emitted byte line, not by pathname or manifest order.
SELINUX_GUARD_PYTHON = r'''import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys

EXPECTED_COMMIT = "1cbcdf624c248c66cd6153311d3e681ba1f9ff2a"
EXPECTED_TREE = "b900913a09b6c9832c62daf414b87b747e06620d"
EXPECTED_SHA256 = "92160197f10825c045d6e78d1832486ff1c16f9991cad76770ed29c7478d6553"
EXPECTED_SYMLINKS = {"python/audit2allow/audit2why": "audit2allow"}


def source_digest(root):
    lines = []
    def walk_error(error):
        raise error
    for directory, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        dirs[:] = [name for name in dirs if name != ".git"]
        for name in files:
            path = Path(directory) / name
            relative = path.relative_to(root)
            if ".git" in relative.parts[:-1] or not stat.S_ISREG(path.lstat().st_mode):
                continue
            raw = b"./" + os.fsencode(relative.as_posix())
            escaped = raw.replace(b"\\", b"\\\\").replace(b"\n", b"\\n")
            prefix = b"\\" if escaped != raw else b""
            lines.append(prefix + hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii")
                         + b"  " + escaped + b"\n")
    return hashlib.sha256(b"".join(sorted(lines))).hexdigest()


def source_symlinks(root):
    root = Path(root)
    links = {}
    def walk_error(error):
        raise error
    for directory, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        # os.walk lists links to directories in dirs, including broken or
        # redirected directory links in files on some platforms. Check both.
        # A .git link itself is not a real metadata directory to exempt.
        for name in dirs + files:
            path = Path(directory) / name
            if path.is_symlink():
                links[path.relative_to(root).as_posix()] = os.readlink(path)
        dirs[:] = [name for name in dirs if name != ".git"
                   and not (Path(directory) / name).is_symlink()]
    return links


def validate_selinux(root):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise SystemExit("NekoPort: SELinux source must be a real directory")
    gitdir = root / ".git"
    if gitdir.is_symlink() or not gitdir.is_dir():
        raise SystemExit("NekoPort: SELinux .git must be a real directory")
    def git_revision(revision):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(root), "rev-parse", "--verify", revision],
            stderr=subprocess.STDOUT).decode("ascii").strip()
    if git_revision("HEAD") != EXPECTED_COMMIT:
        raise SystemExit("NekoPort: SELinux HEAD changed")
    if git_revision("HEAD^{tree}") != EXPECTED_TREE:
        raise SystemExit("NekoPort: SELinux tree changed")
    if source_symlinks(root) != EXPECTED_SYMLINKS:
        raise SystemExit("NekoPort: SELinux working-tree symlink paths/targets changed")
    if source_digest(root) != EXPECTED_SHA256:
        raise SystemExit("NekoPort: SELinux non-.git source checksum changed")


if __name__ == "__main__":
    validate_selinux(sys.argv[1])
'''

# Snapshot mode is used only before the first cargo call. check mode never
# refreshes a snapshot: a changed snapshot is a hard error. A cargo error is
# captured by the shell wrapper so its post-check still runs under set -e.
RAV1E_GUARD_PYTHON = r'''import hashlib
from pathlib import Path
import stat
import sys

EXPECTED = {
    "Cargo.lock": "861482385bdef579e207bb371937dd49cb9ff47d9406c40660b760fa672d0589",
    "LICENSE": "2dd0a109751e939dec3f80ddcfbc1ba91553f18c574399e85c159632182a2c0a",
    "PATENTS": "7b14a70c194b19dbd0625e7eac839a63200f67484521ce5e8d8244b127e8907a",
}
SNAPSHOT_NAME = "nekoport-rav1e-0.8.1-Cargo.lock.original"


def regular_bytes(path):
    if path.is_symlink() or not path.is_file() or not stat.S_ISREG(path.lstat().st_mode):
        raise SystemExit("NekoPort: expected regular non-symlink file: " + str(path))
    return path.read_bytes()


def checked(path, expected):
    data = regular_bytes(path)
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit("NekoPort: rav1e pinned checksum changed: " + str(path))
    return data


def guard_rav1e(mode, source, cachedir):
    if mode not in ("snapshot", "check"):
        raise SystemExit("NekoPort: unknown rav1e lock guard mode")
    source, cachedir = Path(source), Path(cachedir)
    for directory in (source, cachedir):
        if directory.is_symlink() or not directory.is_dir():
            raise SystemExit("NekoPort: rav1e needs real source/cache directories")
    lock = source / "Cargo.lock"
    snapshot = cachedir / SNAPSHOT_NAME
    if mode == "snapshot":
        original = checked(lock, EXPECTED["Cargo.lock"])
        for name in ("LICENSE", "PATENTS"):
            checked(source / name, EXPECTED[name])
        if snapshot.exists() or snapshot.is_symlink():
            if checked(snapshot, EXPECTED["Cargo.lock"]) != original:
                raise SystemExit("NekoPort: rav1e original lock snapshot changed")
        else:
            # Exclusive creation: never overwrite an existing original snapshot.
            with snapshot.open("xb") as stream:
                stream.write(original)
    else:
        original = checked(snapshot, EXPECTED["Cargo.lock"])
        if lock.is_symlink() or (lock.exists() and not lock.is_file()):
            raise SystemExit("NekoPort: refusing non-regular rav1e lock; snapshot retained")
        if not lock.exists() or regular_bytes(lock) != original:
            lock.write_bytes(original)
            raise SystemExit("NekoPort: rav1e Cargo.lock changed; restored original bytes")
        for name in ("LICENSE", "PATENTS"):
            checked(source / name, EXPECTED[name])


if __name__ == "__main__":
    guard_rav1e(*sys.argv[1:])
'''

RAV1E_HELPERS = (
    'nekoport_rav1e_source_guard() {\n'
    '\tpython3 - "$1" "$TERMUX_PKG_SRCDIR" "$TERMUX_PKG_CACHEDIR" '
    "<<'NEKOPORT_RAV1E_GUARD_PY' || termux_error_exit \"NekoPort: rav1e source/lock guard failed\"\n"
    + RAV1E_GUARD_PYTHON + 'NEKOPORT_RAV1E_GUARD_PY\n}\n\n'
    'nekoport_rav1e_cargo() {\n'
    '\tnekoport_rav1e_source_guard check\n'
    '\tlocal _nekoport_cargo_status=0\n'
    '\t# Capture failure so set -e cannot skip the lock post-check.\n'
    '\tcargo "$@" || _nekoport_cargo_status=$?\n'
    '\tnekoport_rav1e_source_guard check\n'
    '\t[ "$_nekoport_cargo_status" -eq 0 ] || termux_error_exit '
    '"NekoPort: cargo failed ($_nekoport_cargo_status); original lock retained"\n'
    '}\n\n'
)

SOURCE_EVIDENCE = {
    "libandroid-selinux": {
        "url": "https://android.googlesource.com/platform/external/selinux",
        "commit": SELINUX_COMMIT,
        "commitDate": "2023.05.13",
        "gitTree": SELINUX_TREE,
        "termuxGitSourceSha256": SELINUX_SOURCE_SHA256,
        "regularFileCount": 1906,
        "manifestEntryCount": 1907,
        "knownSymlinks": {"python/audit2allow/audit2why": "audit2allow"},
        "workingTreeSymlinkTargetsValidatedByBuildGuard": True,
        "licenseFiles": ["libselinux/LICENSE", "libsepol/LICENSE"],
        "sourceOfferComplete": False,
        "staticLibsepolRelinkingMaterialsArranged": False,
    },
    "librav1e": {
        "url": "https://github.com/xiph/rav1e/archive/refs/tags/v0.8.1.tar.gz",
        "sha256": RAV1E_SOURCE_SHA256,
        "archiveBytes": 3040879,
        "archiveDownloadedAndHashVerified": True,
        "files": {"Cargo.lock": RAV1E_LOCK_SHA256,
                  "LICENSE": RAV1E_LICENSE_SHA256, "PATENTS": RAV1E_PATENTS_SHA256},
        "licenseFiles": ["LICENSE", "PATENTS"],
        "cargoCommands": {"fetch": ["--locked"],
                          "install": ["--locked", "--offline"],
                          "cbuild": ["--locked", "--offline"]},
        "sourceOfferComplete": False,
        "dependencySourceArchiveArranged": False,
    },
}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _names(names):
    if isinstance(names, (str, bytes)):
        raise ValueError("names must be a nonempty sequence of supported recipe names")
    try:
        selected = tuple(names)
    except TypeError as exc:
        raise ValueError("names must be a nonempty sequence") from exc
    if not selected or any(not isinstance(name, str) or name not in NAMES for name in selected):
        raise ValueError("unknown or empty support recipe names")
    if len(set(selected)) != len(selected):
        raise ValueError("duplicate support recipe names")
    return tuple(name for name in NAMES if name in selected)


def recipe_digest(files, name):
    """prepare.digest_tree encoding: recipe-relative path NUL len NUL bytes."""
    prefix = "packages/" + name + "/"
    digest = hashlib.sha256()
    for path in sorted(files):
        if path.startswith(prefix):
            data = files[path].encode("utf-8")
            digest.update(path[len(prefix):].encode("utf-8") + b"\0")
            digest.update(str(len(data)).encode("ascii") + b"\0" + data)
    return digest.hexdigest()


def _replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("pinned support recipe context changed: " + old)
    return text.replace(old, new, 1)


def _selinux(text):
    text = _replace_once(text, 'TERMUX_PKG_LICENSE="Public Domain"\n',
                         'TERMUX_PKG_LICENSE="Public Domain, LGPL-2.1"\n'
                         'TERMUX_PKG_LICENSE_FILE="libselinux/LICENSE, libsepol/LICENSE"\n')
    text = _replace_once(text, 'TERMUX_PKG_SHA256=SKIP_CHECKSUM\n',
                         'TERMUX_PKG_GIT_COMMIT=' + SELINUX_COMMIT + '\n'
                         'TERMUX_PKG_GIT_COMMIT_DATE=2023.05.13\n'
                         'TERMUX_PKG_SHA256=' + SELINUX_SOURCE_SHA256 + '\n')
    return _replace_once(text,
                         '\t# FIXME: We would like to enable checksums when downloading\n'
                         '\t# tar files, but they change each time as the tar metadata\n'
                         '\t# differs: https://github.com/google/gitiles/issues/84\n',
                         '\t# Always verify source bytes, including helper cache hits, before cp.\n'
                         '\tpython3 - "$TERMUX_PKG_SRCDIR" '
                         "<<'NEKOPORT_SELINUX_GUARD_PY' || termux_error_exit "
                         '"NekoPort: SELinux source verification failed"\n'
                         + SELINUX_GUARD_PYTHON + 'NEKOPORT_SELINUX_GUARD_PY\n')


def _rav1e(text):
    text = _replace_once(text, 'TERMUX_PKG_LICENSE="BSD 2-Clause"\n',
                         'TERMUX_PKG_LICENSE="BSD 2-Clause"\n'
                         'TERMUX_PKG_LICENSE_FILE="LICENSE, PATENTS"\n')
    text = _replace_once(text, 'termux_step_post_get_source() {\n',
                         RAV1E_HELPERS + 'termux_step_post_get_source() {\n'
                         '\tnekoport_rav1e_source_guard snapshot\n')
    text = _replace_once(text, '\tcargo fetch \\\n',
                         '\tnekoport_rav1e_cargo fetch --locked \\\n')
    text = _replace_once(text, '\tcargo install \\\n',
                         '\tnekoport_rav1e_cargo install --offline \\\n')
    return _replace_once(text, '\tcargo cbuild \\\n',
                         '\tnekoport_rav1e_cargo cbuild --locked --offline \\\n')


def transform(files, names=NAMES):
    """Pure fail-closed transform; exactly the selected COMPLETE original trees."""
    selected = _names(names)
    expected = {path for path in PINNED_FILES
                if any(path.startswith("packages/" + name + "/") for name in selected)}
    if not isinstance(files, Mapping):
        raise ValueError("support files must be a complete UTF-8 mapping")
    if set(files) != expected:
        raise ValueError("pinned support recipe file manifest changed")
    for path in expected:
        if not isinstance(files[path], str):
            raise ValueError("support recipe file must be UTF-8 text: " + path)
        try:
            files[path].encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("support recipe file must be UTF-8 text: " + path) from exc
    for name in selected:
        if recipe_digest(files, name) != UPSTREAM_TREE_SHA256[name]:
            raise ValueError("pinned support recipe tree changed or variant already applied: " + name)
    # A digest match alone is enough to authenticate the trees. These exact
    # contexts additionally keep the intended edits auditable and fail closed.
    result = dict(files)
    for name in selected:
        path = "packages/" + name + "/build.sh"
        result[path] = (_selinux if name == "libandroid-selinux" else _rav1e)(files[path])
    return result


def _real_directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("support recipe requires a real non-symlink directory: " + str(path))


def _read_recipes(root, selected):
    _real_directory(root / "packages")
    files = {}
    for name in selected:
        directory = root / "packages" / name
        _real_directory(directory)
        for path in sorted(directory.rglob("*")):
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise ValueError("support recipe symlink not supported: " + str(path))
            if stat.S_ISREG(mode):
                try:
                    files[path.relative_to(root).as_posix()] = path.read_bytes().decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ValueError("support recipe is not UTF-8: " + str(path)) from exc
            elif not stat.S_ISDIR(mode):
                raise ValueError("support recipe special file not supported: " + str(path))
    return files


def apply_variant(checkout, names=NAMES):
    """Preflight all selected trees; write only selected build.sh; return evidence.

    Use an idle disposable checkout: this is not a multi-file transaction against
    concurrent writers or I/O errors. Commit/pristine validation is the caller's
    job. A final complete manifest/byte recheck precedes the first write.
    """
    selected = _names(names)
    raw_root = Path(checkout).absolute()
    # Do not silently resolve away a symlink at the checkout or any ancestor.
    for component in (raw_root, *raw_root.parents):
        if component.is_symlink():
            raise ValueError("checkout ancestor symlink not supported: " + str(component))
    root = raw_root.resolve(strict=True)
    _real_directory(root)
    before = _read_recipes(root, selected)
    after = transform(before, names=selected)
    changed = ["packages/" + name + "/build.sh" for name in selected]
    sources = {name: json.loads(json.dumps(SOURCE_EVIDENCE[name])) for name in selected}
    source_evidence_bytes = json.dumps(sources, sort_keys=True, separators=(",", ":")).encode("utf-8")
    evidence = {
        "variantId": VARIANT_ID,
        "termuxCommitRequired": TERMUX_COMMIT,
        "names": list(selected),
        "verification": "candidate",
        "deviceTested": False,
        "sourceDependencyAllowlistChanged": False,
        "targetRepositoryGuardChanged": False,
        "hostToolSetupChanged": False,
        "sourceOfferComplete": False,
        "legalApproval": False,
        "changedFiles": changed,
        "deletedSubpackages": [],
        "files": {path: {"beforeSha256": _sha(before[path].encode("utf-8")),
                         "afterSha256": _sha(after[path].encode("utf-8"))}
                  for path in sorted(before)},
        "sourceRecipes": {name: {"beforeSha256": recipe_digest(before, name),
                                 "afterSha256": recipe_digest(after, name)}
                          for name in selected},
        "sourceEvidence": sources,
        # Digest of THIS pinned summary, not the external evidence JSON files.
        "sourceEvidenceDigestEncoding": "UTF-8 JSON, sorted keys, separators=(',', ':')",
        "sourceEvidenceSha256": _sha(source_evidence_bytes),
        "reviewNotes": list(REVIEW_NOTES),
    }
    if _read_recipes(root, selected) != before:
        raise ValueError("support recipes changed during variant preflight")
    for relative in changed:
        # Safe checkout-relative paths are fixed constants, not caller input.
        if PurePosixPath(relative).is_absolute() or ".." in PurePosixPath(relative).parts:
            raise ValueError("invalid fixed support recipe path")
        (root / relative).write_bytes(after[relative].encode("utf-8"))
    return evidence
