#!/usr/bin/env python3
"""Fixed PHP-FPM candidate metadata; deliberately not wired into a producer.

Review basis: pristine Termux c4325fc, all 61 source build.sh files, retained
PHP subpackages, and termux_create_debian_subpackages.sh parent/version rules.
SOURCE_PINS are ORIGINAL complete recipe-tree digests (prepare.digest_tree
framing), not post-variant hashes. The literal recipeVersion is the first array
element for libandroid-support/ncurses; no shell expression is evaluated.

Call validate_pristine_sources BEFORE applying any variants. This module does
not accept caller-supplied variant evidence as permission to replace these pins.
The producer must separately verify Git commit/pristine state, apply its exact
reviewed variants, and link original -> transformed evidence. Source names alone
are not a recipe integrity check. This is not compiled/device/legal verification.
"""

from collections.abc import Mapping
import hashlib
from pathlib import Path
import re
from types import MappingProxyType


TERMUX_COMMIT = "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645"
PROFILE_ID = "nekoport-php-fpm-cli-mysqlnd-gd-sodium-v1"
COMPONENT = "php-fpm"
SOURCE_ROOT = "php"
SOURCE_ROOTS = ("php", "dash", "sed", "coreutils")
RUNTIME_ROOTS = ("php", "php-fpm", "php-gd", "php-sodium", "dash", "sed", "coreutils")
ARCHITECTURES = ("aarch64", "arm", "x86_64", "i686")
PACKAGE_VERSION = "8.5.14-2"
# Exact NativeArchive.kt PHP command boundary. Aliases must become regular ELF
# files; the coreutils dispatcher itself is not an exposed eleventh command.
COMMANDS = ("php", "php-fpm", "sh", "dash", "sed", "dirname", "uname", "cat", "mkdir", "chmod")
COMMAND_PATHS = frozenset("bin/" + name for name in COMMANDS)
SOURCE_ONLY = frozenset({"tcl"})
TOOLCHAIN_RUNTIME_EXCEPTIONS = MappingProxyType({
    "libc++": MappingProxyType({
        "version": "30",
        "source": "Android NDK r30 toolchain-supplied libc++_shared.so; not a Termux repository package",
        "url": "https://dl.google.com/android/repository/android-ndk-r30-linux.zip",
        "sha256": "753611f410d002cfcd3f3dc2ef49aad532089d3180b436c060a90bf0fcb64df2",
    }),
})
# ncurses reads only metadata from these shell files when defining its arrays.
# Pin whole files without executing them or admitting their x11 target packages.
AUXILIARY_RECIPE_PINS = MappingProxyType({
    "x11-packages/kitty/build.sh": "ca3351159e4db5d5c1009c1280a06564018ac53ec489d58b6cfb48af70c35495",
    "x11-packages/alacritty/build.sh": "4ecb6e188b57045ef7b1eb2cbeac364e4d04a53bbf4dc0b7a6312f0bc7662df0",
    "x11-packages/foot/build.sh": "86b5624922e6183fdaf7a2e0a9a2ff4723e8e0f09400e2f140c809247d074726",
})

