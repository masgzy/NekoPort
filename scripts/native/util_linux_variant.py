#!/usr/bin/env python3
"""Offline, fail-closed license-only variant of the pinned util-linux recipe.

The complete recipe filename set, every input byte, and the complete recipe tree
are pinned. Only build.sh and libuuid.subpackage.sh change. No versions, source
URLs/checksums, dependencies, configure flags, patches, or library code change.
The caller must validate the disposable checkout's commit/pristine state first.
No network, shell, Git, or target binary is run by apply_variant().

The installed hook uses host Python to copy license material from this package's
verified source tree, never from a parent .deb. Source notices deliberately retain
a conservative superset of full source texts, including header/test files; their
presence does not mean all those files are compiled or linked into libuuid.
"""

from collections.abc import Mapping
import hashlib
from pathlib import Path


TERMUX_COMMIT = "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645"
VARIANT_ID = "nekoport-util-linux-libuuid-license-v1"
RECIPE_PATH = "packages/util-linux/"
BUILD_PATH = RECIPE_PATH + "build.sh"
SUBPACKAGE_PATH = RECIPE_PATH + "libuuid.subpackage.sh"
SOURCE_SHA256 = "fbd62a100ab7bb8746ba0661255c3c48185b1e9021507c624da01fbc696330ec"
PINNED_TREE_SHA256 = "b6ba0b1bef0204707f3b46d765dbc087f1c973f586052b3ce6328507154c633a"
PINNED_SHA256 = {
    "blk-utils.subpackage.sh": "fa1d1d58b0edb7b34b2c529b1fc279c695cab862b352e4e259f194aaf1168364",
    "build.sh": "1ad76f324ac410efa3acaee111bb4a3a9beec89a2e0565036df4583e5b5d66a2",
    "configure.ac.patch": "6300917969a4ce6b6f9d765461a26dd4d31f1c9a5439cb6520704d0db36e7511",
    "fdisk.subpackage.sh": "ced309db93889a5bcc44cc19f747f35c21a71dfc2d74fa0e3e24b0ee607ae09d",
    "fix-cachestat.patch": "b275c1b1f6df7c60e96214842745b04f8b82d9aad2fc93c5cff1993fa23dd076",
    "fix-paths.patch": "9bab1414dd7cc9d7e605c43f30444724c4eb18f90a75c0501ef18177bb7acace",
    "lib-ismounted.c.patch": "d3d6a92deee736d1da6232ed680cc9bfbd2cc253f7d578295f8c4d51f2582f79",
    "lib-shells.c.patch": "2ace1105d38eea1eb47f9db8a9b9ebb7ee8a24f61c02cc681a983f2eaedde226",
    "lib-sysfs.c.patch": "5da3bc46cf60a54d3247bd785bd6b4402fa45c1d125ea821a55ba67247466ab7",
    "libblkid.subpackage.sh": "4ba0d72f271531e7f8c23e46d74233bb09f890397911c7793701dafd477c96b2",
    "libfdisk.subpackage.sh": "936c5008c71f38ef91eb1360b70e0bf89c39e16beb09d2d05086b40ef1b67c48",
    "libmount.subpackage.sh": "7166f6f0eee068bbfdaf731f2d4b85e66e9ee4b9aa5faf9fa4abfac11f0319ea",
    "libsmartcols.subpackage.sh": "91d040076db77c81fefbaa9ace80a7bca90f39d1dd613af3f3878e38529de11a",
    "libuuid.subpackage.sh": "823ea8ce6656cbf97ec5245b46648dd70671be52e10be2de8b7ab4ea8a254c96",
    "misc-utils-Makemodule.am.patch": "f0f5420206366b82231cd76faa469b2f11d1dd3430971d5eea0572fac842abf8",
    "misc-utils-lsfd-sock-xinfo.c.patch": "d61fe7042bd73ab9a14f8b8ce94f871a3b1b5406537ccb708bd3f2d0e8fbb7b4",
    "misc-utuls-lsfd-file.c.patch": "d1964d77baf53adc92a97e4b667923092a5af42f2f82e3fff31b97e8c7bdad3c",
    "more.alternatives": "6ef4ff663292e120d30183d1d1481d18e56e3893993de28ad7d3cbcdafed617c",
    "mount-utils.subpackage.sh": "0f116a48eecb0c4ba5c090149c970464d0cd3342107f49399203d00549454cd7",
    "schedutils-sched_attr.h.patch": "860c7b9cc03bbed98523a2d99bfa1d7699cfdf6ae3c9acebd77196526683e6fe",
    "sys-utils-ipcmk.c.patch": "500f381d9f5a8ca42d1c037386b1109bb40c1f4dbe073f27b589ba79e9f6c034",
    "sys-utils-ipcutils.c.patch": "b751fd0bd58677f7aba43317a1afdee1fd0d71edb4c321102e7133f090136e57",
    "sys-utils-ipcutils.h.patch": "693a928594f021a73cabc67d23e38288c278f80a0e641dfbee459ffb788e6c7f",
    "sys-utils-irq-common.patch": "a8785e6b9ca0e8d786540d797163e3083d447d9de0204d62a95118e13ef663d8",
    "sys-utils-nsenter.c.patch": "1ef099620186cd8567624980e2983ded43e580a455895784f34697f3b90bf9fe",
    "uuid-utils.subpackage.sh": "3a060e078119a9a2bbab2142253822ed02eafbe5f3a4a7e4314680f87dc6fe11",
    "versionsort.patch": "45dd0f06f899fc5a02ad8e67c5349a1ab7fe75b00ae0e730326b33f873d54c61",
}

