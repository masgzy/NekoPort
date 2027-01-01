#!/usr/bin/env python3
"""Opt-in libavif LOCAL libyuv source guard, AFTER php_variant dependencies.

Only transforms an exact complete post-PHP libavif recipe tree. Applying this
module is offline: it neither runs git nor builds anything. The generated host
recipe fetches and checks libyuv; CMake can only build the supplied source.
No prepare, bundle, allowlist or workflow integration is implied.
"""

from collections.abc import Mapping
import hashlib
import json
from pathlib import Path
import stat

import php_variant


VARIANT_ID = "nekoport-libavif-local-libyuv-fixed-source-v1"
TERMUX_COMMIT = php_variant.TERMUX_COMMIT
RECIPE = "packages/libavif/build.sh"
LIBYUV_URL = "https://chromium.googlesource.com/libyuv/libyuv"
LIBYUV_COMMIT = "644251f252a84bf8ce91ff0aca86a9b16b069ab8"
LIBYUV_TREE = "ba22b636166dc16532fcc9d5a9524117432d1782"
LIBYUV_SOURCE_SHA256 = "fc9a724091f84a899199fd48350bf387bf740969e41adde823a6233a24da2765"
LIBYUV_LICENSE_SHA256 = "2b2cc1180c7e6988328ad2033b04b80117419db9c4c584918bbb3cfec7e9364f"
LIBAVIF_SOURCE_SHA256 = "2b645287340ba5a631d268b551dc2d72bd73ac33335962dd36dcdb6d8366921d"
LIBAVIF_MAIN_SHA256 = "2734969c3a582302df2e09358518ec87b1f4107f86d8e5bc4aced0812b548143"
LIBAVIF_LICENSE_SHA256 = "165abf92cc04b39e80d29cadea7a6a7e8fddf59407d4ad2616507a7ebe8216f9"
LOCAL_MODULE_SHA256 = "e0bb97e920eaec8442c84ebf99c55a6bfb17ae61228d750a1c135d495aad23df"
MODULE_PATH = "cmake/Modules/LocalLibyuv.cmake"