# Independent, reviewed static input pins. Columns: source, first recipe version,
# revision, architecture kind, complete ORIGINAL recipe-tree SHA256. "target"
# means the selected ABI, never Architecture: all. Absent upstream revision = 0.
# Digests independently collected from the verified pristine checkout, recorded
# in php-original-source-pins-20270101.json, and reviewed against every build.sh.
_SOURCE_ROWS = (
    ("brotli", "1.2.1", 0, "target", "4b688bf53f2547a2f50a1808d3cbb70070f337576a550bf4002a3bd3958e1705"),
    ("ca-certificates", "1:2026.12.03", 0, "all", "9ed13d8375b82b3ee803adc6ef456cd40e7e955b5205183cbb2754df925c29c8"),
    ("capstone", "5.0.9", 0, "target", "8b4a42278f29f4b03721419043706054ecfc3b7c7e4025dcef47d52d29de5027"),
    ("coreutils", "9.13", 0, "target", "7c9c2fed5e8fa655a9ec3e702d8a80f59f79ac663c14347556fab081d16422aa"),
    ("dash", "0.5.13.6", 0, "target", "f7a3ee0099d07a63ddc7117856f7118bc5a6de105d511692f99e08e20af4c7fd"),
    ("fontconfig", "2.19.0", 0, "target", "eb8a680ac1b06d4e45a064aff2fa132d9b38eafa8d4cd7ea09a4bf826296fdc0"),
    ("freetype", "2.15.0", 0, "target", "1e684649d2e4719f2e46d7e3f2f9075b5269be99b8b6f38e982eab72b46a2bda"),
    ("giflib", "6.1.3", 0, "target", "717e73ae4a4b9cf7cc6d72a7b2ee9b9b40e673d52ec1799d30c40cab68cbbebb"),
    ("libandroid-glob", "0.6", 3, "target", "69a61044ff4f0022056eb50af036c316f28f50c873aea326e6112e50ddb6de6b"),
    ("libandroid-posix-semaphore", "0.1", 4, "target", "8520e0a91ddf784254a5c4e6b4095f4d0fcc71db81b8e8082809652d1a709a43"),
    ("libandroid-selinux", "14.0.0.11", 2, "target", "0fa985fc90870dffe688743678ec2df5da25789053663ec261fa52c065e96a7f"),
    ("libandroid-support", "29", 1, "target", "9f4a13274558a41c3832d8789c98f89d48a48f35caad4c4c98429cbda280736b"),
    ("libaom", "3.15.3", 0, "target", "f1068822568a130ab64b48f906b5bb7b86ffc67f7e6305f724c4f11e37294a65"),
    ("libavif", "1.4.2", 0, "target", "6acd72da4032da627044b946d33762a38c6cfda2a7146a8851a40da986d71537"),
    ("libbz2", "1.0.8", 8, "target", "78c3d979ea1112b4efb50fe86a8ac8cd2e66d38732dfd336430648a2d6453f9a"),
    ("libc++", "30", 0, "target", "838280095450e5f38a198213e16be9700e2493d771e7b2274b4bc015a8f64454"),
    ("libcurl", "8.24.0", 1, "target", "3e59d3b964df0f7a8c5a55267a9e094ce73ca1ee53568338f8b23faf59ab0398"),
    ("libdav1d", "1.6.0", 0, "target", "e2880cb1e125c2fb5e0e5e3084d4f272692d4849166b2ae8efbdc6e1204003ef"),
    ("libde265", "1.1.3", 0, "target", "d0fb227e3922c93674f32bbc9f79b2ebc1dc26803d0fc5321b6d143ee8d904e0"),
    ("libexpat", "2.11.0", 0, "target", "3a1ca8055b057be98e25907c9f7fc099cede5af07a28993fc747a02d6fffae60"),
    ("libffi", "3.8.3", 0, "target", "4a5135b3c67c05fcc809c157767c768b48af9b3739ad18b3939aafd065954084"),
    ("libgcrypt", "1.12.5", 0, "target", "df854014d7a5e1e9c3fe9c8babc529d613e6defaffef3bd8cbfe1766b8f858e9"),
    ("libgd", "1:2.3.3", 7, "target", "8a9f1c93a51acdfa7bc38f9f70df69a671b4f39f20464cfe1770a88adb785852"),
    ("libgmp", "6.3.0", 2, "target", "fd08621393456dc5c3afc32457afd85469a95d6171c6dd7ad03416aeec4fa825"),
    ("libgpg-error", "1.61", 0, "target", "75395f96cf988571824896f7439a62ca871d7fa24a49fa004450d13ec0eaa480"),
    ("libheif", "1.23.7", 1, "target", "4ddb35447f91a5258fbd424fac9d158554b55db0d4966ab3519e1ea39eb0ea0f"),
    ("libiconv", "1.19.1", 0, "target", "192c9c180b3fc3d487d438e309a1c42f660ee46a4222b611ec8f0af9c2e7ec93"),
    ("libicu", "79.1", 0, "target", "e17aee64dca95de11180a6e04e7801aaab7e087e20f46447dcc6f8cb5945873b"),
    ("libjpeg-turbo", "3.2.2", 0, "target", "021781f88a971811c8c3be8215d000c355c81573156fba4488d61cded608e42c"),
    ("liblzma", "5.8.5", 0, "target", "f85a703c6494619c9d2cb02481aaf6ed57e373b9f0590a5b7e942eabf6e72b19"),
    ("libnghttp2", "1.72.0", 0, "target", "60162082934f3cc64a4ac8501d2019ea2a2684e6332bb878fd1e57ce9f169eb2"),
    ("libnghttp3", "1.20.0", 0, "target", "edacf6dbc60723a589377097033a0a7cdb657c7482c3d5f9abac9b3ead073637"),
    ("libngtcp2", "1.27.1", 0, "target", "a062dd276e73ef386ba7174fd3ec0ee911194220e81488a133c6570ef5ddf025"),
    ("libpng", "1.6.59", 0, "target", "70b19b64e319ff6b1d8d8d654be97c243ded29890f170e85c374685e3ead1be1"),
    ("librav1e", "0.8.1", 0, "target", "b23e0983ed371578623120fe3fad32b7e75394c3f420a66ce157f731d8f46735"),
    ("libresolv-wrapper", "1.1.8", 0, "target", "9993d5d3be7a15add583b8e07b73ad4c47de0f108dbf7a008954eb2787af8f59"),
    ("libsodium", "1.0.23", 0, "target", "2519665dc46341421600d32500a4191a7c8643400d7e5c0a868f7599fec19bd7"),
    ("libsqlite", "3.55.0", 0, "target", "e5f3d0000c5582b390e002e49aa34a016f593f634c84a5c9c7351499f2dd1af5"),
    ("libssh2", "1.11.1", 4, "target", "29178fd2322409dfdb6c2650687d784d49d10dab867413cc886caaf00e133a5b"),
    ("libtiff", "4.7.2", 0, "target", "77f4a2e3566052a0f0ceb6187708865e40bae69336a2f5a12da11ac7dd25bae8"),
    ("libwebp", "1.6.0.0.0.1+really1.6.0", 0, "target", "0b39291436150ea68327e0e50c5f079dd0db26fa115a071c53e77c55060cb02f"),
    ("libx264", "1:0.164.3191", 1, "target", "12663e4a3be11c48cf48ed93a2c539114a6b3190062bacb317536fd800a1e00a"),
    ("libx265", "4.4", 0, "target", "f20ce6c32ca6fc2804872ba38fd69e97eeaee9a18cc53bc0886afcb6563b66ed"),
    ("libxml2", "2.15.4", 1, "target", "1a7deabae6a739f0efcd3fd6fc3db77f487fd46e51b2de6a2da75e9d8bf9791a"),
    ("libxslt", "1.1.45", 1, "target", "1f97ec7cca63dbcd7e73b719140503e1391c7159b53e9a73c2559c385f0d4cf5"),
    ("libzip", "1.12.1", 1, "target", "5f095548e8a3ebb5ff78b053afe1ef5e5a635e9c402f910b9482c740a1098ab6"),
    ("ncurses", "6.6.20260307+really6.5.20250830", 1, "target", "e8bf01463498e4f66a552c193e0f54c6d77c30b72ce8fa1b973cbf2f44392b90"),
    ("oniguruma", "6.9.10", 1, "target", "3e2ded0de4ca6149de43e471804a01838dbcd292564acb9a7238fe830b707de2"),
    ("openssl", "1:4.1.1", 0, "target", "e3a3a9ecaeea51386133800d3cb9e20d0c8d7ab2223f50917c51f12c5f2ebd94"),
    ("openssl3", "3.6.5", 0, "target", "eca22871637722298c15bfa6691c8ecb4840ae19a07a91aaa5b7d1908398f23f"),
    ("pcre2", "10.50", 0, "target", "3c57125d5ca63534e60edabece10597c87b67fb7f01fc571c0b82373a727747c"),
    ("php", "8.5.14", 2, "target", "8ad970d2e8075b6624a50ab3c8e1e5b93f0544f0696d30673141d05c2ceb9485"),
    ("readline", "8.3.6", 0, "target", "a259c1b137710c8c4c0b8b0f4bd2de832676a1b44b9720aa7c7971cbb880a1aa"),
    ("resolv-conf", "1.3", 1, "all", "4a86efc02a49a562b9f39015311407435f83f622e42d23087281793fa805bcac"),
    ("sed", "4.10", 0, "target", "92bf9ce9cda64b4dd449aff7b24cd66741b595605ef184281bde5d0d72c09f7e"),
    ("svt-av1", "4.3.0", 0, "target", "b2fe2a056a88c8b44498ed9bbf6bd22e8d21fe639bf2673350936449829b2770"),
    ("tcl", "9.1.0", 0, "target", "dcba52bcb708061ef901bc9f47b82aa7b263a47359bdb35d473a4648eecf73ce"),
    ("tidy", "5.9.14-next", 3, "target", "5a8e2935737384020aaa549a1ea416eebf1a500c4f0ecebc7dd9b8db03ecdf01"),
    ("ttf-dejavu", "2.37", 8, "all", "feb713be3b69132eabc73589806caf386569878cefc077a5e1279703a70554b0"),
    ("zlib", "1.4", 0, "target", "ff8a65c14f0bc8ccf938aafe3bdd3123ca050f1662e0da711f114b8ee39cf02b"),
    ("zstd", "1.6.0", 0, "target", "a358241d97fb749cec29018ae21871e33fe6fdaa4f2d0f4afc60b41179975a69"),
)


