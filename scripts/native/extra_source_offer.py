#!/usr/bin/env python3
"""Offline collector for three fixed *extra* source inputs (Python 3.11).

This standalone file imports no project modules, runs no tools, and downloads
nothing. collect(kind, source, output) fully reads/validates twice before the
first mkdir/write, then exclusively creates output/source and its separate
source-manifest.json. Tree symlinks are not copied: only SELinux's one pinned
link is materialized from already validated regular-file bytes.

Use idle, trusted input/output parent directories. This is NOT a transaction
against concurrent writers, mount replacement, crashes, or I/O failures: after
exclusive output creation a failure may leave a partial directory; it is never
silently reused, rolled back, or overwritten. No completed source offer, legal
approval, native build, full dependency closure, or 61-source claim is made.
"""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys


TERMUX_COMMIT = "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645"
SELINUX_COMMIT = "1cbcdf624c248c66cd6153311d3e681ba1f9ff2a"
SELINUX_TREE = "b900913a09b6c9832c62daf414b87b747e06620d"
SELINUX_SOURCE_SHA256 = "92160197f10825c045d6e78d1832486ff1c16f9991cad76770ed29c7478d6553"
LIBYUV_COMMIT = "644251f252a84bf8ce91ff0aca86a9b16b069ab8"
LIBYUV_TREE = "ba22b636166dc16532fcc9d5a9524117432d1782"
LIBYUV_SOURCE_SHA256 = "fc9a724091f84a899199fd48350bf387bf740969e41adde823a6233a24da2765"
LIBYUV_LICENSE_SHA256 = "2b2cc1180c7e6988328ad2033b04b80117419db9c4c584918bbb3cfec7e9364f"
RAV1E_SOURCE_SHA256 = "06d1523955fb6ed9cf9992eace772121067cca7e8926988a1ee16492febbe01e"
RAV1E_LOCK_SHA256 = "861482385bdef579e207bb371937dd49cb9ff47d9406c40660b760fa672d0589"
RAV1E_LICENSE_SHA256 = "2dd0a109751e939dec3f80ddcfbc1ba91553f18c574399e85c159632182a2c0a"
RAV1E_PATENTS_SHA256 = "7b14a70c194b19dbd0625e7eac839a63200f67484521ce5e8d8244b127e8907a"
TREE_DIGEST_ALGORITHM = (
    "SHA256 of LC_ALL=C sorted complete GNU sha256sum lines for ./ regular "
    "paths; root .git and symlinks excluded; GNU backslash/newline escaping"
)
# Internal fixed policy, not a caller-supplied pin API. Tests may patch it for
# small synthetic fixtures; production copies retain these literal constants.
_PINS = {
    "selinux": {
        "url": "https://android.googlesource.com/platform/external/selinux",
        "commit": SELINUX_COMMIT, "gitTree": SELINUX_TREE,
        "sourceSha256": SELINUX_SOURCE_SHA256, "regularFileCount": 1906,
        "knownSymlinks": {"python/audit2allow/audit2why": "audit2allow"},
        "fileSha256": {}, "allowRootGit": True,
        # The fixed local upstream evidence contains no .gitmodules.
        "gitmodulesAllowed": False,
        "sourceSha256Algorithm": TREE_DIGEST_ALGORITHM,
    },
    "libyuv": {
        "url": "https://chromium.googlesource.com/libyuv/libyuv",
        "commit": LIBYUV_COMMIT, "gitTree": LIBYUV_TREE,
        "sourceSha256": LIBYUV_SOURCE_SHA256, "regularFileCount": 187,
        "knownSymlinks": {}, "fileSha256": {"LICENSE": LIBYUV_LICENSE_SHA256},
        "allowRootGit": False, "gitmodulesAllowed": False,
        "sourceSha256Algorithm": TREE_DIGEST_ALGORITHM,
    },
    "rav1e": {
        "url": "https://github.com/xiph/rav1e/archive/refs/tags/v0.8.1.tar.gz",
        "version": "0.8.1", "sourceSha256": RAV1E_SOURCE_SHA256,
        "archiveBytes": 3040879, "archiveName": "rav1e-0.8.1.tar.gz",
        "sourceSha256Algorithm": "SHA256 of original unmodified archive bytes",
        "archiveMemberEvidenceSha256": {
            "Cargo.lock": RAV1E_LOCK_SHA256, "LICENSE": RAV1E_LICENSE_SHA256,
            "PATENTS": RAV1E_PATENTS_SHA256,
        },
    },
}
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_ENTRIES = 10000
MAX_DEPTH = 64
MAX_PATH_BYTES = 4096


