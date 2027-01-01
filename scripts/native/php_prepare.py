#!/usr/bin/env python3
"""Prepare only the fixed PHP candidate's recipe/solver variants.

``prepare_profile(checkout, arch)`` owns an idle, disposable pristine checkout.
It independently checks the fixed Git commit, tracked-pristine state and ALL
original 61 recipe trees plus three auxiliary files before the first transform.
It accepts neither caller pins nor caller variant evidence. Already-prepared
trees fail the original pins, even if someone made Git report a clean tree.

Only the reviewed PHP, notices, support-source, libyuv, source persistence and
solver variants run.
The four source roots are traversed AFTER transformation through the checkout's
normal buildorder entrypoint, never the original whole-repository resolver.
The union must equal all 61 audited sources, including the NDK libc++ exception;
missing names are not silently supplied from metadata.

Returns JSON-compatible evidence, with ``buildOrders`` mapping each source root
to its unmodified solver stdout (dependencies only; roots are added to the
``sourceNames`` union). It writes no metadata/provenance, properties, repository
guards or CA-store changes; those remain the outer producer's responsibility.
Failure propagates without returning success. This is not a transaction across
variants or against I/O/concurrent writers: discard the checkout after failure.
No CLI, source acquisition, native build, bundle or device verification occurs.
"""

import os
from pathlib import Path
import re
import subprocess

import libyuv_source_variant
import php_notices_variant
import php_profile
import php_variant
import source_graph_variant
import source_offer_variant
import support_source_variant


_SOURCE_NAME = re.compile(r"[a-z0-9][a-z0-9+.-]*\Z")


def _checkout_root(checkout):
    root = Path(checkout).absolute()
    for component in (root, *root.parents):
        if component.is_symlink():
            raise ValueError("checkout ancestor symlink not supported: " + str(component))
    if not root.is_dir():
        raise ValueError("checkout must be a real directory")
    return root.resolve(strict=True)


def _source_names(order, root):
    """Parse exact name/path pairs, rejecting duplicate/self and non-main nodes."""
    if not isinstance(order, str):
        raise ValueError("source build order must be text: " + root)
    names = {root}
    for line in order.splitlines():
        fields = line.split()
        if (len(fields) != 2 or not _SOURCE_NAME.fullmatch(fields[0]) or
                fields[1] != "packages/" + fields[0]):
            raise ValueError("unsupported source dependency for " + root + ": " + repr(line))
        name = fields[0]
        if name in names:
            raise ValueError("duplicate source dependency for " + root + ": " + name)
        names.add(name)
    return names


def _apply_variants(root):
    """Trusted sequence, also replayed on authenticated originals by bundling."""
    variants = {}
    variants["php"] = php_variant.apply_variant(root, dependencies=True)
    variants["phpNotices"] = php_notices_variant.apply_variant(root)
    variants["support"] = support_source_variant.apply_variant(
        root, names=("libandroid-selinux", "librav1e"))
    variants["libyuv"] = libyuv_source_variant.apply_variant(root)
    variants["sourceOffer"] = source_offer_variant.apply_variant(root)
    variants["sourceGraph"] = source_graph_variant.apply_variant(root)
    return variants


def prepare_profile(checkout, arch):
    """Apply fixed variants and return strict post-transform graph evidence.

    The caller must not modify this checkout concurrently, and must discard it
    on any failure. Only the four fixed Android target ABIs are accepted.
    """
    if arch not in php_profile.ARCHITECTURES:
        raise ValueError("unsupported target ABI")
    root = _checkout_root(checkout)
    # Git environment overrides must not redirect checks away from this checkout.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    actual = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "--verify", "HEAD"],
        cwd=root, env=env, text=True).strip()
    if actual != php_profile.TERMUX_COMMIT:
        raise ValueError("Termux checkout commit mismatch")
    if subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=root, env=env):
        raise ValueError("Termux tracked tree must be pristine")

    # The original validator checks all 61 complete recipe trees AND 3 auxiliary
    # files, before any apply function can write. Capture the checked auxiliary
    # hashes separately; these are metadata reads, never target source nodes.
    original = php_profile.validate_pristine_sources(root)
    auxiliary = php_profile.validate_pristine_auxiliary(root)
    variants = _apply_variants(root)

    env.update(TERMUX_ARCH=arch, TERMUX_ON_DEVICE_BUILD="false",
               TERMUX_GLOBAL_LIBRARY="false", TERMUX_PACKAGE_LIBRARY="bionic")
    names, orders = set(), {}
    for source_root in php_profile.SOURCE_ROOTS:
        order = subprocess.check_output(
            ["python3", "scripts/buildorder.py", "packages/" + source_root,
             "packages", "root-packages", "x11-packages"],
            cwd=root, env=env, text=True)
        names.update(_source_names(order, source_root))
        orders[source_root] = order
    # Original bytes, not the unmodified upstream graph, were authenticated
    # before edits. The removed Apache/PostgreSQL edges are not this profile.
    php_profile.validate_source_names(names)
    return {
        "sourceNames": sorted(names),
        "sourceRoots": list(php_profile.SOURCE_ROOTS),
        "runtimeRoots": list(php_profile.RUNTIME_ROOTS),
        "profile": php_profile.profile_metadata(),
        "originalSourceRecipeSha256": dict(original),
        "sourceVariants": variants,
        "auxiliaryRecipeFiles": sorted(auxiliary),
        "auxiliaryRecipeSha256": dict(auxiliary),
        "buildOrders": orders,
    }