# Complete text read from the SHA256-verified 1.4.2 source tar, not inferred
# from the recipe or copied from another libavif release.
ORIGINAL_LOCAL_MODULE = '''# When changing the commit below to a newer version of libyuv, it is best to make sure it is being used by chromium,
# because the test suite of chromium provides additional test coverage of libyuv.
# It can be looked up at https://source.chromium.org/chromium/chromium/src/+/main:DEPS?q=libyuv.
set(AVIF_LIBYUV_TAG "644251f252a84bf8ce91ff0aca86a9b16b069ab8")

set(AVIF_LIBYUV_BUILD_DIR "${AVIF_SOURCE_DIR}/ext/libyuv/build")
# If ${ANDROID_ABI} is set, look for the library under that subdirectory.
if(DEFINED ANDROID_ABI)
    set(AVIF_LIBYUV_BUILD_DIR "${AVIF_LIBYUV_BUILD_DIR}/${ANDROID_ABI}")
endif()
set(LIB_FILENAME "${AVIF_LIBYUV_BUILD_DIR}/${AVIF_LIBRARY_PREFIX}yuv${CMAKE_STATIC_LIBRARY_SUFFIX}")

if(EXISTS "${LIB_FILENAME}")
    message(STATUS "libavif(AVIF_LIBYUV=LOCAL): compiled library found at ${LIB_FILENAME}")
    set(LIBYUV_INCLUDE_DIR "${AVIF_SOURCE_DIR}/ext/libyuv/include")

    add_library(yuv::yuv STATIC IMPORTED GLOBAL)
    set_target_properties(yuv::yuv PROPERTIES IMPORTED_LOCATION "${LIB_FILENAME}" AVIF_LOCAL ON)
    target_include_directories(yuv::yuv INTERFACE "${LIBYUV_INCLUDE_DIR}")
    set_target_properties(yuv::yuv PROPERTIES FOLDER "ext/libyuv")
else()
    message(STATUS "libavif(AVIF_LIBYUV=LOCAL): compiled library not found at ${LIB_FILENAME}; using FetchContent")
    if(EXISTS "${AVIF_SOURCE_DIR}/ext/libyuv")
        message(STATUS "libavif(AVIF_LIBYUV=LOCAL): ext/libyuv found; using as FetchContent SOURCE_DIR")
        set(FETCHCONTENT_SOURCE_DIR_LIBYUV "${AVIF_SOURCE_DIR}/ext/libyuv")
        message(CHECK_START "libavif(AVIF_LIBYUV=LOCAL): configuring libyuv")
    else()
        message(CHECK_START "libavif(AVIF_LIBYUV=LOCAL): fetching and configuring libyuv")
    endif()

    # unset JPEG_FOUND so that libyuv does not find it
    set(JPEG_FOUND_ORIG ${JPEG_FOUND})
    unset(JPEG_FOUND CACHE)
    set(CMAKE_DISABLE_FIND_PACKAGE_JPEG TRUE)

    FetchContent_Declare(
        libyuv
        EXCLUDE_FROM_ALL
        GIT_REPOSITORY "https://chromium.googlesource.com/libyuv/libyuv"
        GIT_TAG "${AVIF_LIBYUV_TAG}"
        UPDATE_COMMAND ""
    )

    avif_fetchcontent_makeavailable_cmake(libyuv)

    set(JPEG_FOUND ${JPEG_FOUND_ORIG})
    unset(JPEG_FOUND_ORIG CACHE)
    set(CMAKE_DISABLE_FIND_PACKAGE_JPEG FALSE)

    set_target_properties(yuv PROPERTIES AVIF_LOCAL ON POSITION_INDEPENDENT_CODE ON)

    add_library(yuv::yuv ALIAS yuv)

    set(LIBYUV_INCLUDE_DIR "${libyuv_SOURCE_DIR}/include")

    target_include_directories(yuv INTERFACE ${LIBYUV_INCLUDE_DIR})

    if(EXISTS "${AVIF_SOURCE_DIR}/ext/libyuv")
        set_target_properties(yuv PROPERTIES FOLDER "ext/libyuv")
    endif()

    message(CHECK_PASS "complete")
endif()

set(libyuv_FOUND ON)

set(LIBYUV_VERSION_H "${LIBYUV_INCLUDE_DIR}/libyuv/version.h")
if(EXISTS ${LIBYUV_VERSION_H})
    # message(STATUS "Reading: ${LIBYUV_VERSION_H}")
    file(READ ${LIBYUV_VERSION_H} LIBYUV_VERSION_H_CONTENTS)
    string(REGEX MATCH "#define LIBYUV_VERSION ([0-9]+)" _ ${LIBYUV_VERSION_H_CONTENTS})
    set(LIBYUV_VERSION ${CMAKE_MATCH_1})
    # message(STATUS "libyuv version detected: ${LIBYUV_VERSION}")
endif()
if(NOT LIBYUV_VERSION)
    message(STATUS "libyuv version detection failed.")
endif()
'''

