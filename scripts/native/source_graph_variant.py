#!/usr/bin/env python3
"""Pinned target-source graph fix; does not apply itself or change allowlists.

Patch the same disposable scripts/buildorder.py used both by prepare and by
termux_step_get_dependencies. Full-repository and -i modes retain upstream
behavior. Source-only repository/download guards must remain independently on.
"""

import hashlib
import inspect
from pathlib import Path


UPSTREAM_SHA256 = "17d0e343e371276df0bd32dcfca8015c6ad193fd584ce9954403549c647ad197"
VARIANT_ID = "nekoport-target-source-reachable-graph-v1"
SCRIPT_PATH = "scripts/buildorder.py"


def source_buildorder(pkgs_map, root, arch, global_library="false", library="bionic"):
    """Return complete source postorder, excluding root; raise before output.

    The scanner still indexes all architecture-eligible names and rejects any
    duplicate globally. Here each reached source merges all real child deps,
    exactly as normal non-fast upstream builds do. No package object is mutated.
    Unlike upstream's recursion cache, gray/black states detect actual cycles.
    No only-installing node is silently omitted from the source graph.
    """
    states, active, result = {}, [], []

    def check_source(pkg):
        if not hasattr(pkg, "subpkgs"):
            raise ValueError("source graph expected a parent recipe: " + pkg.name)
        if arch in pkg.excluded_arches:
            raise ValueError("source excluded for architecture: " + pkg.name)
        if pkg.only_installing:
            raise ValueError("only-installing source requires separate review: " + pkg.name)

    def resolve(dep, owner):
        if isinstance(dep, tuple):
            # Declaration order, not alphabetical order, audit membership, or
            # cycle avoidance, decides which existing alternative is selected.
            name = next((alt for alt in dep if alt in pkgs_map), None)
            if name is None:
                raise ValueError("Package %s depends on non-existing package(s) %s" %
                                 (owner, " | ".join(dep)))
        else:
            name = dep
            if name not in pkgs_map:
                raise ValueError("Package %s depends on non-existing package %s" % (owner, name))
        return name

    def remap(name):
        # Same glibc preference as upstream recursive_dependencies, after its
        # existing-alternative choice. No fallback in response to graph errors.
        if global_library == "true" and library == "glibc":
            bits = name.split("-")
            if "glibc" not in bits and "glibc32" not in bits:
                mapped = (name.replace("-static", "-glibc-static")
                          if bits[-1] == "static" else name + "-glibc")
                if mapped in pkgs_map:
                    return mapped
        return name

    def visit(pkg):
        check_source(pkg)
        key = id(pkg)
        if states.get(key) == "gray":
            start = next(i for i, item in enumerate(active) if item is pkg)
            raise ValueError("Source dependency cycle: " +
                             " -> ".join(p.name for p in active[start:] + [pkg]))
        if states.get(key) == "black":
            return
        states[key] = "gray"
        active.append(pkg)
        children = [s for s in pkg.subpkgs if arch not in s.excluded_arches]
        own_names = {pkg.name} | {s.name for s in children}
        # Resolve reached declarations before antideps/internal-edge removal:
        # a declared missing dependency cannot hide behind either operation.
        deps = {resolve(dep, pkg.name) for dep in pkg.deps}
        for child in children:
            if child.name != pkg.name + "-static":
                deps.update(resolve(dep, child.name) for dep in child.deps)
        deps.difference_update(pkg.antideps)
        deps.difference_update(own_names)
        for name in sorted(deps):
            selected = remap(name)
            target = pkgs_map[selected]
            if arch in target.excluded_arches:
                raise ValueError("dependency excluded for architecture: " + selected)
            # Non-fast scanner maps every subpackage name to its source parent.
            # An explicit child object is not accepted as a fake source node.
            visit(target)
        active.pop()
        states[key] = "black"
        if pkg is not root:
            result.append(pkg)

    visit(root)
    return result


def _replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("pinned solver context changed: " + old)
    return text.replace(old, new, 1)


