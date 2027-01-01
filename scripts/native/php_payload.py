#!/usr/bin/env python3
"""Fixed PHP runtime data/ownership boundary, not native/device verification."""
import php_profile


CONFIG_FILES = frozenset({
    "etc/php-fpm.conf", "etc/php-fpm.d/www.conf",
    "etc/php/conf.d/gd.ini", "etc/php/conf.d/sodium.ini",
})
TMP_MARKER = "tmp/.nekoport-runtime-dir"
DATA_FILES = frozenset({
    "etc/resolv.conf", "etc/hosts", "etc/termcap", "share/misc/termcap", TMP_MARKER,
    "share/doc/php/php.ini-development", "share/doc/php/php.ini-production",
})
DATA_PREFIXES = ("etc/fonts/", "share/fontconfig/", "share/fonts/TTF/", "share/terminfo/")
# Fixed recipes retain these representative runtime inputs. The full limited
# prefixes above are retained too; this is not a claim that these alone suffice.
REQUIRED_DATA = frozenset({
    "etc/resolv.conf", "etc/fonts/fonts.conf", "share/fonts/TTF/DejaVuSans.ttf",
    "share/terminfo/d/dumb", "share/terminfo/x/xterm-256color", TMP_MARKER,
})
OWNERS = {
    **{"bin/" + name: "coreutils" for name in ("dirname", "uname", "cat", "mkdir", "chmod")},
    "bin/php": "php", "bin/php-fpm": "php-fpm", "bin/sh": "dash", "bin/dash": "dash",
    "bin/sed": "sed", "etc/php-fpm.conf": "php-fpm", "etc/php-fpm.d/www.conf": "php-fpm",
    TMP_MARKER: "php", "etc/resolv.conf": "resolv-conf",
    "etc/fonts/fonts.conf": "fontconfig", "share/fonts/TTF/DejaVuSans.ttf": "ttf-dejavu",
    "share/terminfo/d/dumb": "ncurses", "share/terminfo/x/xterm-256color": "ncurses",
    **{"lib/php/" + ext + ".so": "php-" + ext for ext in ("gd", "sodium")},
    **{"etc/php/conf.d/" + ext + ".ini": "php-" + ext for ext in ("gd", "sodium")},
}


def runtime_path(relative):
    return (relative in php_profile.COMMAND_PATHS or relative in CONFIG_FILES or
            relative in DATA_FILES or relative.startswith(DATA_PREFIXES))


def validate_payload(files, package_files, arch, check_elf):
    """Check materialized files and source-package ownership; execute no target."""
    commands = {path for path in files if path.startswith("bin/")}
    if commands != php_profile.COMMAND_PATHS:
        raise ValueError("PHP command set mismatch")
    required = CONFIG_FILES | REQUIRED_DATA | php_profile.COMMAND_PATHS | {
        "lib/php/gd.so", "lib/php/sodium.so"}
    missing = required - files.keys()
    if missing:
        raise ValueError("missing PHP runtime data: " + ", ".join(sorted(missing)))
    for path in php_profile.COMMAND_PATHS | {"lib/php/gd.so", "lib/php/sodium.so"}:
        check_elf(files[path], arch)
    for extension in ("gd", "sodium"):
        if files["etc/php/conf.d/" + extension + ".ini"] != ("extension=" + extension + "\n").encode():
            raise ValueError("invalid PHP extension configuration: " + extension)
    if files[TMP_MARKER] != b"":
        raise ValueError("invalid PHP runtime tmp marker")
    for path in required - php_profile.COMMAND_PATHS - {TMP_MARKER}:
        if not files[path]:
            raise ValueError("empty PHP runtime data: " + path)
    for path, owner in OWNERS.items():
        actual = [name for name, paths in package_files.items() if path in paths]
        if actual != [owner]:
            raise ValueError("PHP runtime file ownership mismatch: " + path)
