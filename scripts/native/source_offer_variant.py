#!/usr/bin/env python3
"""Persist only the reviewed extra PHP sources outside ephemeral build caches.

Runs AFTER the exact support/libyuv transforms. This offline preparation step
adds self-contained host collectors to those three recipes; the generated hooks
copy checked sources to checkout/output before compilation. It is deliberately
not a complete 61-source offer, static-libsepol relinking kit, or legal approval.
No repository guard, source/target allowlist, runtime payload or CI is changed.
"""
import hashlib
from pathlib import Path
import stat

import libyuv_source_variant as libyuv
import support_source_variant as support


VARIANT_ID = "nekoport-extra-source-persistence-v1"
NAMES = ("libandroid-selinux", "librav1e", "libavif")
HELPER = "nekoport-extra-source-offer.py"
CARGO_HELPER = "nekoport-cargo-source-offer.py"
OUTPUT_NAMES = ("nekoport-source-selinux", "nekoport-source-rav1e",
                "nekoport-source-libyuv", "nekoport-source-rav1e-crates")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def expected_inputs():
    result = support.transform(support.PINNED_FILES)
    result.update(libyuv.transform(libyuv.expected_post_php_files()))
    return {path: text.encode("utf-8") for path, text in result.items()}


def _collector_bytes(name):
    # Trusted producer code, never a path/pin supplied by provenance or checkout.
    path = Path(__file__).absolute().parent / name
    for ancestor in (path.parent, *path.parent.parents):
        if ancestor.is_symlink():
            raise ValueError("source collector ancestor symlink")
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("source collector must be a regular file")
    return path.read_bytes()


def _once(data, old, new):
    if data.count(old) != 1:
        raise ValueError("exact source persistence hook context changed")
    return data.replace(old, new, 1)


def _snapshot(kind, source):
    return ('\tpython3 "$TERMUX_PKG_BUILDER_DIR/' + HELPER + '" --kind ' + kind +
            ' --source "' + source + '" \\\n'
            '\t\t--output "$TERMUX_OUTPUT_DIR/nekoport-source-' + kind + '" \\\n'
            '\t\t|| termux_error_exit "NekoPort: ' + kind + ' source persistence failed"\n').encode()


def transform(files):
    expected = expected_inputs()
    if files != expected:
        raise ValueError("exact post-support/libyuv recipe bytes required")
    after = dict(files)
    extra = _collector_bytes("extra_source_offer.py")
    cargo = _collector_bytes("cargo_source_offer.py")
    for name in NAMES:
        after["packages/" + name + "/" + HELPER] = extra
    after["packages/librav1e/" + CARGO_HELPER] = cargo
    path = "packages/libandroid-selinux/build.sh"
    marker = b"NEKOPORT_SELINUX_GUARD_PY\n"
    after[path] = _once(after[path], marker, marker + _snapshot("selinux", "$TERMUX_PKG_SRCDIR"))
    path = "packages/librav1e/build.sh"
    marker = b"\tnekoport_rav1e_source_guard snapshot\n"
    after[path] = _once(after[path], marker, marker + _snapshot("rav1e", "$TERMUX_PKG_CACHEDIR/v0.8.1.tar.gz"))
    marker = b'\tnekoport_rav1e_cargo fetch --locked \\\n\t\t--target $CARGO_TARGET_NAME\n'
    # The first fetch is unchanged. The additional no-target fetch conservatively
    # obtains the whole lock superset. No Cargo configuration file is rewritten;
    # any config that still restricts fetch will cause missing-crate collection
    # to fail closed. The subshell preserves the real target build environment.
    collect = (b'\n\t(\n\t\tunset CARGO_BUILD_TARGET\n'
               b'\t\tnekoport_rav1e_cargo fetch --locked\n\t) || termux_error_exit "NekoPort: full-lock fetch failed"\n'
               b'\tnekoport_rav1e_source_guard check\n'
               b'\tpython3 "$TERMUX_PKG_BUILDER_DIR/' + CARGO_HELPER.encode() + b'" \\\n'
               b'\t\t--source "$TERMUX_PKG_SRCDIR" --cargo-home "${CARGO_HOME:-$HOME/.cargo}" \\\n'
               b'\t\t--output "$TERMUX_OUTPUT_DIR/nekoport-source-rav1e-crates" \\\n'
               b'\t\t|| termux_error_exit "NekoPort: full-lock source collection failed"\n'
               b'\tnekoport_rav1e_source_guard check\n')
    after[path] = _once(after[path], marker, marker + collect)
    path = "packages/libavif/build.sh"
    marker = b'termux_step_post_get_source() {\n\tnekoport_libyuv_source_guard supply\n'
    source = "$TERMUX_PKG_CACHEDIR/nekoport-libyuv-" + libyuv.LIBYUV_COMMIT + "/source-offer/libyuv"
    after[path] = _once(after[path], marker, marker + _snapshot("libyuv", source))
    return after


def _root(checkout):
    root = Path(checkout).absolute()
    for parent in (root, *root.parents):
        if parent.is_symlink() or not parent.is_dir():
            raise ValueError("source persistence requires real checkout ancestors")
    return root


def _read(root):
    result = {}
    for name in NAMES:
        directory = root / "packages" / name
        for parent in (root / "packages", directory):
            if parent.is_symlink() or not parent.is_dir():
                raise ValueError("source persistence recipe directory changed")
        for path in sorted(directory.rglob("*")):
            mode = path.lstat().st_mode
            if stat.S_ISREG(mode):
                result[path.relative_to(root).as_posix()] = path.read_bytes()
            elif not stat.S_ISDIR(mode):
                raise ValueError("source persistence recipe link/special file forbidden")
    return result


def apply_variant(checkout):
    """Validate all three complete recipe trees before any write; no builds.

    Use an idle disposable checkout; discard it after any I/O failure. This is
    not a transaction against concurrent writers. Newly added collectors are
    later authenticated by the existing independent prepared-profile replay.
    """
    root = _root(checkout)
    before = _read(root)
    after = transform(before)
    if _read(root) != before:
        raise ValueError("source persistence inputs changed during preflight")
    changed = sorted(path for path in after if after[path] != before.get(path))
    for relative in changed:
        target = root / relative
        if relative in before:
            target.write_bytes(after[relative])
        else:
            with target.open("xb") as output:
                output.write(after[relative])
    return {
        "variantId": VARIANT_ID, "termuxCommitRequired": support.TERMUX_COMMIT,
        "verification": "candidate", "sourceOfferComplete": False,
        "sourceOfferPackaged": False, "legalApproval": False,
        "staticLibsepolRelinkingMaterialsArranged": False,
        "sourceDependencyAllowlistChanged": False, "targetRepositoryGuardChanged": False,
        "outputParent": "$TERMUX_OUTPUT_DIR", "outputNames": list(OUTPUT_NAMES),
        "requiresFreshOutput": True, "changedFiles": changed,
        "files": {path: {"beforeSha256": _sha(before[path]) if path in before else None,
                          "afterSha256": _sha(after[path])} for path in sorted(after)},
        "scope": "three pinned extra sources plus all registry archives of fixed rav1e lock; not all 61 sources",
    }