LICENSE_PATHS = (
    "Documentation/licenses/COPYING.GPL-3.0-or-later",
    "Documentation/licenses/COPYING.GPL-2.0-or-later",
    "Documentation/licenses/COPYING.LGPL-2.1-or-later",
    "Documentation/licenses/COPYING.BSD-3-Clause",
    "Documentation/licenses/COPYING.BSD-4-Clause-UC",
    "Documentation/licenses/COPYING.ISC",
)
ORIGINAL_LICENSE_ASSIGNMENT = ('TERMUX_PKG_LICENSE_FILE="\n' +
                               ''.join('\t' + p + '\n' for p in LICENSE_PATHS) + '"\n')
LICENSE_ASSIGNMENT = 'TERMUX_PKG_LICENSE_FILE="' + ','.join(LICENSE_PATHS) + '"\n'
SUBPACKAGE_INCLUDE_CONTEXT = b"include/uuid/uuid.h\n\"\n"

# These names were inspected in the SHA256-verified util-linux-2.42.4 source tar.
# Retain the actual copyright-bearing source texts, not only generic BSD text.
UUID_NOTICE_PATHS = (
    "libuuid/src/Makemodule.am",
    "libuuid/src/clear.c",
    "libuuid/src/compare.c",
    "libuuid/src/copy.c",
    "libuuid/src/gen_uuid.c",
    "libuuid/src/isnull.c",
    "libuuid/src/pack.c",
    "libuuid/src/parse.c",
    "libuuid/src/predefined.c",
    "libuuid/src/test_uuid.c",
    "libuuid/src/unpack.c",
    "libuuid/src/unparse.c",
    "libuuid/src/uuid.h",
    "libuuid/src/uuidP.h",
    "libuuid/src/uuid_time.c",
    "libuuid/src/uuidd.h",
)
COMMON_NOTICE_PATHS = ("lib/randutils.c", "lib/md5.c", "lib/sha1.c")