# Shared verbatim by the host hook and CMake's read-only verification. The
# regular-file digest matches Termux's sorted GNU sha256sum-line algorithm.
# Symlinks/specials/.gitmodules are independently rejected, not merely omitted.
SOURCE_VALIDATION_PYTHON = r'''import hashlib
import os
from pathlib import Path
import stat
import sys

EXPECTED_COMMIT = "644251f252a84bf8ce91ff0aca86a9b16b069ab8"
EXPECTED_TREE = "ba22b636166dc16532fcc9d5a9524117432d1782"
EXPECTED_SOURCE = "fc9a724091f84a899199fd48350bf387bf740969e41adde823a6233a24da2765"
EXPECTED_LICENSE = "2b2cc1180c7e6988328ad2033b04b80117419db9c4c584918bbb3cfec7e9364f"


def real_directory(path):
    path = Path(path).absolute()
    for component in (path, *path.parents):
        if component.is_symlink():
            raise ValueError("NekoPort: directory symlink: " + str(component))
    if not path.is_dir():
        raise ValueError("NekoPort: expected real directory: " + str(path))
    return path


def regular_bytes(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("NekoPort: expected regular file: " + str(path))
    return path.read_bytes()


def checked_bytes(path, expected):
    data = regular_bytes(path)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("NekoPort: source file checksum changed: " + str(path))
    return data


def source_digest(root, *, allow_git=False):
    root = real_directory(root)
    lines = []
    def walk(directory):
        with os.scandir(directory) as entries:
            for entry in entries:
                path = Path(entry.path)
                relative = path.relative_to(root)
                if relative.as_posix() == ".git" and allow_git:
                    if path.is_symlink() or not path.is_dir():
                        raise ValueError("NekoPort: .git must be a real directory")
                    continue
                mode = path.lstat().st_mode
                if stat.S_ISLNK(mode):
                    raise ValueError("NekoPort: libyuv symlink forbidden: " + str(relative))
                if entry.name in (".git", ".gitmodules"):
                    raise ValueError("NekoPort: libyuv git metadata/submodule forbidden")
                if stat.S_ISDIR(mode):
                    walk(path)
                elif stat.S_ISREG(mode):
                    raw = b"./" + os.fsencode(relative.as_posix())
                    escaped = raw.replace(b"\\", b"\\\\").replace(b"\n", b"\\n")
                    prefix = b"\\" if escaped != raw else b""
                    lines.append(prefix + hashlib.sha256(regular_bytes(path)).hexdigest().encode("ascii")
                                 + b"  " + escaped + b"\n")
                else:
                    raise ValueError("NekoPort: libyuv special file forbidden: " + str(relative))
    walk(root)
    return hashlib.sha256(b"".join(sorted(lines))).hexdigest(), len(lines)


def validate_source(root, *, allow_git=False):
    root = real_directory(root)
    if source_digest(root, allow_git=allow_git) != (EXPECTED_SOURCE, 187):
        raise ValueError("NekoPort: complete libyuv source checksum/count changed")
    checked_bytes(root / "LICENSE", EXPECTED_LICENSE)


if __name__ == "__main__":
    validate_source(Path(sys.argv[1]))
'''

# No imported prebuilt-library branch, FetchContent, git invocation, URL, or
# download fallback survives. Verification runs on EVERY CMake configure.
SUPPLIED_LOCAL_MODULE = '''# NekoPort: modified LOCAL module; only the verified supplied source is accepted.
find_program(NEKOPORT_LIBYUV_PYTHON NAMES python3 REQUIRED)
execute_process(
    COMMAND "${NEKOPORT_LIBYUV_PYTHON}" -c [==[
''' + SOURCE_VALIDATION_PYTHON + ''']==] "${AVIF_SOURCE_DIR}/ext/libyuv"
    RESULT_VARIABLE NEKOPORT_LIBYUV_SOURCE_STATUS
)
if(NOT NEKOPORT_LIBYUV_SOURCE_STATUS STREQUAL "0")
    message(FATAL_ERROR "NekoPort: pinned complete libyuv source verification failed")
endif()

# Preserve upstream JPEG isolation, target properties and include interface.
set(JPEG_FOUND_ORIG ${JPEG_FOUND})
unset(JPEG_FOUND CACHE)
set(CMAKE_DISABLE_FIND_PACKAGE_JPEG TRUE)
# Match the original avif_fetchcontent_makeavailable_cmake function's scope.
function(nekoport_add_supplied_libyuv)
    set(BUILD_SHARED_LIBS OFF)
    set(BUILD_TESTING OFF)
    add_subdirectory("${AVIF_SOURCE_DIR}/ext/libyuv" "${CMAKE_CURRENT_BINARY_DIR}/ext/libyuv" EXCLUDE_FROM_ALL)
endfunction()
nekoport_add_supplied_libyuv()
set(JPEG_FOUND ${JPEG_FOUND_ORIG})
unset(JPEG_FOUND_ORIG CACHE)
set(CMAKE_DISABLE_FIND_PACKAGE_JPEG FALSE)
set_target_properties(yuv PROPERTIES AVIF_LOCAL ON POSITION_INDEPENDENT_CODE ON FOLDER "ext/libyuv")
add_library(yuv::yuv ALIAS yuv)
set(LIBYUV_INCLUDE_DIR "${AVIF_SOURCE_DIR}/ext/libyuv/include")
target_include_directories(yuv INTERFACE ${LIBYUV_INCLUDE_DIR})
set(libyuv_FOUND ON)

set(LIBYUV_VERSION_H "${LIBYUV_INCLUDE_DIR}/libyuv/version.h")
file(READ "${LIBYUV_VERSION_H}" LIBYUV_VERSION_H_CONTENTS)
string(REGEX MATCH "#define LIBYUV_VERSION ([0-9]+)" _ ${LIBYUV_VERSION_H_CONTENTS})
set(LIBYUV_VERSION ${CMAKE_MATCH_1})
if(NOT LIBYUV_VERSION OR LIBYUV_VERSION LESS 1755)
    message(FATAL_ERROR "NekoPort: supplied libyuv must enable the existing libavif fast paths")
endif()
'''