def transform(text):
    """Return patched script text; whole-file pin and all contexts fail closed."""
    if not isinstance(text, str):
        raise ValueError("solver must be UTF-8 text")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != UPSTREAM_SHA256:
        raise ValueError("pinned upstream solver SHA256 changed or variant already applied")
    text = _replace_once(text,
                         'def read_packages_from_directories(directories, fast_build_mode, full_buildmode):\n',
                         'def read_packages_from_directories(directories, fast_build_mode, full_buildmode, resolve_all=True):\n')
    text = _replace_once(text, '''    resolve_package_dependencies(all_packages, pkgs_map)

    for pkg in all_packages:
        for dependency_name in pkg.deps:
            dep_pkg = pkgs_map[dependency_name]
            if fast_build_mode or not isinstance(pkg, TermuxSubPackage):
                dep_pkg.needed_by.add(pkg)
    return pkgs_map
''', '''    if resolve_all:
        resolve_package_dependencies(all_packages, pkgs_map)

        for pkg in all_packages:
            for dependency_name in pkg.deps:
                dep_pkg = pkgs_map[dependency_name]
                if fast_build_mode or not isinstance(pkg, TermuxSubPackage):
                    dep_pkg.needed_by.add(pkg)
    return pkgs_map
''')
    function = inspect.getsource(source_buildorder)
    text = _replace_once(text, 'def generate_target_buildorder(target_path, pkgs_map, fast_build_mode):\n',
                         function + '\n\ndef generate_target_buildorder(target_path, pkgs_map, fast_build_mode):\n')
    text = _replace_once(text, '''    package = pkgs_map[package_name]
    # Do not depend on any sub package
''', '''    if not fast_build_mode:
        if package_name not in pkgs_map:
            die('Target source is missing or excluded for architecture: ' + package_name)
        package = pkgs_map[package_name]
        if package.name != package_name or os.path.realpath(package.dir) != os.path.realpath(target_path):
            die('Target path does not identify its indexed source recipe: ' + target_path)
        try:
            return source_buildorder(pkgs_map, package, termux_arch,
                                     termux_global_library, termux_pkg_library)
        except ValueError as error:
            die(str(error))
    package = pkgs_map[package_name]
    # Do not depend on any sub package
''')
    return _replace_once(text,
                         '    pkgs_map = read_packages_from_directories(packages_directories, fast_build_mode, full_buildorder)\n',
                         '    pkgs_map = read_packages_from_directories(packages_directories, fast_build_mode, full_buildorder,\n'
                         '                                             resolve_all=full_buildorder or fast_build_mode)\n')


def apply_variant(checkout):
    """Apply only to an idle disposable checkout and return script SHA evidence.

    Commit/pristine validation is the producer's separate responsibility.
    No recipe, dependency allowlist, downloader, or production key is changed.
    """
    root = Path(checkout).resolve(strict=True)
    directory = root / "scripts"
    path = root / SCRIPT_PATH
    if directory.is_symlink() or not directory.is_dir() or path.is_symlink() or not path.is_file():
        raise ValueError("solver must be a regular non-symlink script")
    before = path.read_bytes()
    try:
        after = transform(before.decode("utf-8")).encode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("solver is not UTF-8") from exc
    # Validate generated Python without executing it, before changing any bytes.
    compile(after, SCRIPT_PATH, "exec")
    if path.is_symlink() or path.read_bytes() != before:
        raise ValueError("solver changed during variant preflight")
    evidence = {
        "variantId": VARIANT_ID,
        "files": {SCRIPT_PATH: {"beforeSha256": hashlib.sha256(before).hexdigest(),
                                "afterSha256": hashlib.sha256(after).hexdigest()}},
        "solverEntrypoint": SCRIPT_PATH,
        "scope": "normal-target-source-only",
        "sourceDependencyAllowlistChanged": False,
        "targetRepositoryGuardChanged": False,
        "verification": "candidate",
        "deviceTested": False,
    }
    path.write_bytes(after)
    return evidence
