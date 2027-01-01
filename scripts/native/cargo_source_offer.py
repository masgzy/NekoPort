#!/usr/bin/env python3
"""Offline, host-only collector for the fixed rav1e 0.8.1 Cargo.lock.

Requires Python 3.11+ (stdlib tomllib); never runs Cargo, shells, target code,
or network requests. A prior ``cargo fetch --locked`` must already have cached
EVERY registry package in this lock, not just one target's selected graph.
All cache/source inputs are preflighted before the new output is created.
Original .crate bytes, rather than just license excerpts, are retained.

``registryArchivesComplete`` means ONLY that this fixed lock's registry archives
are present; ``sourceOfferComplete`` stays false. This is not a complete
PHP/source-toolchain offer, a statement that all these packages link into any
target, or legal/license compatibility review.
The pinned rav1e release archive and local workspace sources, recipes, host
tools and any separately required relinking materials remain separate duties.
"""

import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tarfile
import zlib

try:
    import tomllib
except ImportError:  # Import remains possible on the framework's Python 3.10.
    tomllib = None


RAV1E_LOCK_SHA256 = "861482385bdef579e207bb371937dd49cb9ff47d9406c40660b760fa672d0589"
_PINNED_SHA256 = {
    "Cargo.lock": RAV1E_LOCK_SHA256,
    "Cargo.toml": "1ebf698989fc1817e6c61f4293dea634cf5823f48c6bfccb615248257819a565",
    "LICENSE": "2dd0a109751e939dec3f80ddcfbc1ba91553f18c574399e85c159632182a2c0a",
    "PATENTS": "7b14a70c194b19dbd0625e7eac839a63200f67484521ce5e8d8244b127e8907a",
}
REGISTRY_SOURCE = "registry+https://github.com/rust-lang/crates.io-index"
_LOCAL_PACKAGES = {("rav1e", "0.8.1"), ("ivf", "0.1.4")}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?\Z"
)
_CHECKSUM = re.compile(r"[0-9a-f]{64}\Z")
_CACHE_NAME = re.compile(r"index\.crates\.io-[0-9a-f]{16}\Z")
_NOTICE = re.compile(r"(?:licen[cs]e|copying|notice|copyright)(?:$|[^a-z])", re.I)
_TEST_DIRS = {"test", "tests", "testing", "testdata", "test_data", "fixtures"}

# Bounded even for corrupt/hostile gzip, tar, TOML, and cache directories.
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_TOTAL = 512 * 1024 * 1024
MAX_TAR_BYTES = 256 * 1024 * 1024
MAX_TAR_TOTAL = 4 * 1024 * 1024 * 1024
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_TOML_BYTES = 2 * 1024 * 1024
MAX_MEMBERS = 50000
MAX_PACKAGES = 2048
MAX_CACHE_DIRS = 32
MAX_CACHE_ENTRIES = 100000
MAX_PATH_BYTES = 4096


class CargoSourceOfferError(ValueError):
    """A fail-closed input, pin, archive, or output validation failure."""


def _fail(message):
    raise CargoSourceOfferError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _toml(data, label):
    if tomllib is None:
        _fail("Python 3.11+ with stdlib tomllib is required; no fallback parser")
    if len(data) > MAX_TOML_BYTES:
        _fail(label + ": TOML size limit exceeded")
    try:
        return tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise CargoSourceOfferError(label + ": invalid UTF-8 TOML") from exc


def _component(value):
    return (bool(value) and value not in (".", "..")
            and not any(c in value for c in "/\\:")
            and not any(ord(c) < 32 or ord(c) == 127 for c in value))


def _absolute(path):
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw or "\\" in raw or "\x00" in raw:
        _fail("unsafe filesystem path")
    if any(part == ".." for part in raw.split("/")):
        _fail("unsafe filesystem parent traversal")
    result = Path(os.path.abspath(raw))
    if any(not _component(part) for part in result.parts[1:]):
        _fail("unsafe filesystem component")
    return result


def _directory(path):
    """Check every ancestor without resolving away symlinks."""
    path = _absolute(path)
    for parent in (*reversed(path.parents), path):
        try:
            mode = parent.lstat().st_mode
        except OSError as exc:
            raise CargoSourceOfferError("missing/unreadable directory: " + str(parent)) from exc
        if not stat.S_ISDIR(mode):
            _fail("expected non-symlink directory: " + str(parent))
    return path


