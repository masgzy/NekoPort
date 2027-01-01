#!/usr/bin/env python3
"""Strict offline notice-only variant, AFTER php_variant and BEFORE support.

transform(files) accepts a COMPLETE packages/php/ POSIX-path -> bytes mapping;
apply_variant(checkout) preflights it twice and changes only build.sh and the
three retained subpackage include lists. No source, patch, dependency, source
license assignment, configure flag or upstream checksum is modified.

The post-PHP tree is mechanically bound to the STATIC original PHP tree pin:
restore the reviewed original shell files, hash the COMPLETE reconstructed tree,
then require php_variant.transform(dependencies=False) to reproduce EVERY input
byte. This is not a caller-provided pin or a pin learned from the working tree.

The generated host-Python hook retains the same intentional notice superset in
four independently owned docdirs, never borrowing a parent .deb's notices. It
does not certify legal completeness or claim every binary contains every listed
component. External libgd/libsodium notices remain those dependencies' duty.
The PHP-owned prefix/tmp sentinel is intentional: OPcache/coreutils compile in
usr/tmp; TMPDIR=runtime/tmp does NOT provide that separate directory.

No shell, network, Git, build or target binary is run by this module. The caller
must own an idle disposable checkout and verify its commit/pristine provenance
before the earlier PHP variant. Preflight is not an I/O/concurrency transaction.
"""

from collections.abc import Mapping
import hashlib
from pathlib import Path
import stat

import php_variant


TERMUX_COMMIT = "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645"
VARIANT_ID = "nekoport-php-source-notices-runtime-dir-v1"
RECIPE_PATH = "packages/php/"
BUILD_PATH = RECIPE_PATH + "build.sh"
ORIGINAL_TREE_SHA256 = "8ad970d2e8075b6624a50ab3c8e1e5b93f0544f0696d30673141d05c2ceb9485"
SOURCE_SHA256 = "d0adc061d393462c185bdea1cb597ae96670b7e18bb4968da0d7be0910fd8292"
RUNTIME_ROOTS = ("php", "php-fpm", "php-gd", "php-sodium")
RUNTIME_MARKER = "tmp/.nekoport-runtime-dir"

# Source path, unique flat destination name, exact source SHA256. Reviewed from
# the actually downloaded SOURCE_SHA256 archive; no tests or generated headers.
NOTICE_FILES = (
    ("LICENSE", "LICENSE.PHP", "b42e4df5e50e6ecda1047d503d6d91d71032d09ed1027ba1ef29eed26f890c5a"),
    ("TSRM/LICENSE", "LICENSE.TSRM", "fe97b8423e34199f7df3e65fd53c4df067a56ab6fe0f2296474ba7da0656460c"),
    ("Zend/LICENSE", "LICENSE.Zend", "509aeb3be64e428d7e0004ce224620ab01bf94adaacefbb449611939df56bc5b"),
    ("Zend/asm/LICENSE", "LICENSE.Zend-asm", "c9bff75738922193e67fa726fa225535870d2aa1059f91452c411736284ad566"),
    ("ext/bcmath/libbcmath/LICENSE", "LICENSE.libbcmath", "7586d794d062a2a4a16513d95358aecaee4450e2062f7e64ce5ce63ac7212fd6"),
    ("ext/date/lib/LICENSE.rst", "LICENSE.timelib", "2120d029e7c67b9d08c1f665f1c3ed581206f00970b664cccdebe1419bf566e9"),
    ("ext/fileinfo/libmagic/LICENSE", "LICENSE.libmagic", "0bfa856a9930bddadbef95d1be1cf4e163c0be618e76ea3275caaf255283e274"),
    ("ext/lexbor/LICENSE", "LICENSE.Lexbor", "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594"),
    ("ext/lexbor/NOTICE", "NOTICE.Lexbor", "b87f965fd2eba846a0a502d633dd7e7a680b93de5c514c404c948ccf1e5c9dc7"),
    ("ext/mbstring/libmbfl/LICENSE", "LICENSE.libmbfl", "31d9cadcc63c15b79fc59c70f043956104a34c75f23f0ac0ada53c1edfeb88ca"),
    ("ext/opcache/jit/ir/LICENSE", "LICENSE.OPcache-IR", "852f2a779458e30d09852bdf6b9a775eabfd4c9f8ac9e5a4b182a2942ae4c9e9"),
    ("ext/standard/libavifinfo/LICENSE", "LICENSE.libavifinfo", "5d40dcb72f934c3d08e10ddb8ba4844de17bf6f9aabc1a382aacf8a8bf4567f8"),
    ("ext/uri/uriparser/COPYING.BSD-3-Clause", "LICENSE.uriparser", "287f09e6546a9610f949f89e8fb937cacfeabd7bfaa8c8a0c18312193bf04ad3"),
    ("sapi/fpm/LICENSE", "LICENSE.FPM", "28b9b14401f49784efd2246b32f745c2cd998f4f425be677f29e02a33e68bfed"),
    ("sapi/fpm/CREDITS", "NOTICE.FPM", "b8ac64bbbab8ffc30c13968407f5fbfecd14fd9859af86adc0b10a819ebe1456"),
    ("ext/gd/CREDITS", "NOTICE.GD", "e92a0c91905272d148282eb0f42cb5981d9ab5ac765c85740ed64e2824f74028"),
    ("ext/sodium/CREDITS", "NOTICE.Sodium", "e716e42db58836669d276d50b39594900ddff71218b9179cb83ea11849ca5220"),
)