def _sha(data):
    return hashlib.sha256(data).hexdigest()


# Runtime source acquisition lives explicitly inside the host recipe, not in
# the Python variant's apply path. A private existing cache is refused; nothing
# is recursively deleted, overwritten or silently reused after interruption.
HOST_HOOK_PYTHON = SOURCE_VALIDATION_PYTHON.replace(
    'if __name__ == "__main__":\n    validate_source(Path(sys.argv[1]))\n', ""
) + '\n' + '''import json
import shutil
import subprocess

URL = ''' + repr(LIBYUV_URL) + '''
ORIGINAL_MODULE = ''' + repr(ORIGINAL_LOCAL_MODULE.encode()) + '''
SUPPLIED_MODULE = ''' + repr(SUPPLIED_LOCAL_MODULE.encode()) + '''
MAIN_SHA256 = ''' + repr(LIBAVIF_MAIN_SHA256) + '''
LICENSE_SHA256 = ''' + repr(LIBAVIF_LICENSE_SHA256) + '''
MODULE_RELATIVE = "cmake/Modules/LocalLibyuv.cmake"


def validate_git(root):
    real_directory(root / ".git")
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(root), *args],
            stderr=subprocess.STDOUT).decode("ascii").strip()
    if git("rev-parse", "--verify", "HEAD") != EXPECTED_COMMIT:
        raise ValueError("NekoPort: libyuv HEAD changed")
    if git("rev-parse", "--verify", "HEAD^{tree}") != EXPECTED_TREE:
        raise ValueError("NekoPort: libyuv git tree changed")
    if any(line.startswith("160000 ") for line in git("ls-tree", "-r", "HEAD").splitlines()):
        raise ValueError("NekoPort: libyuv submodule forbidden")
    validate_source(root, allow_git=True)


def guard(mode, source, cache):
    if mode not in ("supply", "check"):
        raise ValueError("NekoPort: unknown libyuv guard mode")
    source, cache = real_directory(source), real_directory(cache)
    real_directory(source / "ext")
    module = source / MODULE_RELATIVE
    real_directory(module.parent)
    checked_bytes(source / "CMakeLists.txt", MAIN_SHA256)
    checked_bytes(source / "LICENSE", LICENSE_SHA256)
    destination = source / "ext/libyuv"
    if mode == "check":
        if regular_bytes(module) != SUPPLIED_MODULE:
            raise ValueError("NekoPort: supplied LocalLibyuv.cmake changed")
        validate_source(destination)
        return
    if destination.exists() or destination.is_symlink():
        raise ValueError("NekoPort: refusing existing ext/libyuv, including prebuilt archives")
    if regular_bytes(module) != ORIGINAL_MODULE:
        raise ValueError("NekoPort: pinned original LocalLibyuv.cmake context changed")
    private = cache / ("nekoport-libyuv-" + EXPECTED_COMMIT)
    # Exclusive mkdir refuses stale cache, links, regular files and partial runs.
    private.mkdir()
    repository = private / "git-source"
    subprocess.run(["git", "clone", "--no-checkout", "--depth", "1", URL, str(repository)], check=True)
    subprocess.run(["git", "-C", str(repository), "fetch", "--depth", "1", "origin", EXPECTED_COMMIT], check=True)
    subprocess.run(["git", "-C", str(repository), "checkout", "--detach", EXPECTED_COMMIT], check=True)
    validate_git(repository)
    offer = private / "source-offer" / "libyuv"
    offer.parent.mkdir()
    shutil.copytree(repository, offer, ignore=shutil.ignore_patterns(".git"))
    validate_source(offer)
    # Full source and license, not a warm git cache or just the compiled subset.
    provenance = {"url": URL, "commit": EXPECTED_COMMIT, "gitTree": EXPECTED_TREE,
                  "sourceSha256": EXPECTED_SOURCE, "regularFiles": 187,
                  "knownSymlinks": {}, "submodules": [],
                  "licenseSha256": EXPECTED_LICENSE, "sourceOfferComplete": False,
                  "sourceOfferPackaged": False, "deviceTested": False}
    with (private / "source-offer" / "provenance.json").open("x", encoding="utf-8") as stream:
        json.dump(provenance, stream, sort_keys=True, indent=2)
        stream.write("\\n")
    # Recheck every input and refuse a newly appeared destination before copying.
    validate_git(repository)
    real_directory(source / "ext")
    if destination.exists() or destination.is_symlink():
        raise ValueError("NekoPort: ext/libyuv appeared during fetch")
    if regular_bytes(module) != ORIGINAL_MODULE:
        raise ValueError("NekoPort: LocalLibyuv.cmake changed during fetch")
    shutil.copytree(offer, destination)
    validate_source(destination)
    module.write_bytes(SUPPLIED_MODULE)
    guard("check", source, cache)


if __name__ == "__main__":
    guard(*sys.argv[1:])
'''