def _regular_bytes(path, limit):
    path = _absolute(path)
    _directory(path.parent)
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            _fail("non-regular/symlink file or size limit: " + str(path))
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (not stat.S_ISREG(opened.st_mode)
                    or (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino)
                    or opened.st_size > limit):
                _fail("file changed/non-regular at open: " + str(path))
            data = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
        if (len(data) > limit or len(data) != opened.st_size
                or (opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns)
                != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            _fail("file changed or size limit exceeded: " + str(path))
        return data
    except OSError as exc:
        raise CargoSourceOfferError("missing/unreadable regular file: " + str(path)) from exc


def _parse_lock(data):
    """Pins are internal, never supplied/learned from a caller or cache."""
    if _sha(data) != _PINNED_SHA256["Cargo.lock"]:
        _fail("fixed rav1e Cargo.lock checksum drift")
    lock = _toml(data, "Cargo.lock")
    if set(lock) != {"version", "package"} or type(lock.get("version")) is not int or lock["version"] != 4:
        _fail("unsupported fixed lock structure/version")
    packages = lock["package"]
    if not isinstance(packages, list) or not 1 <= len(packages) <= MAX_PACKAGES:
        _fail("lock package count limit/structure")
    seen, local, registry = set(), set(), []
    for package in packages:
        if not isinstance(package, dict) or set(package) - {"name", "version", "source", "checksum", "dependencies"}:
            _fail("unsupported lock package fields")
        name, version = package.get("name"), package.get("version")
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            _fail("unsafe lock package name")
        if not isinstance(version, str) or not _VERSION.fullmatch(version):
            _fail("unsafe lock package version")
        key = (name, version)
        if key in seen:
            _fail("duplicate lock package: " + name + " " + version)
        seen.add(key)
        deps = package.get("dependencies", [])
        if not isinstance(deps, list) or not all(isinstance(dep, str) and dep for dep in deps):
            _fail("invalid lock dependencies")
        if "source" not in package:
            if key not in _LOCAL_PACKAGES or "checksum" in package:
                _fail("unexpected local/source-less package")
            local.add(key)
            continue
        if package["source"] != REGISTRY_SOURCE:
            _fail("git/unknown registry source is not supported")
        checksum = package.get("checksum")
        if not isinstance(checksum, str) or not _CHECKSUM.fullmatch(checksum):
            _fail("missing/invalid locked registry checksum")
        registry.append({"name": name, "version": version, "checksum": checksum})
    if local != _LOCAL_PACKAGES or not registry:
        _fail("fixed rav1e workspace/local package set mismatch")
    return sorted(registry, key=lambda item: (item["name"], item["version"]))


def _source_files(source_dir):
    source = _directory(source_dir)
    files = {}
    for name, expected in _PINNED_SHA256.items():
        data = _regular_bytes(source / name, MAX_SOURCE_BYTES)
        if _sha(data) != expected:
            _fail("fixed rav1e source checksum drift: " + name)
        files[name] = data
    package = _toml(files["Cargo.toml"], "rav1e Cargo.toml").get("package")
    if not isinstance(package, dict) or (package.get("name"), package.get("version")) != ("rav1e", "0.8.1"):
        _fail("fixed rav1e package identity mismatch")
    return files


def _entries(directory, limit):
    result = []
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if len(result) >= limit:
                    _fail("cache directory entry limit exceeded")
                if not _component(entry.name):
                    _fail("unsafe cache entry name")
                result.append((entry.name, entry.stat(follow_symlinks=False).st_mode))
    except OSError as exc:
        raise CargoSourceOfferError("unreadable cache directory: " + str(directory)) from exc
    return sorted(result)


def _cache_archives(cargo_home, packages):
    cache = _directory(_directory(cargo_home) / "registry" / "cache")
    expected = {item["name"] + "-" + item["version"] + ".crate" for item in packages}
    candidates = {name: [] for name in expected}
    selected_dirs = 0
    for name, mode in _entries(cache, MAX_CACHE_DIRS):
        if not stat.S_ISDIR(mode):
            _fail("non-directory/symlink registry cache entry")
        if not name.startswith("index.crates.io-"):
            continue  # Never use an alternate registry's cached archives.
        if not _CACHE_NAME.fullmatch(name):
            _fail("unsafe/nonstandard crates.io cache directory")
        selected_dirs += 1
        for filename, filemode in _entries(cache / name, MAX_CACHE_ENTRIES):
            if not stat.S_ISREG(filemode):
                _fail("symlink/special/directory entry in crates.io archive cache")
            if filename in candidates:
                candidates[filename].append(cache / name / filename)
    if not selected_dirs:
        _fail("no index.crates.io-* cache directory; offline collection requires prior fetch")
    for filename, paths in candidates.items():
        if len(paths) != 1:
            _fail("missing or ambiguous cached archive: " + filename)
    return {name: paths[0] for name, paths in candidates.items()}


def _archive_parts(raw, directory=False):
    if not isinstance(raw, str) or len(raw.encode("utf-8", "surrogatepass")) > MAX_PATH_BYTES:
        _fail("archive path length limit")
    if directory and raw.endswith("/"):
        raw = raw[:-1]
    parts = raw.split("/")
    if not parts or any(not _component(part) for part in parts):
        _fail("unsafe archive/license-file path")
    return parts


def _inspect_crate(data, package):
    root = package["name"] + "-" + package["version"]
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
            unpacked = stream.read(MAX_TAR_BYTES + 1)
        if len(unpacked) > MAX_TAR_BYTES:
            _fail("crate decompression size limit exceeded: " + root)
        files, paths = {}, set()
        with tarfile.open(fileobj=io.BytesIO(unpacked), mode="r:") as archive:
            for count, member in enumerate(archive, 1):
                if count > MAX_MEMBERS:
                    _fail("crate member count limit exceeded")
                if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE) or member.sparse is not None:
                    _fail("crate symlink/hardlink/sparse/special member")
                parts = _archive_parts(member.name, member.isdir())
                normalized = "/".join(parts)
                if parts[0] != root or (len(parts) == 1 and not member.isdir()):
                    _fail("crate member outside exact name-version root")
                if normalized in paths:
                    _fail("duplicate archive member: " + normalized)
                paths.add(normalized)
                if member.size < 0 or member.size > MAX_MEMBER_BYTES:
                    _fail("crate member size limit exceeded")
                if member.isdir():
                    if member.size != 0:
                        _fail("nonempty archive directory")
                else:
                    if member.offset_data + member.size > len(unpacked):
                        _fail("truncated archive member")
                    files[normalized] = (member.offset_data, member.size)
            end = archive.offset
        # Reject hidden concatenated tar members/trailers, not just the first
        # archive prefix tarfile happens to expose. Standard zero padding only.
        if not paths or len(unpacked) - end < 1024 or any(unpacked[end:]):
            _fail("missing tar terminator or nonzero hidden archive trailer")
        for path in paths:
            ancestors = path.split("/")[:-1]
            for index in range(1, len(ancestors) + 1):
                if "/".join(ancestors[:index]) in files:
                    _fail("archive file/directory ancestor conflict")
        cargo_path = root + "/Cargo.toml"
        if cargo_path not in files:
            _fail("crate missing Cargo.toml")
        offset, size = files[cargo_path]
        cargo = _toml(unpacked[offset:offset + size], root + "/Cargo.toml").get("package")
        if not isinstance(cargo, dict) or (cargo.get("name"), cargo.get("version")) != (package["name"], package["version"]):
            _fail("crate Cargo.toml identity differs from lock")
        expression = cargo.get("license")
        license_file = cargo.get("license-file")
        if "license" in cargo and (not isinstance(expression, str) or not expression.strip()):
            _fail("invalid package.license metadata")
        if "license-file" in cargo and (not isinstance(license_file, str) or not license_file.strip()):
            _fail("invalid package.license-file metadata")
        if expression is None and license_file is None:
            _fail("missing license metadata: " + root)
        declared = None
        if license_file is not None:
            declared = root + "/" + "/".join(_archive_parts(license_file))
            if declared not in files or files[declared][1] == 0:
                _fail("declared license-file missing/empty/not regular: " + root)
        notices = []
        for path, (offset, size) in sorted(files.items()):
            parts = path.split("/")[1:]
            non_test = not any(part.lower() in _TEST_DIRS for part in parts[:-1])
            if path == declared or (non_test and _NOTICE.match(parts[-1])):
                notices.append({"path": path, "sha256": _sha(unpacked[offset:offset + size]), "size": size})
        metadata = {
            "licenseExpression": expression,
            "licenseFile": license_file,
            "noticeFiles": notices,
            "noticeFilesPresent": bool(notices),
            "licenseExpressionPresent": expression is not None,
            "licenseMetadataStatus": ("expression-and-notices" if expression is not None and notices else
                                      "expression-without-notices" if expression is not None else
                                      "license-file-without-expression"),
            "legalCompatibilityReviewed": False,
        }
        return metadata, len(unpacked)
    except (OSError, EOFError, tarfile.TarError, zlib.error) as exc:
        raise CargoSourceOfferError("invalid gzip/tar crate: " + root) from exc