INSTALL_PYTHON = r'''import hashlib
import json
import os
from pathlib import Path
import stat
import sys

notices = __NOTICES__
packages = __PACKAGES__
archive_sha256 = __SOURCE_SHA256__
marker_relative = __MARKER__

def fail(message):
    raise SystemExit("PHP source notices: " + message)

def absolute(argument):
    path = Path(argument)
    if not argument or not path.is_absolute() or ".." in path.parts:
        fail("expected absolute path without parent traversal")
    return path

source, prefix = absolute(sys.argv[1]), absolute(sys.argv[2])

def status(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None

def directories(path, *, missing=False):
    # lstat every ancestor, not only the last component: never follow symlinks.
    for entry in reversed((path, *path.parents)):
        entry_status = status(entry)
        if entry_status is None and missing:
            continue
        if entry_status is None or not stat.S_ISDIR(entry_status.st_mode):
            fail("ancestor is not a real directory: " + str(entry))

directories(source)
directories(prefix)
if source == prefix or source in prefix.parents or prefix in source.parents:
    fail("source and prefix must be disjoint")

# ALL input bytes, ancestor types, destinations and marker are preflighted before
# mkdir/open/chmod. No unverified source file or parent-package artifact is used.
inputs = {}
for relative, destination, expected_sha256 in notices:
    path = source / relative
    directories(path.parent)
    file_status = status(path)
    if file_status is None or not stat.S_ISREG(file_status.st_mode):
        fail("source is not a regular file: " + relative)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        fail("source SHA256 changed: " + relative)
    inputs[relative] = data

explanation = (
    "Source-derived PHP notice material; intentional conservative superset.\n"
    "Each of php, php-fpm, php-gd and php-sodium owns this same complete set.\n"
    "This is not a claim that each binary contains every listed component,\n"
    "not a complete dependency/source offer, and not legal certification.\n"
    "All upstream notice bytes and source licenses remain unmodified.\n"
    "GD/Sodium credits describe PHP wrappers, not external libgd/libsodium licenses.\n"
    "External dependencies require their own retained notices and source review.\n"
    "LICENSE.PHP is copied from source; the framework may later install LICENSE.\n"
    "PHP owns usr/tmp/.nekoport-runtime-dir for compiled OPcache/coreutils paths.\n"
    "TMPDIR=runtime/tmp does not replace the separate compiled usr/tmp directory.\n"
).encode("utf-8")
manifest = (json.dumps({
    "upstreamArchiveSha256Required": archive_sha256,
    "archiveVerification": "build framework must verify before extraction",
    "noticeSelection": "intentional superset, not a binary component inventory",
    "sourceOfferComplete": False,
    "legalVerified": False,
    "files": {relative: {"destination": destination,
                          "sha256": hashlib.sha256(inputs[relative]).hexdigest(),
                          "bytes": len(inputs[relative])}
              for relative, destination, expected in notices},
}, sort_keys=True, indent=2) + "\n").encode("utf-8")
outputs = {}
for package in packages:
    doc = prefix / "share/doc" / package
    for relative, destination, expected in notices:
        outputs[doc / destination] = inputs[relative]
    outputs[doc / "NOTICE.NEKOPORT"] = explanation
    outputs[doc / "NOTICE.source-manifest.json"] = manifest
outputs[prefix / marker_relative] = b""

for target in sorted(outputs):
    directories(target.parent, missing=True)
    if status(target) is not None:
        fail("destination already exists (including symlink/special): " + str(target))

# The build must exclusively own source/prefix. Exclusive creation still refuses
# a colliding leaf appearing after preflight; this is not a race-proof transaction.
for target, data in sorted(outputs.items()):
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as output:
        output.write(data)
        os.fchmod(output.fileno(), 0o644)
'''.replace("__NOTICES__", repr(NOTICE_FILES)).replace(
    "__PACKAGES__", repr(RUNTIME_ROOTS)).replace(
    "__SOURCE_SHA256__", repr(SOURCE_SHA256)).replace("__MARKER__", repr(RUNTIME_MARKER))