RECIPE_HOOK = (
    '\n# NekoPort: host-only acquisition; CMake has no download/prebuilt fallback.\n'
    'nekoport_libyuv_source_guard() {\n'
    '\tpython3 - "$1" "$TERMUX_PKG_SRCDIR" "$TERMUX_PKG_CACHEDIR" '
    "<<'NEKOPORT_LIBYUV_SOURCE_PY' || termux_error_exit \"NekoPort: fixed libyuv source guard failed\"\n"
    + HOST_HOOK_PYTHON + 'NEKOPORT_LIBYUV_SOURCE_PY\n}\n\n'
    'termux_step_post_get_source() {\n\tnekoport_libyuv_source_guard supply\n}\n\n'
    'termux_step_pre_configure() {\n\tnekoport_libyuv_source_guard check\n}\n'
)


def expected_post_php_files():
    """Generate exact post-PHP libavif tree using the authoritative transform.

    The other recipes' inert patch placeholders never enter the selected tree.
    libavif at this pin has no patches; any unexpected file fails the tree lock.
    """
    originals = dict(php_variant.PINNED_FILES)
    for name, patches in php_variant.UNCHANGED_PATCHES.items():
        for patch in patches:
            originals["packages/" + name + "/" + patch] = ""
    after, _ = php_variant.transform(originals)
    return {p: t for p, t in after.items() if p.startswith("packages/libavif/")}


def transform(files):
    """Pure exact complete-tree transform; repeat application is an error."""
    expected = expected_post_php_files()
    if not isinstance(files, Mapping) or set(files) != set(expected):
        raise ValueError("post-PHP libavif recipe manifest changed")
    if any(not isinstance(t, str) for t in files.values()) or dict(files) != expected:
        raise ValueError("post-PHP libavif recipe tree changed or variant already applied")
    if _sha(ORIGINAL_LOCAL_MODULE.encode()) != LOCAL_MODULE_SHA256:
        raise ValueError("embedded original LocalLibyuv.cmake checksum changed")
    after = dict(files)
    after[RECIPE] += RECIPE_HOOK
    return after


def _read_recipe(root):
    files = {}
    for directory in (root, root / "packages", root / "packages/libavif"):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("libavif recipe must be a real directory: " + str(directory))
    for path in sorted((root / "packages/libavif").rglob("*")):
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise ValueError("libavif recipe symlink forbidden: " + str(path))
        if stat.S_ISREG(mode):
            files[path.relative_to(root).as_posix()] = path.read_bytes().decode("utf-8")
        elif not stat.S_ISDIR(mode):
            raise ValueError("libavif recipe special file forbidden: " + str(path))
    return files


