#!/usr/bin/env python3
"""Produce unsigned candidate native bundles from this build's .deb closure only."""
import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile

import php_payload
import php_prepared
import php_profile

ARCHES = {"aarch64": 183, "arm": 40, "x86_64": 62, "i686": 3}
APP_IDS = {"io.github.masgzy.nekoport", "io.github.masgzy.nekoport.ci"}
EXECUTABLES = {"lighttpd": {"bin/lighttpd"}, "nginx": {"bin/nginx"},
               "pure-ftpd": {"bin/pure-ftpd", "bin/pure-pw"}, "apache2": {"bin/httpd"},
               "php-fpm": php_profile.COMMAND_PATHS}
APACHE_MODULES = {"mpm_worker", "authz_core", "authz_host", "unixd", "log_config", "mime", "dir", "autoindex",
                  "headers", "setenvif", "filter", "reqtimeout", "proxy", "proxy_fcgi", "rewrite"}
NAME = re.compile(r"[a-z0-9][a-z0-9+.-]*\Z")
MAX_FILE = 128 * 1024 * 1024
MAX_TOTAL = 1024 * 1024 * 1024
MAX_FILES = 50000


def fail(message):
    raise ValueError(message)


def safe_path(value, dot=False):
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        fail("unsafe archive path")
    if value.startswith("./"):
        value = value[2:]
    if dot and value in ("", "."):
        return ""
    if value.startswith("/") or any(p in ("", ".", "..") for p in value.split("/")):
        fail("unsafe archive path: " + value)
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        fail("control character in path")
    return value


def ar_members(blob):
    if not blob.startswith(b"!<arch>\n"):
        fail("not a Debian ar archive")
    pos, members = 8, {}
    while pos < len(blob):
        header = blob[pos:pos + 60]
        if len(header) != 60 or header[58:] != b"`\n":
            fail("malformed ar header")
        name = header[:16].decode("ascii").strip().removesuffix("/")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in members:
            fail("unsupported/duplicate ar member")
        try:
            size = int(header[48:58])
        except ValueError:
            fail("invalid ar size")
        pos += 60
        if size < 0 or size > MAX_TOTAL or pos + size > len(blob):
            fail("invalid ar member size")
        members[name] = blob[pos:pos + size]
        pos += size + size % 2
    if pos != len(blob) or members.get("debian-binary") != b"2.0\n":
        fail("invalid Debian format")
    return members


def control_fields(data):
    fields = {}
    key = None
    for line in data.decode("utf-8").splitlines():
        if not line:
            continue
        if line[0].isspace():
            if key is None:
                fail("bad control continuation")
            fields[key] += " " + line.strip()
        else:
            key, sep, value = line.partition(":")
            if not sep or key in fields:
                fail("bad/duplicate control field")
            fields[key] = value.strip()
    for key in ("Package", "Version", "Architecture"):
        if not fields.get(key):
            fail("missing control " + key)
    if not NAME.fullmatch(fields["Package"]):
        fail("invalid package name")
    if not re.fullmatch(r"[0-9A-Za-z.+:~_-]+", fields["Version"]):
        fail("invalid package version")
    return fields


def parse_dependencies(value):
    if not value.strip():
        return []
    groups = []
    for group in value.split(","):
        alternatives = []
        for part in group.split("|"):
            match = re.fullmatch(r"\s*([a-z0-9][a-z0-9+.-]*)(?:\s*\((<<|<=|=|>=|>>)\s*([0-9A-Za-z.+:~_-]+)\))?\s*", part)
            if not match:
                fail("unsupported dependency syntax: " + part)
            alternatives.append(match.groups())
        groups.append(alternatives)
    return groups


@dataclass
class Entry:
    kind: str
    data: bytes = b""
    link: str = ""


@dataclass
class Package:
    name: str
    version: str
    arch: str
    dependencies: list
    entries: dict
    deb_sha256: str


