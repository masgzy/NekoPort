#!/usr/bin/env python3
"""Authenticate prepared PHP bytes by replay, never caller-supplied after pins.

Read fixed original Git objects into a temporary directory, verify all independent
61 original recipe pins and three auxiliary pins, replay the reviewed transforms
and framework guards, and compare every actual prepared tree/script. Never modify
the real checkout or execute target code. This does not prove how a deb was built.
"""
import hashlib
import io
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile

import php_prepare
import php_profile


SCRIPTS = ("scripts/buildorder.py", "scripts/properties.sh",
           "scripts/build/termux_step_get_dependencies.sh")


def validate_prepared_profile(checkout, provenance):
    # Imported at invocation time: prepare imports the orchestration helper, not
    # this validator; common patch functions must remain byte-identical.
    import prepare

    root = php_prepare._checkout_root(checkout)
    if provenance.get("termuxCommit") != php_profile.TERMUX_COMMIT:
        raise ValueError("PHP fixed Termux commit mismatch")
    if provenance.get("recipeSha256") != php_profile.SOURCE_PINS["php"]["recipeSha256"]:
        raise ValueError("PHP original root recipe digest mismatch")
    if provenance.get("sourceOfferComplete") is not False:
        raise ValueError("PHP complete source-offer claim is not established")
    php_profile.validate_profile_metadata(provenance.get("profile"))
    for key, expected in (("sourceRoot", php_profile.SOURCE_ROOT),
                          ("sourceRoots", list(php_profile.SOURCE_ROOTS)),
                          ("runtimeRoots", list(php_profile.RUNTIME_ROOTS))):
        if provenance.get(key) != expected:
            raise ValueError("PHP prepared profile field mismatch: " + key)
    if provenance.get("originalSourceRecipeSha256") != {
            name: pin["recipeSha256"] for name, pin in php_profile.SOURCE_PINS.items()}:
        raise ValueError("PHP original source evidence mismatch")
    if (provenance.get("auxiliaryRecipeFiles") != sorted(php_profile.AUXILIARY_RECIPE_PINS) or
            provenance.get("auxiliaryRecipeSha256") != dict(php_profile.AUXILIARY_RECIPE_PINS)):
        raise ValueError("PHP auxiliary evidence mismatch")
    orders = provenance.get("buildOrders")
    if not isinstance(orders, dict) or set(orders) != set(php_profile.SOURCE_ROOTS):
        raise ValueError("PHP source-root build orders missing")
    names = set()
    for source in php_profile.SOURCE_ROOTS:
        names |= php_prepare._source_names(orders[source], source)
    php_profile.validate_source_names(names)
    if provenance.get("applicationId") not in ("io.github.masgzy.nekoport", "io.github.masgzy.nekoport.ci"):
        raise ValueError("unsupported PHP application identity")
    # Do not let GIT_DIR/WORK_TREE/replace refs redirect original-object reads.
    import os
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    paths = ["packages/" + name for name in sorted(php_profile.AUDITED_SOURCES)]
    paths += sorted(php_profile.AUXILIARY_RECIPE_PINS) + list(SCRIPTS)
    try:
        head = subprocess.check_output(["git", "--no-replace-objects", "rev-parse", "HEAD"],
                                       cwd=root, env=env, text=True).strip()
        if head != php_profile.TERMUX_COMMIT:
            raise ValueError("PHP source Git commit mismatch")
        archive = subprocess.check_output(["git", "--no-replace-objects", "archive", "--format=tar",
                                           php_profile.TERMUX_COMMIT, "--", *paths], cwd=root, env=env)
    except subprocess.CalledProcessError as exc:
        raise ValueError("PHP original Git objects unavailable") from exc
    if len(archive) > 16 * 1024 * 1024:
        raise ValueError("PHP original recipe archive exceeds limit")
    with tempfile.TemporaryDirectory(prefix="nekoport-php-replay-") as temporary:
        expected_root = Path(temporary)
        seen = set()
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            for member in tar:
                path = PurePosixPath(member.name)
                if (path.is_absolute() or any(p in ("", ".", "..") for p in path.parts) or
                        member.name in seen or not (member.isdir() or member.isfile())):
                    raise ValueError("invalid original recipe archive entry")
                seen.add(member.name)
                if member.isfile():
                    if member.size > 8 * 1024 * 1024:
                        raise ValueError("original recipe asset exceeds limit")
                    target = expected_root / member.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as output:
                        output.write(tar.extractfile(member).read())
        original = php_profile.validate_pristine_sources(expected_root)
        variants = php_prepare._apply_variants(expected_root)
        if provenance.get("sourceVariants") != variants:
            raise ValueError("PHP exact variant chain evidence mismatch")
        ca = expected_root / "packages/ca-certificates/build.sh"
        ca.write_text(prepare.patch_ca_store(ca.read_text()))
        props = expected_root / "scripts/properties.sh"
        props.write_text(prepare.patch_properties(props.read_text(), provenance["applicationId"]))
        guard = expected_root / "scripts/build/termux_step_get_dependencies.sh"
        guard.write_text(prepare.patch_dependency_guard(guard.read_text()))
        expected_hashes = {name: php_profile._recipe_digest(expected_root / "packages" / name)
                           for name in sorted(original)}
        if provenance.get("sourceRecipeSha256") != expected_hashes:
            raise ValueError("PHP transformed recipe evidence mismatch")
        for name, expected in expected_hashes.items():
            if php_profile._recipe_digest(root / "packages" / name) != expected:
                raise ValueError("PHP prepared recipe differs from independent replay: " + name)
        php_profile.validate_pristine_auxiliary(root)
        patched = {}
        for relative in SCRIPTS + ("packages/ca-certificates/build.sh",):
            path = root / relative
            for ancestor in (path, *path.parents):
                if ancestor.is_symlink():
                    raise ValueError("PHP prepared framework symlink")
            expected = (expected_root / relative).read_bytes()
            if not path.is_file() or path.read_bytes() != expected:
                raise ValueError("PHP prepared framework differs from replay: " + relative)
            if relative != "scripts/buildorder.py":
                patched[relative] = hashlib.sha256(expected).hexdigest()
        if provenance.get("patchedFilesSha256") != patched:
            raise ValueError("PHP prepared framework evidence mismatch")