class ValidationError(ValueError):
    """An input, fixed pin, or output precondition did not match."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _absolute(path):
    raw = Path(path)
    if ".." in raw.parts:
        raise ValidationError("parent traversal components are forbidden")
    return raw.absolute()


def _open_directory(path):
    """Open each absolute ancestor with NOFOLLOW; return fd and identity chain."""
    path = _absolute(path)
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    identities = [_identity(os.fstat(fd))]
    try:
        for component in path.parts[1:]:
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=fd)
            os.close(fd)
            fd = child
            identities.append(_identity(os.fstat(fd)))
        return fd, tuple(identities)
    except BaseException:
        os.close(fd)
        raise


def _identity(info):
    # Directory mtimes are deliberately excluded: unrelated parent children
    # are not source bytes. Descriptor identity still catches replacement.
    return info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode)


def _file_identity(info):
    return (_identity(info), info.st_size, info.st_mode,
            info.st_mtime_ns, info.st_ctime_ns)


def _regular_bytes(directory_fd, name, expected_stat):
    if not stat.S_ISREG(expected_stat.st_mode):
        raise ValidationError("expected a real regular source file")
    if expected_stat.st_size > MAX_FILE_BYTES:
        raise ValidationError("source file byte cap exceeded")
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                 dir_fd=directory_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or _file_identity(before) != _file_identity(expected_stat):
            raise ValidationError("source file changed while opening")
        pieces, size = [], 0
        while True:
            chunk = os.read(fd, min(1024 * 1024, MAX_FILE_BYTES + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise ValidationError("source file byte cap exceeded")
            pieces.append(chunk)
        if _file_identity(os.fstat(fd)) != _file_identity(before) or size != before.st_size:
            raise ValidationError("source file changed while reading")
        return b"".join(pieces)
    finally:
        os.close(fd)


def _safe_relative(relative):
    encoded = relative.encode("utf-8", "strict")
    parts = PurePosixPath(relative).parts
    if (not parts or relative.startswith("/") or any(p in (".", "..") for p in parts)
            or "\\" in relative or any(ord(c) < 32 or ord(c) == 127 for c in relative)
            or len(encoded) > MAX_PATH_BYTES or len(parts) > MAX_DEPTH):
        raise ValidationError("unsafe or oversized source-relative path")


def _tree_digest(files):
    """GNU sha256sum escapes and sorts ENTIRE emitted lines, not paths."""
    lines = []
    for relative, (data, _mode) in files.items():
        raw = b"./" + os.fsencode(relative)
        escaped = raw.replace(b"\\", b"\\\\").replace(b"\n", b"\\n")
        prefix = b"\\" if escaped != raw else b""
        lines.append(prefix + _sha(data).encode("ascii") + b"  " + escaped + b"\n")
    return _sha(b"".join(sorted(lines)))


def _read_tree(source, pin):
    root_fd, chain = _open_directory(source)
    files, links, directories, identities = {}, {}, [], {}
    total = 0
    entries_seen = 0
    root_git = False

    def walk(fd, prefix=""):
        nonlocal total, entries_seen, root_git
        names = []
        with os.scandir(fd) as entries:
            for entry in entries:
                entries_seen += 1
                if entries_seen > MAX_ENTRIES:
                    raise ValidationError("source entry cap exceeded")
                names.append(entry.name)
        for name in sorted(names):
            relative = prefix + name
            _safe_relative(relative)
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if name == ".git":
                if relative != ".git" or not pin["allowRootGit"] or not stat.S_ISDIR(info.st_mode):
                    raise ValidationError("unknown, nested, or non-directory .git forbidden")
                # Do not inspect or trust git's private contents or revision.
                root_git = True
                identities[relative] = _identity(info)
                continue
            if name == ".gitmodules":
                raise ValidationError("fixed source contains no .gitmodules")
            identities[relative] = _file_identity(info)
            if stat.S_ISDIR(info.st_mode):
                directories.append(relative)
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                dir_fd=fd)
                try:
                    if _identity(os.fstat(child)) != _identity(info):
                        raise ValidationError("source directory changed while opening")
                    walk(child, relative + "/")
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode):
                data = _regular_bytes(fd, name, info)
                total += len(data)
                if total > MAX_TOTAL_BYTES:
                    raise ValidationError("source total byte cap exceeded")
                if data.startswith((b"\x7fELF", b"!<arch>\n", b"!<thin>\n")):
                    raise ValidationError("ELF/ar source payload forbidden")
                files[relative] = (data, 0o755 if info.st_mode & 0o111 else 0o644)
            elif stat.S_ISLNK(info.st_mode):
                target = os.readlink(name, dir_fd=fd)
                if pin["knownSymlinks"].get(relative) != target:
                    raise ValidationError("unknown or retargeted source symlink")
                links[relative] = target
            else:
                raise ValidationError("source special file forbidden")
    try:
        walk(root_fd)
    finally:
        os.close(root_fd)
    if len(files) != pin["regularFileCount"] or _tree_digest(files) != pin["sourceSha256"]:
        raise ValidationError("complete source regular-file checksum/count changed")
    if links != pin["knownSymlinks"]:
        raise ValidationError("complete source symlink manifest changed")
    for relative, expected in pin["fileSha256"].items():
        if relative not in files or _sha(files[relative][0]) != expected:
            raise ValidationError("pinned source license/file changed")
    # Git does not track empty dirs. Reject additional unpinned empty structure.
    expected_dirs = set()
    for relative in files.keys() | links.keys():
        expected_dirs.update(str(p) for p in PurePosixPath(relative).parents if str(p) != ".")
    if set(directories) != expected_dirs:
        raise ValidationError("unexpected empty source directory")
    for relative, target in links.items():
        destination = str(PurePosixPath(relative).parent / target)
        if destination not in files or target.startswith("/") or ".." in PurePosixPath(target).parts:
            raise ValidationError("pinned symlink must name an original regular file")
    return {"files": files, "links": links, "directories": sorted(directories),
            "identities": identities, "ancestorIdentities": chain, "rootGitExcluded": root_git}


def _read_archive(source, pin):
    fd, chain = _open_directory(source.parent)
    try:
        info = os.stat(source.name, dir_fd=fd, follow_symlinks=False)
        data = _regular_bytes(fd, source.name, info)
    finally:
        os.close(fd)
    if len(data) != pin["archiveBytes"] or _sha(data) != pin["sourceSha256"]:
        raise ValidationError("original rav1e archive checksum/length changed")
    if len(data) > MAX_TOTAL_BYTES:
        raise ValidationError("source total byte cap exceeded")
    return {"files": {pin["archiveName"]: (data, 0o644)}, "links": {},
            "directories": [], "identities": {"archive": _file_identity(info)},
            "ancestorIdentities": chain, "rootGitExcluded": False}


def _output_parent(output):
    fd, identities = _open_directory(output.parent)
    try:
        try:
            os.stat(output.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return fd, identities
        raise ValidationError("output already exists (including dangling symlinks)")
    except BaseException:
        os.close(fd)
        raise


def _manifest(kind, pin, snapshot):
    records = []
    materialized = dict(snapshot["files"])
    for relative, (data, mode) in sorted(snapshot["files"].items()):
        records.append({"path": relative, "originalType": "regular", "sha256": _sha(data),
                        "size": len(data), "mode": format(mode, "04o")})
    for relative, target in sorted(snapshot["links"].items()):
        resolved = str(PurePosixPath(relative).parent / target)
        data, mode = snapshot["files"][resolved]
        materialized[relative] = (data, mode)
        records.append({"path": relative, "originalType": "symlink", "target": target,
                        "sha256": _sha(os.fsencode(target)),
                        "sha256Encoding": "original symlink target bytes",
                        "size": len(os.fsencode(target)), "mode": format(mode, "04o"),
                        "materializedFrom": resolved, "materializedSha256": _sha(data),
                        "materializedSize": len(data), "materializedType": "regular"})
    if sum(len(data) for data, _ in materialized.values()) > MAX_TOTAL_BYTES:
        raise ValidationError("materialized source total byte cap exceeded")
    if len(materialized) + len(snapshot["directories"]) > MAX_ENTRIES:
        raise ValidationError("materialized source entry cap exceeded")
    result = {
        "schemaVersion": 1, "kind": kind, "termuxCommitRequired": TERMUX_COMMIT,
        "pins": copy.deepcopy(pin), "sourceDirectory": "source",
        "sourceOfferComplete": False, "legalApproval": False,
        "dependencySourceClosureComplete": False, "nativeBuildPerformed": False,
        "concurrency": "Not transactional; use idle trusted directories; partial output may remain on failure.",
        "gitIdentityTrusted": False, "rootGitExcluded": snapshot["rootGitExcluded"],
        "archiveExtracted": False,
        "archiveMemberEvidenceIndependentlyChecked": False,
        "counts": {"originalRegularFiles": len(snapshot["files"]),
                   "originalSymlinks": len(snapshot["links"]),
                   "directories": len(snapshot["directories"]),
                   "materializedRegularFiles": len(materialized),
                   "originalRegularBytes": sum(len(d) for d, _ in snapshot["files"].values()),
                   "materializedBytes": sum(len(d) for d, _ in materialized.values())},
        "directories": [{"path": p, "mode": "0755"} for p in snapshot["directories"]],
        "files": sorted(records, key=lambda item: item["path"]),
    }
    return result, materialized


def _exclusive_file(directory_fd, relative, data, mode):
    """All output regular-file content is created with Python's xb mode."""
    parts = PurePosixPath(relative).parts
    fd = os.dup(directory_fd)
    try:
        for component in parts[:-1]:
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        def opener(name, flags):
            return os.open(name, flags | os.O_NOFOLLOW, mode, dir_fd=fd)
        with open(parts[-1], "xb", opener=opener) as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
    finally:
        os.close(fd)