def read_deb(path):
    if path.stat().st_size > MAX_TOTAL:
        fail("deb too large")
    data = path.read_bytes()
    members = ar_members(data)
    controls = [n for n in members if n.startswith("control.tar.")]
    payloads = [n for n in members if n.startswith("data.tar.")]
    if len(controls) != 1 or len(payloads) != 1:
        fail("ambiguous Debian members")
    with tarfile.open(fileobj=io.BytesIO(members[controls[0]]), mode="r:*") as archive:
        found = []
        for entry in archive:
            name = safe_path(entry.name, dot=True)
            if name == "control":
                if not entry.isfile() or entry.size > 1024 * 1024:
                    fail("invalid control file")
                found.append(archive.extractfile(entry).read())
        if len(found) != 1:
            fail("missing/duplicate Debian control")
    fields = control_fields(found[0])
    entries, total = {}, 0
    with tarfile.open(fileobj=io.BytesIO(members[payloads[0]]), mode="r:*") as archive:
        for entry in archive:
            name = safe_path(entry.name, dot=True)
            if not name and entry.isdir():
                continue
            if name in entries or len(entries) >= MAX_FILES:
                fail("duplicate/too many payload entries")
            if entry.isdir():
                entries[name] = Entry("dir")
            elif entry.isfile():
                total += entry.size
                if entry.size > MAX_FILE or total > MAX_TOTAL:
                    fail("oversize payload")
                entries[name] = Entry("file", archive.extractfile(entry).read())
            elif entry.issym() or entry.islnk():
                if len(entry.linkname) > 4096:
                    fail("oversize link")
                entries[name] = Entry("sym" if entry.issym() else "hard", link=entry.linkname)
            else:
                fail("special payload entry forbidden: " + name)
    dependencies = parse_dependencies(fields.get("Pre-Depends", "")) + parse_dependencies(fields.get("Depends", ""))
    return Package(fields["Package"], fields["Version"], fields["Architecture"],
                   dependencies, entries, hashlib.sha256(data).hexdigest())


def version_matches(actual, op, expected):
    if op is None:
        return True
    result = subprocess.run(["dpkg", "--compare-versions", actual, op, expected], check=False)
    if result.returncode not in (0, 1):
        fail("dpkg version comparison failed")
    return result.returncode == 0


def dependency_closure(packages, root, arch):
    # A fixed profile may have multiple runtime package roots, while the release
    # still declares one component. All roots share the same strict DFS.
    if not isinstance(root, (str, tuple, list)):
        fail("invalid dependency roots")
    roots = [root] if isinstance(root, str) else list(root)
    if not roots or any(not isinstance(n, str) or not NAME.fullmatch(n) for n in roots) or len(set(roots)) != len(roots):
        fail("invalid dependency roots")
    result, visiting = [], set()

    def visit(name):
        if name in visiting:
            fail("dependency cycle: " + name)
        if name in result:
            return
        package = packages.get(name)
        if package is None or package.arch not in (arch, "all"):
            fail("missing/wrong-architecture dependency: " + name)
        visiting.add(name)
        for alternatives in package.dependencies:
            selected = next((candidate for candidate, op, version in alternatives
                             if candidate in packages and packages[candidate].arch in (arch, "all")
                             and version_matches(packages[candidate].version, op, version)), None)
            if selected is None:
                fail("unsatisfied dependency for " + name + ": " + repr(alternatives))
            visit(selected)
        visiting.remove(name)
        result.append(name)

    for name in roots:
        visit(name)
    return result


def link_target(path, entry, baked):
    target = entry.link
    if not target or "\\" in target or any(ord(c) < 32 for c in target):
        fail("invalid symlink target")
    if entry.kind == "hard":
        resolved = safe_path(target)
    else:
        parts = [] if target.startswith("/") else path.split("/")[:-1]
        for part in target.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if not parts:
                    fail("link escapes root")
                parts.pop()
            else:
                parts.append(part)
        resolved = safe_path("/".join(parts))
    if not resolved.startswith(baked + "/"):
        fail("link escapes baked prefix")
    return resolved


