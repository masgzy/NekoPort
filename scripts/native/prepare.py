#!/usr/bin/env python3
"""Prepare a disposable, pinned Termux checkout. Never build or publish here."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import util_linux_variant
import php_prepare
import php_profile

SHA = re.compile(r"[0-9a-f]{64}\Z")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")


def fail(message):
    raise ValueError(message)


def replace_once(text, old, new):
    if text.count(old) != 1:
        fail("pinned upstream context changed: " + old)
    return text.replace(old, new, 1)


def patch_ca_store(text):
    # Keep the hashed-certificate directory after the Java subpackage is split
    # and upstream deletes empty directories. Do not change the PEM trust store.
    return replace_once(text, '\tmkdir -p $CERTDIR\n',
                        '\tmkdir -p "$CERTDIR/certs"\n'
                        '\t: > "$CERTDIR/certs/.nekoport-empty-store"\n')


def patch_properties(text, application_id):
    text = replace_once(text, 'TERMUX_APP__PACKAGE_NAME="com.termux"',
                        'TERMUX_APP__PACKAGE_NAME="' + application_id + '"')
    return replace_once(text, 'TERMUX__ROOTFS_SUBDIR="files"', 'TERMUX__ROOTFS_SUBDIR="files/runtime"')


def patch_dependency_guard(text):
    text = replace_once(text, "termux_step_get_dependencies() {\n",
                        'termux_step_get_dependencies() {\n'
                        '\t[[ "$TERMUX_INSTALL_DEPS" == "false" ]] || termux_error_exit "NekoPort: prebuilt target dependencies forbidden"\n')
    return text + '''\n# NekoPort source-only guard: do not fetch/extract any target package archive.
termux_download_repo_file() { termux_error_exit "NekoPort: target repository access forbidden"; }
termux_get_repo_files() { termux_error_exit "NekoPort: target repository access forbidden"; }
termux_download_deb_pac() { termux_error_exit "NekoPort: prebuilt target dependency forbidden"; }
'''


def digest_tree(directory):
    """Hash paths and bytes of the audited recipe, including local sources/patches."""
    h = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            fail("recipe symlink not supported")
        if path.is_file():
            data = path.read_bytes()
            h.update(path.relative_to(directory).as_posix().encode() + b"\0")
            h.update(str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()


def validate_recipe_pin(text, component):
    # Compare literal pinned assignments, never source/evaluate an untrusted shell.
    version = component.get("recipeVersion", component["upstreamVersion"])
    revision = component.get("recipeRevision", 1)
    if type(revision) is not int or revision < 0:
        fail("invalid recipe revision")
    expected_package = version + ("-" + str(revision) if revision else "")
    if component["packageVersion"] != expected_package:
        fail("recipe/package version mismatch")
    for key, expected in [("TERMUX_PKG_VERSION", '"' + version + '"'),
                          ("TERMUX_PKG_SHA256", component["sourceSha256"])]:
        matches = [line for line in text.splitlines() if line.startswith(key + "=")]
        if matches != [key + "=" + expected]:
            fail("source/version pin mismatch")
    revisions = [line for line in text.splitlines() if line.startswith("TERMUX_PKG_REVISION=")]
    if revisions != ["TERMUX_PKG_REVISION=" + str(revision)] and not (revision == 0 and not revisions):
        fail("recipe revision pin mismatch")


def prepare(checkout, recipes, application_id, arch, image_digest, output, component_name="lighttpd"):
    if component_name not in {"lighttpd", "nginx", "pure-ftpd", "apache2", "php-fpm"}:
        fail("unsupported component")
    if application_id not in recipes["applicationIds"]:
        fail("unsupported applicationId")
    if arch not in recipes["architectures"] or not DIGEST.fullmatch(image_digest):
        fail("unsupported architecture or non-pinned builder digest")
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if actual != recipes["termuxCommit"]:
        fail("Termux checkout commit mismatch")
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=checkout):
        fail("Termux tracked tree must be pristine")
    source_root = "php" if component_name == "php-fpm" else component_name
    recipe = checkout / "packages" / source_root / "build.sh"
    text = recipe.read_text()
    component = recipes["components"][component_name]
    validate_recipe_pin(text, component)
    recipe_sha = digest_tree(recipe.parent)
    source_variants = {}
    profile_evidence = None
    if component_name == "php-fpm":
        if (component.get("sourceRoot") != php_profile.SOURCE_ROOT or
                component.get("sourceRoots") != list(php_profile.SOURCE_ROOTS) or
                component.get("runtimeRoots") != list(php_profile.RUNTIME_ROOTS) or
                component["packageVersion"] != php_profile.PACKAGE_VERSION or
                recipes["termuxCommit"] != php_profile.TERMUX_COMMIT or
                recipes["toolchainRuntimeExceptions"] != {
                    name: dict(pin) for name, pin in php_profile.TOOLCHAIN_RUNTIME_EXCEPTIONS.items()}):
            fail("fixed PHP source/runtime profile mismatch")
        profile_evidence = php_prepare.prepare_profile(checkout, arch)
        source_variants = profile_evidence["sourceVariants"]
    if component_name == "apache2":
        # libuuid is selected without its util-linux parent binary package.
        # Its own source-derived notices must survive the subpackage split.
        source_variants["util-linux"] = util_linux_variant.apply_variant(checkout)
    env = dict(os.environ, TERMUX_ARCH=arch, TERMUX_ON_DEVICE_BUILD="false")
    if profile_evidence is not None:
        names = set(profile_evidence["sourceNames"])
        order = "".join("# source root: " + root + "\n" + text
                        for root, text in profile_evidence["buildOrders"].items())
    else:
        order = subprocess.check_output(
            ["python3", "scripts/buildorder.py", "packages/" + component_name, "packages", "root-packages", "x11-packages"],
            cwd=checkout, env=env, text=True)
        names = {component_name}
        for line in order.splitlines():
            fields = line.split()
            if len(fields) != 2 or not fields[1].startswith("packages/"):
                fail("unsupported source dependency: " + line)
            names.add(fields[0])
    # Audit boundary: adding a recipe requires reviewing its complete source path.
    audited = {"libcrypt", "openssl", "openssl3", "zlib", "ca-certificates", component_name}
    if component_name in {"lighttpd", "nginx", "apache2"}:
        audited |= {"libandroid-glob", "pcre2"}
    if component_name == "lighttpd":
        audited |= {"libandroid-spawn", "libbz2", "libc++"}
    if component_name == "apache2":
        audited |= {"apr", "apr-util", "util-linux", "libandroid-posix-semaphore", "libandroid-support",
                    "libexpat", "libiconv", "libnghttp2", "libcap-ng", "ncurses", "readline"}
    if component_name == "php-fpm":
        audited = php_profile.AUDITED_SOURCES
    unsupported = names - audited
    if unsupported:
        fail("unreviewed source dependency: " + ", ".join(sorted(unsupported)))
    # Only this explicitly recorded target runtime may be supplied by the NDK.
    ndk_recipe = (checkout / "packages/libc++/build.sh").read_text()
    if 'TERMUX_PKG_VERSION=30' not in ndk_recipe.splitlines() or (
            'TERMUX_PKG_SHA256=' + recipes["toolchainRuntimeExceptions"]["libc++"]["sha256"]
            not in ndk_recipe.splitlines()):
        fail("NDK libc++ exception pin changed")
    props = checkout / "scripts/properties.sh"
    props.write_text(patch_properties(props.read_text(), application_id))
    dependencies = checkout / "scripts/build/termux_step_get_dependencies.sh"
    # These overrides are sourced after the original downloader definitions. Both
    # normal repo installation and the circular-dependency fallback fail closed.
    dependencies.write_text(patch_dependency_guard(dependencies.read_text()))
    ca_recipe = checkout / "packages/ca-certificates/build.sh"
    ca_recipe.write_text(patch_ca_store(ca_recipe.read_text()))
    prefix = "/data/data/" + application_id + "/files/runtime/usr"
    provenance = {
        "schemaVersion": 1, "termuxCommit": actual, "applicationId": application_id,
        "arch": arch, "prefix": prefix, "recipeSha256": recipe_sha, "component": component_name,
        "builderImage": recipes["builderImage"] + "@" + image_digest,
        "sourcePackages": sorted(names - {"libc++"}),
        "toolchainRuntimeExceptions": recipes["toolchainRuntimeExceptions"],
        "targetRepositoryPackagesAllowed": False,
        "verification": "candidate", "deviceTested": False,
        "reproducibilityClaim": False,
        "source": component,
        "upstreamUrl": "https://github.com/termux/termux-packages/tree/" + actual,
        "patchedFilesSha256": {str(p.relative_to(checkout)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [props, dependencies, ca_recipe]},
    }
    if component_name == "apache2":
        provenance["sourceVariants"] = source_variants
        provenance["auxiliaryRecipeFiles"] = ["x11-packages/" + name + "/build.sh"
                                              for name in ["kitty", "alacritty", "foot"]]
    if profile_evidence is not None:
        for key in ("sourceRoots", "runtimeRoots", "profile", "originalSourceRecipeSha256",
                    "sourceVariants", "auxiliaryRecipeFiles", "auxiliaryRecipeSha256", "buildOrders"):
            provenance[key] = profile_evidence[key]
        provenance["sourceRoot"] = php_profile.SOURCE_ROOT
        # Explicitly incomplete until complete extra-source/crate archives and
        # dependency notices have their own final packaging verification.
        provenance["sourceOfferComplete"] = False
    source_names = names | set(recipes["toolchainRuntimeExceptions"])
    provenance["sourceRecipeSha256"] = {name: digest_tree(checkout / "packages" / name)
                                       for name in sorted(source_names)}
    provenance["auxiliaryRecipeSha256"] = {name: hashlib.sha256((checkout / name).read_bytes()).hexdigest()
                                          for name in provenance.get("auxiliaryRecipeFiles", [])}
    # Read properties from the right file (not the dependency script).
    provenance["toolchainProperties"] = {line.split("=", 1)[0]: line for line in props.read_text().splitlines()
        if any(key in line for key in ["TERMUX_NDK_VERSION_NUM:=", "TERMUX_NDK_REVISION:=", "TERMUX_HOST_LLVM_MAJOR_VERSION:="])}
    output.mkdir(parents=True, exist_ok=True)
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    (output / "buildorder.txt").write_text(order)
    (output / "SOURCE-OFFER.txt").write_text(
        "Candidate only. Exact Termux recipes/local sources/patches are included in source-recipes.tar.gz.\n"
        "Complete upstream build system: " + provenance["upstreamUrl"] + "\n"
        "Each recipe records its upstream source URL, SHA256 and license.\n"
        "No device verification or reproducible-build guarantee.\n")
    return provenance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--recipes", type=Path, required=True)
    parser.add_argument("--application-id", required=True)
    parser.add_argument("--arch", required=True)
    parser.add_argument("--builder-digest", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--component", choices=["lighttpd", "nginx", "pure-ftpd", "apache2", "php-fpm"], default="lighttpd")
    args = parser.parse_args()
    prepare(args.checkout.resolve(), json.loads(args.recipes.read_text()), args.application_id,
            args.arch, args.builder_digest, args.output, args.component)


if __name__ == "__main__":
    main()