POST_MAKE_INSTALL = '''
# NekoPort: same-source notices for every retained split; PHP owns compiled tmp.
termux_step_post_make_install() {
	if ! python3 - "$TERMUX_PKG_SRCDIR" "$TERMUX_PREFIX" <<'NEKOPORT_PHP_NOTICES_PY'
''' + INSTALL_PYTHON + '''NEKOPORT_PHP_NOTICES_PY
	then
		termux_error_exit "PHP notice/runtime-directory installation failed"
		return 1
	fi
}
'''


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def recipe_digest(files):
    """prepare.digest_tree framing: recipe-relative path NUL length NUL bytes."""
    digest = hashlib.sha256()
    for path, data in sorted(files.items()):
        if not path.startswith(RECIPE_PATH):
            raise ValueError("path outside PHP recipe")
        digest.update(path[len(RECIPE_PATH):].encode("utf-8") + b"\0")
        digest.update(str(len(data)).encode("ascii") + b"\0" + data)
    return digest.hexdigest()


def _validate_post_php(files):
    if not isinstance(files, Mapping) or any(
            not isinstance(path, str) or not isinstance(data, bytes)
            for path, data in files.items()):
        raise ValueError("expected complete POSIX path -> bytes mapping")
    original_shell = {path: text for path, text in php_variant.PINNED_FILES.items()
                      if path.startswith(RECIPE_PATH)}
    patch_paths = {RECIPE_PATH + name for name in php_variant.UNCHANGED_PATCHES["php"]}
    removed = set(php_variant.DELETE_SUBPACKAGES) & set(original_shell)
    expected = (set(original_shell) | patch_paths) - removed
    if set(files) != expected:
        raise ValueError("post-PHP recipe manifest changed; missing=" +
                         repr(sorted(expected - set(files))) + " extra=" +
                         repr(sorted(set(files) - expected)))
    # Only the patches come from the caller, and their COMPLETE original-tree
    # hash must match the independent static reviewed pin, before transformation.
    pristine = {path: text.encode("utf-8") for path, text in original_shell.items()}
    pristine.update({path: files[path] for path in patch_paths})
    if recipe_digest(pristine) != ORIGINAL_TREE_SHA256:
        raise ValueError("original PHP full-tree pin mismatch (patch byte drift)")
    try:
        mechanical, _ = php_variant.transform(
            {path: data.decode("utf-8") for path, data in pristine.items()},
            dependencies=False)
    except UnicodeDecodeError as exc:
        raise ValueError("original PHP recipe must be UTF-8") from exc
    if dict(files) != {path: text.encode("utf-8") for path, text in mechanical.items()}:
        raise ValueError("exact post-PHP bytes changed or notices variant already applied")