LICENSE_INSTALL_PYTHON = r'''import hashlib
import json
from pathlib import Path
import sys

source = Path(sys.argv[1]).absolute()
prefix = Path(sys.argv[2]).absolute()
licenses = __LICENSE_PATHS__
uuid_notices = __UUID_NOTICE_PATHS__
common_notices = __COMMON_NOTICE_PATHS__
archive_sha256 = __SOURCE_SHA256__

def fail(message):
    raise SystemExit("libuuid license material: " + message)

def no_symlink(path):
    for entry in (path, *path.parents):
        if entry.is_symlink():
            fail("symlink not allowed: " + str(entry))

no_symlink(source)
no_symlink(prefix)
if not source.is_dir() or not prefix.is_dir():
    fail("source and prefix must be existing real directories")

# Check all inputs before creating directories or writing even the first notice.
def load(relative):
    path = source / relative
    no_symlink(path)
    if not path.is_file():
        fail("missing regular source file: " + relative)
    data = path.read_bytes()
    if not data.strip():
        fail("empty source file: " + relative)
    return data

actual_uuid = {
    p.relative_to(source).as_posix()
    for pattern in ("*.c", "*.h", "*.h.in")
    for p in (source / "libuuid/src").glob(pattern)
}
expected_uuid = set(uuid_notices) - {"libuuid/src/Makemodule.am"}
if actual_uuid != expected_uuid:
    fail("libuuid source notice filename set changed")

# Full upstream include headers are a conservative notice superset. The pinned
# source archive, not a generated build include directory, supplies these bytes.
header_paths = sorted({
    p.relative_to(source).as_posix()
    for pattern in ("*.h", "*.h.in")
    for p in (source / "include").glob(pattern)
})
if not header_paths:
    fail("missing upstream include header notices")
notice_paths = sorted(set(uuid_notices) | set(common_notices) | set(header_paths))
inputs = {p: load(p) for p in sorted(set(licenses) | {"COPYING", "libuuid/COPYING"} |
                                   set(notice_paths))}
if not any(b"copyright" in inputs[p].lower() for p in uuid_notices
           if p != "libuuid/src/Makemodule.am"):
    fail("missing libuuid source copyright notices")

outputs = {"COPYING": inputs["libuuid/COPYING"],
           "COPYING.util-linux": inputs["COPYING"]}
for relative in licenses:
    outputs["licenses/" + Path(relative).name] = inputs[relative]
notice_header = (
    b"Complete upstream source texts retained for copyright/license notices.\n"
    b"Conservative superset: headers and tests need not be compiled or linked.\n"
    b"Library license: see COPYING and licenses/COPYING.BSD-3-Clause.\n"
    b"COPYING.util-linux is upstream project context, not a claim libuuid is GPL.\n"
)
chunks = [notice_header]
for relative in notice_paths:
    chunks += [b"\n===== BEGIN SOURCE " + relative.encode("ascii") + b" =====\n",
               inputs[relative],
               b"\n===== END SOURCE " + relative.encode("ascii") + b" =====\n"]
outputs["COPYING.source-notices"] = b"".join(chunks)
outputs["COPYING.source-manifest.json"] = (json.dumps({
    "upstreamArchiveSha256Required": archive_sha256,
    "archiveVerification": "performed by build framework before source extraction",
    "noticeSelection": "full source texts; conservative superset, not a linked-file list",
    "files": {p: {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
              for p, data in sorted(inputs.items())},
}, sort_keys=True, indent=2) + "\n").encode("utf-8")
doc = prefix / "share/doc/libuuid"
no_symlink(doc)
for parent in (prefix / "share", prefix / "share/doc", doc, doc / "licenses"):
    if parent.exists() and not parent.is_dir():
        fail("documentation parent is not a directory: " + str(parent))
for relative in outputs:
    target = doc / relative
    no_symlink(target)
    if target.exists() and not target.is_file():
        fail("documentation target is not a regular file: " + str(target))

# No parent-package license files are moved or read. Only source bytes are used.
for relative, data in sorted(outputs.items()):
    target = doc / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    target.chmod(0o644)
'''.replace("__LICENSE_PATHS__", repr(LICENSE_PATHS)).replace(
    "__UUID_NOTICE_PATHS__", repr(UUID_NOTICE_PATHS)).replace(
    "__COMMON_NOTICE_PATHS__", repr(COMMON_NOTICE_PATHS)).replace(
    "__SOURCE_SHA256__", repr(SOURCE_SHA256))

POST_MAKE_INSTALL = '''
# NekoPort: source-derived notices must follow the independently selected libuuid.
termux_step_post_make_install() {
	python3 - "$TERMUX_PKG_SRCDIR" "$TERMUX_PREFIX" <<'NEKOPORT_UUID_LICENSE_PY' || return $?
''' + LICENSE_INSTALL_PYTHON + '''NEKOPORT_UUID_LICENSE_PY
}
'''


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def recipe_digest(files):
    """prepare.digest_tree-compatible: relative path NUL length NUL raw bytes."""
    digest = hashlib.sha256()
    for path, data in sorted(files.items()):
        if not path.startswith(RECIPE_PATH):
            raise ValueError("path outside util-linux recipe")
        digest.update(path[len(RECIPE_PATH):].encode("utf-8") + b"\0")
        digest.update(str(len(data)).encode("ascii") + b"\0" + data)
    return digest.hexdigest()