def license_path(relative):
    # Ordinary runtime documentation (e.g. PHP's INI templates) must never
    # satisfy the independently-owned per-package notice requirement.
    return (relative.startswith("share/LICENSES/") or
            (relative.startswith("share/doc/") and
             re.search(r"(?:copyright|licen[cs]e|copying|notice)", PurePosixPath(relative).name, re.I) is not None))


def runtime_path(relative, component="lighttpd"):
    # Deliberate runtime allowlist, not a copy of the installed build prefix.
    return (relative in EXECUTABLES.get(component, set()) or
            (component == "php-fpm" and php_payload.runtime_path(relative)) or
            (component == "pure-ftpd" and relative == "etc/pure-ftpd.conf") or
            (relative.startswith("lib/") and re.search(r"\.so(?:\.[0-9]+)*$", relative) is not None) or
            (component in {"lighttpd", "nginx", "apache2"} and relative.startswith("etc/" + component + "/")) or
            (component == "nginx" and relative.startswith("share/nginx/html/")) or
            (component == "apache2" and re.fullmatch(r"libexec/apache2/mod_[a-zA-Z0-9_]+\.so", relative) is not None) or
            (component == "apache2" and any(relative.startswith("share/apache2/" + path + "/")
                                            for path in ["icons", "error", "default-site/htdocs"])) or
            relative in {"etc/tls/cert.pem", "etc/tls/openssl.cnf", "etc/tls-3/cert.pem", "etc/tls-3/openssl.cnf",
                         "etc/tls/certs/.nekoport-empty-store"} or
            license_path(relative))


def collect_runtime(packages, closure, prefix, licenses, component="lighttpd"):
    if component not in EXECUTABLES:
        fail("unsupported component")
    baked = prefix.removeprefix("/")
    all_entries, owner, files_by_package = {}, {}, {n: [] for n in closure}
    for name in closure:
        for path, entry in packages[name].entries.items():
            if entry.kind == "dir" and (path == baked or baked.startswith(path + "/")):
                continue
            if not path.startswith(baked + "/"):
                fail("payload outside exact baked prefix: " + path)
            if path in all_entries:
                if all_entries[path] != entry:
                    fail("cross-package payload conflict: " + path)
            else:
                all_entries[path], owner[path] = entry, name
    used_licenses = {}

    def resolve(path, seen=None, allow_directory=False):
        seen = set() if seen is None else seen
        if path in seen or len(seen) > 40:
            fail("symlink cycle")
        seen.add(path)
        entry = all_entries.get(path)
        if entry is None:
            if any(p.startswith(path + "/") for p in all_entries):
                if allow_directory:
                    return None
                fail("runtime file resolves to implicit directory")
            # Upstream's install_license creates relative links to these pinned,
            # checked-in license texts rather than depending on termux-licenses.
            relative = path.removeprefix(baked + "/share/LICENSES/")
            if path.startswith(baked + "/share/LICENSES/") and re.fullmatch(r"[A-Za-z0-9 ._+-]+\.txt", relative):
                source = licenses / relative
                if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_FILE:
                    fail("missing pinned license text: " + relative)
                data = source.read_bytes()
                used_licenses[relative] = hashlib.sha256(data).hexdigest()
                return data
            fail("dangling payload link: " + path)
        if entry.kind in ("sym", "hard"):
            return resolve(link_target(path, entry, baked), seen, allow_directory)
        if entry.kind == "dir" and allow_directory:
            return None
        if entry.kind != "file":
            fail("runtime link points to directory")
        return entry.data

    output = {}
    # Validate all links in the selected dependency packages, not only the
    # runtime allowlist. Existing empty directories are valid; missing targets
    # are not. Never add a non-dependency package to hide a dangling link.
    for path, entry in all_entries.items():
        if entry.kind in ("sym", "hard"):
            resolve(path, allow_directory=True)
    for path in sorted(all_entries):
        relative = path[len(baked) + 1:]
        if all_entries[path].kind == "dir" or not runtime_path(relative, component):
            continue
        data = resolve(path, allow_directory=True)
        if data is None:
            # Directory aliases are omitted only if empty. Materialize matching
            # regular descendants at their alias paths without writing links.
            target = path
            while all_entries.get(target, Entry("dir")).kind in ("sym", "hard"):
                target = link_target(target, all_entries[target], baked)
            for child in sorted(all_entries):
                if not child.startswith(target + "/") or all_entries[child].kind == "dir":
                    continue
                alias = relative + child[len(target):]
                if runtime_path(alias, component):
                    child_data = resolve(child)
                    if alias in output and output[alias] != child_data:
                        fail("directory link content conflict")
                    output[alias] = child_data
                    files_by_package[owner[path]].append(alias)
            continue
        output[relative] = data
        files_by_package[owner[path]].append(relative)
    for relative, data in output.items():
        if b"/data/data/com.termux/" in data or b"/data/user/0/com.termux/" in data:
            fail("default Termux prefix leaked: " + relative)
    for executable in sorted(EXECUTABLES[component]):
        if executable not in output:
            fail("missing " + executable.removeprefix("bin/") + " executable")
    if component == "apache2":
        required = {"libexec/apache2/mod_" + name + ".so" for name in APACHE_MODULES}
        required.add("etc/apache2/mime.types")
        if required - set(output):
            fail("missing Apache runtime data/module: " + ", ".join(sorted(required - set(output))))
        if any(PurePosixPath(name).name.startswith("libdummy-") for name in output):
            fail("link-time dummy library in runtime")
    for name in closure:
        if not any(license_path(p) for p in files_by_package[name]):
            fail("no license material for package " + name)
    return output, files_by_package, used_licenses