def package_version(recipe_version, revision):
    """Format already reviewed literal metadata, never parse/source a recipe."""
    if (not isinstance(recipe_version, str) or
            not re.fullmatch(r"(?:[0-9]+:)?[0-9][A-Za-z0-9.+~\-]*", recipe_version) or
            type(revision) is not int or revision < 0):
        raise ValueError("invalid literal recipe version/revision")
    return recipe_version + ("-" + str(revision) if revision else "")


SOURCE_PINS = MappingProxyType({
    name: MappingProxyType({"recipeVersion": version, "revision": revision,
                            "packageVersion": package_version(version, revision),
                            "architecture": architecture, "recipeSha256": digest})
    for name, version, revision, architecture, digest in _SOURCE_ROWS
})
AUDITED_SOURCES = frozenset(SOURCE_PINS)

# Do NOT generate this allowlist from source graph membership. That graph merges
# build deps and ALL remaining subpackage deps. tcl is needed to build libsqlite,
# and by the unselected libsqlite-tcl subpackage, not by the runtime roots.
# All other base targets below are reached via retained runtime Depends. Notably
# brotli is a runtime dependency of freetype even though libngtcp2 lists it only
# as a build dependency. No other subpackages/static/dev/tools are admitted.
# PHP subpackages inherit 8.5.14-2 and an exact-version dependency on parent php.
# Columns are independently explicit: target, source, packageVersion, arch kind.
_TARGET_ROWS = (
    ("brotli", "brotli", "1.2.1", "target"),
    ("ca-certificates", "ca-certificates", "1:2026.12.03", "all"),
    ("capstone", "capstone", "5.0.9", "target"),
    ("coreutils", "coreutils", "9.13", "target"),
    ("dash", "dash", "0.5.13.6", "target"),
    ("fontconfig", "fontconfig", "2.19.0", "target"),
    ("freetype", "freetype", "2.15.0", "target"),
    ("giflib", "giflib", "6.1.3", "target"),
    ("libandroid-glob", "libandroid-glob", "0.6-3", "target"),
    ("libandroid-posix-semaphore", "libandroid-posix-semaphore", "0.1-4", "target"),
    ("libandroid-selinux", "libandroid-selinux", "14.0.0.11-2", "target"),
    ("libandroid-support", "libandroid-support", "29-1", "target"),
    ("libaom", "libaom", "3.15.3", "target"),
    ("libavif", "libavif", "1.4.2", "target"),
    ("libbz2", "libbz2", "1.0.8-8", "target"),
    ("libc++", "libc++", "30", "target"),
    ("libcurl", "libcurl", "8.24.0-1", "target"),
    ("libdav1d", "libdav1d", "1.6.0", "target"),
    ("libde265", "libde265", "1.1.3", "target"),
    ("libexpat", "libexpat", "2.11.0", "target"),
    ("libffi", "libffi", "3.8.3", "target"),
    ("libgcrypt", "libgcrypt", "1.12.5", "target"),
    ("libgd", "libgd", "1:2.3.3-7", "target"),
    ("libgmp", "libgmp", "6.3.0-2", "target"),
    ("libgpg-error", "libgpg-error", "1.61", "target"),
    ("libheif", "libheif", "1.23.7-1", "target"),
    ("libiconv", "libiconv", "1.19.1", "target"),
    ("libicu", "libicu", "79.1", "target"),
    ("libjpeg-turbo", "libjpeg-turbo", "3.2.2", "target"),
    ("liblzma", "liblzma", "5.8.5", "target"),
    ("libnghttp2", "libnghttp2", "1.72.0", "target"),
    ("libnghttp3", "libnghttp3", "1.20.0", "target"),
    ("libngtcp2", "libngtcp2", "1.27.1", "target"),
    ("libpng", "libpng", "1.6.59", "target"),
    ("librav1e", "librav1e", "0.8.1", "target"),
    ("libresolv-wrapper", "libresolv-wrapper", "1.1.8", "target"),
    ("libsodium", "libsodium", "1.0.23", "target"),
    ("libsqlite", "libsqlite", "3.55.0", "target"),
    ("libssh2", "libssh2", "1.11.1-4", "target"),
    ("libtiff", "libtiff", "4.7.2", "target"),
    ("libwebp", "libwebp", "1.6.0.0.0.1+really1.6.0", "target"),
    ("libx264", "libx264", "1:0.164.3191-1", "target"),
    ("libx265", "libx265", "4.4", "target"),
    ("libxml2", "libxml2", "2.15.4-1", "target"),
    ("libxslt", "libxslt", "1.1.45-1", "target"),
    ("libzip", "libzip", "1.12.1-1", "target"),
    ("ncurses", "ncurses", "6.6.20260307+really6.5.20250830-1", "target"),
    ("oniguruma", "oniguruma", "6.9.10-1", "target"),
    ("openssl", "openssl", "1:4.1.1", "target"),
    ("openssl3", "openssl3", "3.6.5", "target"),
    ("pcre2", "pcre2", "10.50", "target"),
    ("php", "php", "8.5.14-2", "target"),
    ("php-fpm", "php", "8.5.14-2", "target"),
    ("php-gd", "php", "8.5.14-2", "target"),
    ("php-sodium", "php", "8.5.14-2", "target"),
    ("readline", "readline", "8.3.6", "target"),
    ("resolv-conf", "resolv-conf", "1.3-1", "all"),
    ("sed", "sed", "4.10", "target"),
    ("svt-av1", "svt-av1", "4.3.0", "target"),
    ("tidy", "tidy", "5.9.14-next-3", "target"),
    ("ttf-dejavu", "ttf-dejavu", "2.37-8", "all"),
    ("zlib", "zlib", "1.4", "target"),
    ("zstd", "zstd", "1.6.0", "target"),
)
TARGET_PINS = MappingProxyType({
    name: MappingProxyType({"source": source, "version": version, "architecture": architecture})
    for name, source, version, architecture in _TARGET_ROWS
})