def transform(files):
    """Return a new complete bytes mapping; no filesystem reads or writes."""
    _validate_post_php(files)
    after = dict(files)
    if b"termux_step_post_make_install" in after[BUILD_PATH]:
        raise ValueError("post-install hook already exists")
    after[BUILD_PATH] += POST_MAKE_INSTALL.encode("utf-8")
    for package in RUNTIME_ROOTS[1:]:
        path = RECIPE_PATH + package + ".subpackage.sh"
        old = after[path].splitlines(keepends=True)[0]
        if not old.startswith(b'TERMUX_SUBPKG_INCLUDE="') or not old.endswith(b'"\n'):
            raise ValueError("subpackage include context changed")
        new = old[:-2] + (" share/doc/" + package + '/"\n').encode("ascii")
        after[path] = new + after[path][len(old):]
    return after


def _read_recipe(root):
    for ancestor in (root, *root.parents, root / "packages", root / "packages/php"):
        try:
            mode = ancestor.lstat().st_mode
        except FileNotFoundError as exc:
            raise ValueError("missing recipe ancestor: " + str(ancestor)) from exc
        if not stat.S_ISDIR(mode):
            raise ValueError("recipe ancestor is not real directory (symlink/special): " + str(ancestor))
    files = {}
    # This pinned recipe is flat; unknown directories (even empty) fail closed.
    for path in sorted((root / "packages/php").iterdir()):
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("recipe entry is not regular (symlink/directory/special): " + str(path))
        files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


def apply_variant(checkout):
    """After php_variant, before support: strict preflight then four-file write."""
    root = Path(checkout).absolute()
    if ".." in root.parts:
        raise ValueError("checkout parent traversal is not supported")
    before = _read_recipe(root)
    after = transform(before)
    changed = sorted(path for path in before if before[path] != after[path])
    evidence = {
        "variantId": VARIANT_ID,
        "termuxCommitRequired": TERMUX_COMMIT,
        "requiredPrecedingVariantId": php_variant.VARIANT_ID,
        "originalRecipeTreeSha256Required": ORIGINAL_TREE_SHA256,
        "upstreamArchiveSha256Required": SOURCE_SHA256,
        "runtimeRoots": list(RUNTIME_ROOTS),
        "verification": "candidate",
        "compiled": False,
        "deviceTested": False,
        "legalVerified": False,
        "sourceOfferComplete": False,
        "deletedSubpackages": [],
        "changedFiles": changed,
        "files": {path: {"beforeSha256": _sha(before[path]),
                          "afterSha256": _sha(after[path])} for path in sorted(before)},
        "sourceRecipes": {"php": {"beforeSha256": recipe_digest(before),
                                    "afterSha256": recipe_digest(after)}},
        "noticeSources": {path: {"destination": name, "sha256Required": digest}
                          for path, name, digest in NOTICE_FILES},
        "noticeSelection": "same intentional superset in each independently owned docdir",
        "licenseMaterialOrigin": "same SHA256-verified PHP source, never parent deb",
        "runtimeDirectory": {"path": "tmp", "marker": RUNTIME_MARKER,
                             "owner": "php", "markerBytes": 0,
                             "reason": "compiled usr/tmp differs from TMPDIR runtime/tmp"},
        "sourceDependencyAllowlistChanged": False,
        "targetRepositoryGuardChanged": False,
    }
    if _read_recipe(root) != before:
        raise ValueError("PHP recipe changed during notices preflight")
    for relative in changed:
        (root / relative).write_bytes(after[relative])
    return evidence