def apply_variant(checkout):
    """Preflight/recheck an idle disposable checkout, change only libavif build.sh.

    Caller must verify commit/pristine provenance before applying PHP and this
    variant. This is not a transaction against concurrent writers/I/O failures.
    No source acquisition, shell execution, native compilation or offer bundling
    happens here. Original recipe patch files are never removed or rewritten.
    """
    root = Path(checkout).absolute()
    for component in (root, *root.parents):
        if component.is_symlink():
            raise ValueError("checkout ancestor symlink forbidden: " + str(component))
    root = root.resolve(strict=True)
    before = _read_recipe(root)
    after = transform(before)
    source = {
        "url": LIBYUV_URL, "commit": LIBYUV_COMMIT, "gitTree": LIBYUV_TREE,
        "sourceSha256": LIBYUV_SOURCE_SHA256,
        "sourceSha256Algorithm": "SHA256 of LC_ALL=C sorted GNU sha256sum lines for ./ regular files excluding root .git",
        "regularFileCount": 187, "knownSymlinks": {}, "submodules": [],
        "licenseFiles": ["LICENSE"], "licenseSha256": LIBYUV_LICENSE_SHA256,
        "privateCacheDirectory": "nekoport-libyuv-" + LIBYUV_COMMIT,
        "completeSourceSnapshot": "source-offer/libyuv",
        "sourceOfferComplete": False, "sourceOfferPackaged": False,
    }
    evidence = {
        "variantId": VARIANT_ID, "termuxCommitRequired": TERMUX_COMMIT,
        "prerequisiteVariant": php_variant.VARIANT_ID,
        "verification": "candidate", "deviceTested": False,
        "nativeBuildPerformed": False, "legalApproval": False,
        "sourceOfferComplete": False, "sourceOfferPackaged": False,
        "sourceDependencyAllowlistChanged": False, "targetRepositoryGuardChanged": False,
        "changedFiles": [RECIPE], "deletedSubpackages": [],
        "files": {p: {"beforeSha256": _sha(before[p].encode()),
                      "afterSha256": _sha(after[p].encode())} for p in sorted(before)},
        "sourceRecipes": {"libavif": {
            "beforeSha256": php_variant._recipe_digest(before, "libavif"),
            "afterSha256": php_variant._recipe_digest(after, "libavif")}},
        "sourceEvidence": {"libyuv": source, "libavif": {
            "version": "1.4.2", "archiveSha256": LIBAVIF_SOURCE_SHA256,
            "archiveBytes": 14665927, "mainCmakeSha256": LIBAVIF_MAIN_SHA256,
            "licenseSha256": LIBAVIF_LICENSE_SHA256,
            "localModuleBeforeSha256": LOCAL_MODULE_SHA256,
            "localModuleAfterSha256": _sha(SUPPLIED_LOCAL_MODULE.encode())}},
        "reviewNotes": [
            "Keep AVIF_LIBYUV=LOCAL and every existing system codec; no hidden fallback download or imported .a.",
            "Every supply requires a fresh private cache; clone/fetch fixed commit and verify HEAD/tree/regular bytes/license plus no links/submodules.",
            "Full source without .git and unchanged LICENSE retained in cachedir/source-offer; final distribution archive and source-offer integration are NOT complete.",
            "CMake verifies all 187 regular files again and compiles yuv from source in binarydir, not ext/libyuv/build.",
            "Candidate recipe guard only: no native build, ELF/device test, legal approval or integration into prepare/bundle/workflow.",
        ],
    }
    # Summary digest is reproducible but is not a completed source offer.
    evidence["sourceEvidenceSha256"] = _sha(json.dumps(
        evidence["sourceEvidence"], sort_keys=True, separators=(",", ":")).encode())
    if _read_recipe(root) != before:
        raise ValueError("libavif recipe changed during variant preflight")
    (root / RECIPE).write_bytes(after[RECIPE].encode())
    return evidence