def collect(source_dir, cargo_home, output_dir):
    """Validate fixed inputs, then exclusively create a complete archive copy.

    No caller-provided pins/checksum manifests/registry configuration are read.
    The output parent must exist and all its ancestors must be real directories.
    Archive bytes are retained in bounded memory during preflight, so later
    cache mutation cannot change the bytes copied into the offer. Concurrent
    hostile replacement of ancestor directories is outside this local API's
    threat model; use private/stable input and output-parent directories.
    """
    if tomllib is None:
        _fail("Python 3.11+ with stdlib tomllib is required; no fallback parser")
    output = _absolute(output_dir)
    _directory(output.parent)
    if os.path.lexists(output):
        _fail("output must be entirely new: " + str(output))
    source_files = _source_files(source_dir)
    packages = _parse_lock(source_files["Cargo.lock"])
    cached = _cache_archives(cargo_home, packages)
    archives, records = [], []
    compressed_total = unpacked_total = 0
    for package in packages:
        filename = package["name"] + "-" + package["version"] + ".crate"
        data = _regular_bytes(cached[filename], MAX_ARCHIVE_BYTES)
        compressed_total += len(data)
        if compressed_total > MAX_ARCHIVE_TOTAL:
            _fail("total compressed archive size limit exceeded")
        if _sha(data) != package["checksum"]:
            _fail("locked crate checksum mismatch: " + filename)
        metadata, unpacked_size = _inspect_crate(data, package)
        unpacked_total += unpacked_size
        if unpacked_total > MAX_TAR_TOTAL:
            _fail("total decompressed archive size limit exceeded")
        record = {
            **package,
            "source": REGISTRY_SOURCE,
            "sourceUrl": "https://crates.io/api/v1/crates/" + package["name"] + "/" + package["version"] + "/download",
            "archive": "crates/" + filename,
            "size": len(data),
            **metadata,
        }
        archives.append((filename, data))
        records.append(record)
    manifest = {
        "schemaVersion": 1,
        "profile": "rav1e-0.8.1-fixed-cargo-lock-source-archives-v1",
        "lockSha256": _PINNED_SHA256["Cargo.lock"],
        "selection": "all-registry-packages-in-fixed-lock-host-build-test-target-superset",
        "sourceOfferComplete": False,
        "registryArchivesComplete": True,
        "sourceOfferCompleteScope": "only all registry .crate archives in the fixed rav1e Cargo.lock",
        "crateArchivePolicy": "original gzip/tar bytes; stdlib tarfile PAX/GNU path metadata accepted; effective members must be safe regular files/directories; no extraction",
        "allPackagesLinkedIntoTarget": False,
        "phpSourceOfferComplete": False,
        "allSourceHostToolchain": False,
        "legalCompatibilityReviewed": False,
        "rav1eReleaseSourceArchiveIncluded": False,
        "localWorkspacePackages": [{"name": name, "version": version, "included": False}
                                   for name, version in sorted(_LOCAL_PACKAGES)],
        "sourceFiles": [{"path": name, "sha256": _sha(data), "size": len(data)}
                        for name, data in sorted(source_files.items())],
        "registryArchiveCount": len(records),
        "registryArchiveBytes": compressed_total,
        "crates": records,
        "limitations": [
            "No Cargo, shell, network, build, or target code was executed.",
            "Lock superset includes host/build/test/optional/other-target packages; not an observed link graph.",
            "Notices are actual non-test license/copying/notice/copyright basenames plus declared license-file.",
            "A license expression without a discovered notice is recorded, not legally certified.",
            "Full rav1e release/workspace sources, recipes, host tools and relinking materials are separate obligations.",
        ],
    }
    # Serialize before creating anything; all input validation has finished.
    manifest_bytes = (json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")
    try:
        output.mkdir(mode=0o755)  # Never parents=True or exist_ok=True.
        (output / "crates").mkdir(mode=0o755)
        for name, data in (*source_files.items(), *(("crates/" + name, data) for name, data in archives)):
            with (output / name).open("xb") as stream:
                stream.write(data)
        with (output / "manifest.json").open("xb") as stream:
            stream.write(manifest_bytes)
    except OSError as exc:
        # Never remove or reuse a partial output. Its missing/unfinished manifest
        # is not success, and a subsequent call must use another fresh path.
        raise CargoSourceOfferError("output write failed; do not treat partial output as complete: " + str(output)) from exc
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", "--source-dir", dest="source", required=True)
    parser.add_argument("--cargo-home", required=True)
    parser.add_argument("--output", "--output-dir", dest="output", required=True)
    args = parser.parse_args(argv)
    try:
        manifest = collect(args.source, args.cargo_home, args.output)
    except CargoSourceOfferError as exc:
        parser.exit(2, "cargo source offer: " + str(exc) + "\n")
    print("Collected " + str(manifest["registryArchiveCount"]) + " locked registry archives; scope is rav1e lock only.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