def _name_set(names, label):
    if isinstance(names, (str, bytes, Mapping)):
        raise ValueError(label + " must be a collection of unique source names")
    try:
        items = list(names)
    except TypeError as exc:
        raise ValueError(label + " must be source names") from exc
    if any(not isinstance(name, str) for name in items) or len(items) != len(set(items)):
        raise ValueError(label + " contains invalid/duplicate names")
    return set(items)


def validate_source_names(before, after=None):
    """Require the exact 61-source profile before/after prepare graph traversal.

    Includes libc++'s explicitly separate NDK runtime exception. Compare this
    full set before subtracting the exception for source-package build commands.
    """
    for label, values in (("before", before), ("after", after)):
        if label == "after" and values is None:
            continue
        actual = _name_set(values, label)
        if actual != AUDITED_SOURCES:
            raise ValueError(label + " source set mismatch; missing=" +
                             repr(sorted(AUDITED_SOURCES - actual)) + " extra=" +
                             repr(sorted(actual - AUDITED_SOURCES)))


def _real_directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("expected real directory: " + str(path))


def _recipe_digest(directory):
    _real_directory(directory)
    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("recipe symlink not supported: " + str(path))
        if path.is_file():
            data = path.read_bytes()
            digest.update(path.relative_to(directory).as_posix().encode("utf-8") + b"\0")
            digest.update(str(len(data)).encode("ascii") + b"\0" + data)
        elif not path.is_dir():
            raise ValueError("recipe special file not supported: " + str(path))
    return digest.hexdigest()