def _exclusive_directory(directory_fd, relative):
    """Create a fresh directory without following any output ancestor link."""
    parts = PurePosixPath(relative).parts
    fd = os.dup(directory_fd)
    try:
        for component in parts[:-1]:
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        os.mkdir(parts[-1], 0o755, dir_fd=fd)
        child = os.open(parts[-1], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        try:
            os.fchmod(child, 0o755)
        finally:
            os.close(child)
    finally:
        os.close(fd)


def collect(kind, source, output):
    """Validate twice, exclusively create one output directory, return manifest.

    Parent must already exist, with no symlink ancestors. No writing happens on
    preflight failure. Existing output (any type) is always refused. No rollback
    is promised after first mkdir; concurrent modification is unsupported.
    """
    if not isinstance(kind, str) or kind not in _PINS:
        raise ValidationError("kind must be selinux, libyuv, or rav1e")
    source, output = _absolute(source), _absolute(output)
    if output == Path(output.anchor):
        raise ValidationError("filesystem root cannot be an output")
    if kind != "rav1e" and (output == source or source in output.parents):
        raise ValidationError("output must be separate from the input source tree")
    pin = copy.deepcopy(_PINS[kind])
    reader = _read_archive if kind == "rav1e" else _read_tree
    parent_fd, parent_identity = _output_parent(output)
    os.close(parent_fd)
    before = reader(source, pin)
    manifest, materialized = _manifest(kind, pin, before)
    manifest_bytes = (json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    if reader(source, pin) != before:
        raise ValidationError("source changed during complete preflight recheck")
    parent_fd, second_parent_identity = _output_parent(output)
    try:
        if second_parent_identity != parent_identity:
            raise ValidationError("output ancestors changed during preflight")
        # First mutation. mkdir is exclusive; never exist_ok, reuse, or cleanup.
        os.mkdir(output.name, 0o755, dir_fd=parent_fd)
        out_fd = os.open(output.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            os.fchmod(out_fd, 0o755)
            os.mkdir("source", 0o755, dir_fd=out_fd)
            source_fd = os.open("source", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=out_fd)
            try:
                os.fchmod(source_fd, 0o755)
                for relative in sorted(before["directories"], key=lambda p: (p.count("/"), p)):
                    _exclusive_directory(source_fd, relative)
                for relative, (data, mode) in sorted(materialized.items()):
                    _exclusive_file(source_fd, relative, data, mode)
            finally:
                os.close(source_fd)
            _exclusive_file(out_fd, "source-manifest.json", manifest_bytes, 0o644)
        finally:
            os.close(out_fd)
    finally:
        os.close(parent_fd)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", required=True, choices=tuple(_PINS))
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        collect(args.kind, args.source, args.output)
    except (OSError, ValueError, UnicodeError) as exc:
        print("extra-source collector refused: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