def transform(files):
    """Return a new complete POSIX path -> bytes mapping; validate before edits."""
    if not isinstance(files, Mapping) or any(
            not isinstance(p, str) or not isinstance(data, bytes)
            for p, data in files.items()):
        raise ValueError("expected POSIX path -> complete bytes mapping")
    expected = {RECIPE_PATH + name for name in PINNED_SHA256}
    if set(files) != expected:
        raise ValueError("recipe file manifest changed; missing=" + repr(sorted(expected - set(files))) +
                         " extra=" + repr(sorted(set(files) - expected)))
    for path, data in sorted(files.items()):
        if _sha(data) != PINNED_SHA256[path[len(RECIPE_PATH):]]:
            raise ValueError("pinned recipe bytes changed or variant already applied: " + path)
    if recipe_digest(files) != PINNED_TREE_SHA256:
        raise ValueError("pinned recipe tree digest changed")
    before = files[BUILD_PATH]
    old_license = ORIGINAL_LICENSE_ASSIGNMENT.encode("utf-8")
    if before.count(old_license) != 1 or b"termux_step_post_make_install" in before:
        raise ValueError("pinned license/hook context changed")
    subpackage = files[SUBPACKAGE_PATH]
    if subpackage.count(SUBPACKAGE_INCLUDE_CONTEXT) != 1:
        raise ValueError("pinned libuuid include context changed")
    after = dict(files)
    after[BUILD_PATH] = before.replace(old_license, LICENSE_ASSIGNMENT.encode("utf-8"), 1) + \
        POST_MAKE_INSTALL.encode("utf-8")
    after[SUBPACKAGE_PATH] = subpackage.replace(
        SUBPACKAGE_INCLUDE_CONTEXT, b'include/uuid/uuid.h\nshare/doc/libuuid/\n"\n', 1)
    return after


def _no_symlink_ancestors(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("symlink path not supported: " + str(path))


def _read_recipe(root):
    _no_symlink_ancestors(root)
    for directory in (root, root / "packages", root / RECIPE_PATH):
        if not directory.is_dir():
            raise ValueError("recipe ancestor must be a real directory: " + str(directory))
        _no_symlink_ancestors(directory)
    files = {}
    for path in sorted((root / RECIPE_PATH).iterdir()):
        if path.is_symlink():
            raise ValueError("recipe symlink not supported: " + str(path))
        if not path.is_file():
            raise ValueError("recipe unexpected directory or special file: " + str(path))
        files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


def apply_variant(checkout):
    """Preflight the whole idle disposable recipe, write two files, return SHAs.

    No transaction against concurrent writers or I/O failures is claimed. A second
    complete read catches drift before writes; callers must exclusively own this
    disposable checkout throughout application. Unknown directories, symlinks,
    byte drift, missing files, and repeat application are rejected.
    """
    root = Path(checkout).absolute()
    before = _read_recipe(root)
    after = transform(before)
    changed = sorted(p for p in before if before[p] != after[p])
    evidence = {
        "variantId": VARIANT_ID,
        "termuxCommitRequired": TERMUX_COMMIT,
        "runtimeRoots": ["libuuid"],
        "verification": "candidate",
        "deviceTested": False,
        "deletedSubpackages": [],
        "changedFiles": changed,
        "files": {p: {"beforeSha256": _sha(before[p]), "afterSha256": _sha(after[p])}
                  for p in sorted(before)},
        "sourceRecipes": {"util-linux": {"beforeSha256": recipe_digest(before),
                                          "afterSha256": recipe_digest(after)}},
        "upstreamArchiveSha256Required": SOURCE_SHA256,
        "sourceDependencyAllowlistChanged": False,
        "targetRepositoryGuardChanged": False,
        "licenseMaterialOrigin": "same verified util-linux source, never parent deb",
        "noticeSelection": "full source texts; conservative superset, not a linked-file list",
    }
    if _read_recipe(root) != before:
        raise ValueError("recipe tree changed during variant preflight")
    for relative in changed:
        (root / relative).write_bytes(after[relative])
    return evidence