def validate_pristine_auxiliary(checkout):
    """Check fixed ncurses metadata inputs; do not add any source/target nodes."""
    root = Path(checkout)
    _real_directory(root)
    root = root.resolve(strict=True)
    _real_directory(root / "x11-packages")
    result = {}
    for relative, expected in AUXILIARY_RECIPE_PINS.items():
        path = root / relative
        _real_directory(path.parent)
        if path.is_symlink() or not path.is_file():
            raise ValueError("expected regular auxiliary recipe: " + relative)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError("original auxiliary recipe pin mismatch: " + relative)
        result[relative] = actual
    return result


def validate_pristine_sources(checkout):
    """Read-only check of all original recipe bytes; return original digests.

    No shell, git, download, writes, builds, or dependency execution. The caller
    must own an idle checkout and verify Git commit/tracked pristine state first.
    This intentionally rejects already-transformed recipes, including CA-store
    changes. It is NOT a prepared-tree validator.
    """
    root = Path(checkout)
    _real_directory(root)
    root = root.resolve(strict=True)
    _real_directory(root / "packages")
    result = {}
    for name, pin in SOURCE_PINS.items():
        actual = _recipe_digest(root / "packages" / name)
        if actual != pin["recipeSha256"]:
            raise ValueError("original recipe pin mismatch: " + name)
        result[name] = actual
    validate_pristine_auxiliary(root)
    return result