def check_elf(data, arch):
    header_size = 64 if arch in ("aarch64", "x86_64") else 52
    if len(data) < header_size or data[:4] != b"\x7fELF" or data[5] != 1 or data[6] != 1:
        fail("runtime binary is truncated or not little-endian ELF version 1")
    if (int.from_bytes(data[18:20], "little") != ARCHES[arch] or
            data[4] != (2 if arch in ("aarch64", "x86_64") else 1)):
        fail("ELF architecture mismatch")


def write_tar(path, files, executable_paths=()):
    if set(executable_paths) - set(files):
        fail("executable is missing from archive")
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as zipped:
            with tarfile.open(fileobj=zipped, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                directories = set()
                for name in files:
                    safe_path(name)
                    parent = PurePosixPath(name).parent
                    while str(parent) != ".":
                        directories.add(str(parent))
                        parent = parent.parent
                for name in sorted(directories):
                    if name in files:
                        fail("archive file/directory path conflict: " + name)
                    entry = tarfile.TarInfo(name)
                    entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                    archive.addfile(entry)
                for name, data in sorted(files.items()):
                    entry = tarfile.TarInfo(name)
                    entry.size, entry.mode = len(data), 0o755 if name in executable_paths else 0o644
                    try:
                        archive.addfile(entry, io.BytesIO(data))
                    except ValueError as error:
                        fail("USTAR cannot represent path (no PAX/GNU fallback): " + name + ": " + str(error))


def build_bundle(debs, checkout, recipes, provenance, output, now=None):
    component = provenance.get("component", "lighttpd")
    if component not in EXECUTABLES:
        fail("unsupported component")
    app_id, arch = provenance["applicationId"], provenance["arch"]
    if app_id not in APP_IDS or arch not in ARCHES:
        fail("unsupported target")
    prefix = "/data/data/" + app_id + "/files/runtime/usr"
    if provenance["prefix"] != prefix or provenance["termuxCommit"] != recipes["termuxCommit"]:
        fail("prefix/commit mismatch")
    if not re.fullmatch(r"[0-9a-f]{64}", provenance["recipeSha256"]):
        fail("invalid recipe digest")
    if component == "php-fpm":
        php_prepared.validate_prepared_profile(checkout, provenance)
    packages = {}
    for path in sorted(debs.glob("*.deb")):
        package = read_deb(path)
        if package.name in packages:
            fail("duplicate package artifact: " + package.name)
        packages[package.name] = package
    roots = php_profile.RUNTIME_ROOTS if component == "php-fpm" else component
    closure = dependency_closure(packages, roots, arch)
    expected = recipes["components"][component]
    if packages[component].version != expected["packageVersion"]:
        fail("root package version mismatch")
    source_names = set(provenance["sourcePackages"]) | set(provenance["toolchainRuntimeExceptions"])
    if component == "php-fpm":
        php_profile.validate_profile_metadata(provenance.get("profile"))
        php_profile.validate_source_names(source_names)
        if provenance["toolchainRuntimeExceptions"] != {
                name: dict(pin) for name, pin in php_profile.TOOLCHAIN_RUNTIME_EXCEPTIONS.items()}:
            fail("PHP toolchain runtime exception mismatch")
        php_profile.validate_target_records({name: {
            "source": php_profile.TARGET_PINS[name]["source"] if name in php_profile.TARGET_PINS else "",
            "version": packages[name].version, "architecture": packages[name].arch,
        } for name in closure}, arch=arch)
    target_packages = expected.get("targetPackages")
    allowed = (set(php_profile.TARGET_PINS) if component == "php-fpm" else
               set(target_packages) if target_packages is not None else source_names)
    if set(closure) - allowed:
        fail("unreviewed target package in closure")
    if target_packages is not None:
        for name in closure:
            pin = target_packages[name]
            if pin["source"] not in source_names or packages[name].version != pin["version"]:
                fail("target source/version mapping mismatch: " + name)
    payload, package_files, license_sources = collect_runtime(packages, closure, prefix,
        checkout / "packages/termux-licenses/LICENSES", component)
    for relative, data in payload.items():
        if relative.startswith("bin/") or relative.startswith("lib/") or relative.startswith("libexec/apache2/"):
            check_elf(data, arch)
    if component == "php-fpm":
        php_payload.validate_payload(payload, package_files, arch, check_elf)
    components = {component: expected["packageVersion"]}
    artifact_version = expected.get("artifactVersion", expected["packageVersion"])
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]*", artifact_version) or ".." in artifact_version:
        fail("unsafe artifact version slug")
    release_id = component + "-" + artifact_version + "-" + app_id + "-" + arch + "-" + provenance["recipeSha256"][:16]
    manifest = {
        "schemaVersion": 1, "releaseId": release_id, "applicationId": app_id,
        "arch": arch, "prefix": prefix, "termuxCommit": recipes["termuxCommit"],
        "recipeSha256": provenance["recipeSha256"], "components": components,
        "packages": {name: {"version": packages[name].version,
            "depends": [" | ".join(dep + (" (" + op + " " + version + ")" if op else "")
                                  for dep, op, version in group) for group in packages[name].dependencies],
            "files": package_files[name]} for name in closure},
    }
    unpacked_bytes = sum(map(len, payload.values()))
    files = {"prefix/" + k: v for k, v in payload.items()}
    files["bundle.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    if sum(map(len, files.values())) > MAX_TOTAL:
        fail("runtime bundle exceeds limit")
    output.mkdir(parents=True, exist_ok=True)
    filename = release_id + ".tar.gz"
    archive = output / filename
    write_tar(archive, files, {"prefix/" + name for name in EXECUTABLES[component]})
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        fail("timestamp must be timezone-aware")
    instant = lambda dt: dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    tag = "runtime-" + component + "-" + artifact_version + "-" + recipes["termuxCommit"][:12]
    release = {
        "id": release_id, "component": component, "branch": expected["branch"],
        "upstreamVersion": expected["upstreamVersion"], "packageVersion": expected["packageVersion"],
        "applicationId": app_id, "arch": arch, "minSdk": recipes["minSdk"], "prefix": prefix,
        "termuxCommit": recipes["termuxCommit"], "recipeSha256": provenance["recipeSha256"],
        "supportStatus": expected["supportStatus"], "supportCheckedAt": expected["supportCheckedAt"],
        "supportUntil": expected["supportUntil"], "verification": "candidate", "verifiedAt": None,
        "archiveUrl": "https://github.com/masgzy/NekoPort/releases/download/" + tag + "/" + filename,
        "archiveSha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "archiveBytes": archive.stat().st_size, "unpackedBytes": unpacked_bytes,
        "components": components,
    }
    catalog = {"schemaVersion": 1, "revision": recipes["revision"], "generatedAt": instant(now),
               "expiresAt": instant(now + timedelta(days=7)), "releases": [release]}
    (output / "catalog-fragment.json").write_text(json.dumps(catalog, indent=2) + "\n")
    (output / "bundle.json").write_bytes(files["bundle.json"])
    provenance = dict(provenance, verification="candidate", deviceTested=False,
        debArtifacts={name: {"version": packages[name].version, "sha256": packages[name].deb_sha256}
                      for name in closure}, pinnedLicenseSources=license_sources,
        archiveSha256=release["archiveSha256"], archiveBytes=release["archiveBytes"],
        unpackedBytes=release["unpackedBytes"])
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    source_files = {}
    for name in sorted(source_names):
        if not NAME.fullmatch(name):
            fail("unsafe source recipe name")
        recipe_dir = checkout / "packages" / name
        if recipe_dir.is_symlink() or not recipe_dir.is_dir() or not (recipe_dir / "build.sh").is_file():
            fail("missing source recipe directory: " + name)
        recipe_digest = hashlib.sha256()
        for path in sorted(recipe_dir.rglob("*")):
            if path.is_symlink():
                fail("source asset symlink forbidden")
            if path.is_file():
                relative = path.relative_to(recipe_dir).as_posix()
                data = path.read_bytes()
                recipe_digest.update(relative.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
                source_files["recipes/" + name + "/" + relative] = data
        if "sourceRecipeSha256" in provenance and recipe_digest.hexdigest() != provenance["sourceRecipeSha256"].get(name):
            fail("source recipe changed after preparation: " + name)
    for relative in provenance.get("auxiliaryRecipeFiles", []):
        if relative not in {"x11-packages/" + name + "/build.sh" for name in ["kitty", "alacritty", "foot"]}:
            fail("unreviewed auxiliary recipe")
        path = checkout / relative
        if path.is_symlink() or not path.is_file():
            fail("missing auxiliary recipe")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != provenance["auxiliaryRecipeSha256"][relative]:
            fail("auxiliary recipe changed")
        source_files["auxiliary/" + relative] = data
    if component == "php-fpm":
        # The reachable-source solver and source-only identity/download guards
        # differ from upstream; a URL to the original build system is not a copy
        # of those changes. They were independently authenticated before output.
        for relative in php_prepared.SCRIPTS:
            source_files["framework/" + relative] = (checkout / relative).read_bytes()
    for name in license_sources:
        source_files["licenses/" + name] = (checkout / "packages/termux-licenses/LICENSES" / name).read_bytes()
    source_files["SOURCE-OFFER.txt"] = (
        "Unsigned candidate, not device verified. Recipes include local sources, patches, upstream URLs and checksums.\n"
        "Termux build system/source: https://github.com/termux/termux-packages/tree/" + recipes["termuxCommit"] + "\n" +
        component + " upstream source: " + expected["sourceUrl"] + "\n"
        "NDK libc++ is a toolchain-supplied exception, not source-built here. See provenance.json.\n"
        "Licenses are package-specific; build infrastructure is Apache-2.0.\n").encode()
    write_tar(output / "source-recipes.tar.gz", source_files)
    return catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debs", type=Path, required=True)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--recipes", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build_bundle(args.debs, args.checkout, json.loads(args.recipes.read_text()),
                 json.loads(args.provenance.read_text()), args.output)


if __name__ == "__main__":
    main()