def validate_target_record(name, record, *, arch):
    """Validate a projected {source, version, architecture} package record.

    This checks identity/pins, not ELF dependencies, origins or build evidence.
    A libc++ record still needs the separate NDK exception provenance; its
    presence here NEVER authorizes a repository/prebuilt dependency download.
    """
    if arch not in ARCHITECTURES:
        raise ValueError("unsupported target ABI")
    if not isinstance(name, str) or name not in TARGET_PINS:
        raise ValueError("unreviewed PHP runtime target: " + str(name))
    if not isinstance(record, Mapping) or set(record) != {"source", "version", "architecture"}:
        raise ValueError("expected source/version/architecture target record")
    pin = TARGET_PINS[name]
    expected = {"source": pin["source"], "version": pin["version"],
                "architecture": "all" if pin["architecture"] == "all" else arch}
    if dict(record) != expected:
        raise ValueError("PHP runtime target pin mismatch: " + name)


def validate_target_records(records, *, arch):
    """Check runtime roots and every selected target; not a dependency solver.

    Allows only a subset of the 63 explicit candidate targets, so later ELF
    pruning may omit unused libraries. The producer must separately prove the
    actual retained dependency closure and the source-built provenance.
    """
    if not isinstance(records, Mapping) or not set(RUNTIME_ROOTS).issubset(records):
        raise ValueError("PHP runtime roots missing")
    for name, record in records.items():
        validate_target_record(name, record, arch=arch)


def profile_metadata():
    """Return a fresh JSON-compatible fixed profile; never a release manifest."""
    return {
        "profileId": PROFILE_ID,
        "component": COMPONENT,
        "sourceRoot": SOURCE_ROOT,
        "sourceRoots": list(SOURCE_ROOTS),
        "runtimeRoots": list(RUNTIME_ROOTS),
        "packageVersion": PACKAGE_VERSION,
        "commands": list(COMMANDS),
        "termuxCommit": TERMUX_COMMIT,
        "verification": "candidate",
        "compiled": False,
        "deviceTested": False,
        "legalVerified": False,
    }


def validate_profile_metadata(metadata):
    if (not isinstance(metadata, Mapping) or dict(metadata) != profile_metadata() or
            any(type(metadata.get(flag)) is not bool
                for flag in ("compiled", "deviceTested", "legalVerified"))):
        raise ValueError("fixed PHP profile metadata mismatch")
