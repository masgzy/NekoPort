#!/usr/bin/env python3
"""Pure graph tests plus explicitly optional pinned-upstream integration tests.

No native build. Integration invokes Python, never shell or network. If the
complete fixed Termux tree is absent, that class is SKIPPED, not passed. Set
NEKOPORT_TERMUX_FIXTURE to an immutable checkout for portable integration runs.
"""

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

import source_graph_variant as variant


def package(name, deps=(), children=(), excluded=(), only=False, antideps=()):
    return SimpleNamespace(name=name, dir="packages/" + name, deps=set(deps),
                           subpkgs=list(children), excluded_arches=set(excluded),
                           only_installing=only, antideps=set(antideps))


def child(name, parent, deps=(), excluded=()):
    return SimpleNamespace(name=name, deps={parent, *deps}, excluded_arches=set(excluded))


def index(*packages):
    result = {}
    for pkg in packages:
        result[pkg.name] = pkg
        for sub in pkg.subpkgs:
            if "aarch64" not in sub.excluded_arches:
                result[sub.name] = pkg
    return result


def names(order):
    return [pkg.name for pkg in order]


class SourceGraphTests(unittest.TestCase):
    def test_unrelated_missing_ignored_but_reached_missing_fails(self):
        root, dep = package("php", ["lib"]), package("lib")
        unrelated = package("phpmyadmin", ["php-apache"])
        packages = index(root, dep, unrelated)
        self.assertEqual(names(variant.source_buildorder(packages, root, "aarch64")), ["lib"])
        with self.assertRaisesRegex(ValueError, "php-apache"):
            variant.source_buildorder(packages, unrelated, "aarch64")
        root.deps.add("phpmyadmin")
        with self.assertRaisesRegex(ValueError, "php-apache"):
            variant.source_buildorder(packages, root, "aarch64")

    def test_source_and_real_child_missing_always_rejected(self):
        for root in (package("root", ["missing"]),
                     package("root", children=[child("root-gd", "root", ["missing"])]),
                     package("root", ["missing"], antideps=["missing"])):
            with self.subTest(root=root), self.assertRaisesRegex(ValueError, "non-existing"):
                variant.source_buildorder(index(root), root, "aarch64")

    def test_subpackage_mapping_and_internal_parent_edges(self):
        root = package("root", ["dep-gd"])
        dep = package("dep", ["dep", "dep-gd", "dep-static"],
                      children=[child("dep-gd", "dep", ["codec"]),
                                child("dep-static", "dep")])
        codec = package("codec")
        packages = index(root, dep, codec)
        before = {name: set(pkg.deps) for name, pkg in packages.items()}
        self.assertEqual(names(variant.source_buildorder(packages, root, "aarch64")), ["codec", "dep"])
        self.assertEqual(before, {name: set(pkg.deps) for name, pkg in packages.items()})
        self.assertEqual(names(variant.source_buildorder(packages, dep, "aarch64")), ["codec"])

    def test_source_cycles_and_child_mapped_cycles_fail_without_stdout(self):
        for dep_name in ("b", "b-part"):
            a = package("a", ["leaf", dep_name])
            b = package("b", ["a"], children=[child("b-part", "b")])
            stream = io.StringIO()
            with self.subTest(dep_name=dep_name), contextlib.redirect_stdout(stream):
                with self.assertRaisesRegex(ValueError, "a -> b -> a"):
                    variant.source_buildorder(index(a, b, package("leaf")), a, "aarch64")
            self.assertEqual(stream.getvalue(), "")
        a = package("a", ["b"])
        b = package("b", children=[child("b-part", "b", ["a"])])
        with self.assertRaisesRegex(ValueError, "cycle"):
            variant.source_buildorder(index(a, b), a, "aarch64")

    def test_diamond_postorder_deterministic_and_no_duplicates(self):
        root = package("root", ["b", "a"])
        a, b, c = package("a", ["c"]), package("b", ["c"]), package("c")
        for _ in range(2):
            self.assertEqual(names(variant.source_buildorder(index(root, a, b, c), root, "aarch64")),
                             ["c", "a", "b"])

    def test_alternatives_declaration_order_missing_and_no_cycle_fallback(self):
        root = package("root", [("missing", "b", "a")])
        a, b = package("a"), package("b")
        self.assertEqual(names(variant.source_buildorder(index(root, a, b), root, "aarch64")), ["b"])
        with self.assertRaisesRegex(ValueError, "non-existing"):
            variant.source_buildorder(index(root), root, "aarch64")
        b.deps.add("root")
        with self.assertRaisesRegex(ValueError, "cycle"):
            variant.source_buildorder(index(root, a, b), root, "aarch64")
        root.deps = {("excluded", "a")}
        excluded = package("excluded", excluded=["aarch64"])
        with self.assertRaisesRegex(ValueError, "excluded"):
            variant.source_buildorder(index(root, excluded, a), root, "aarch64")
        # The real scanner removes excluded recipes from the name index, so
        # the first architecture-eligible declared alternative is then chosen.
        self.assertEqual(names(variant.source_buildorder(index(root, a), root, "aarch64")), ["a"])

    def test_abi_excluded_deps_and_children(self):
        root = package("root", ["excluded"])
        excluded = package("excluded", excluded=["aarch64"])
        with self.assertRaisesRegex(ValueError, "excluded"):
            variant.source_buildorder(index(root, excluded), root, "aarch64")
        with self.assertRaisesRegex(ValueError, "non-existing"):
            variant.source_buildorder(index(root), root, "aarch64")
        root = package("root", children=[child("root-x86", "root", ["missing"], ["aarch64"])])
        self.assertEqual(variant.source_buildorder(index(root), root, "aarch64"), [])
        with self.assertRaisesRegex(ValueError, "non-existing"):
            variant.source_buildorder(index(root), root, "x86_64")
        excluded.deps.clear()
        with self.assertRaisesRegex(ValueError, "excluded"):
            variant.source_buildorder(index(excluded), excluded, "aarch64")

    def test_only_installing_rejected_as_root_dep_or_alternative(self):
        only = package("only", only=True)
        root = package("root", ["only"])
        for target in (root, only):
            with self.subTest(target=target.name), self.assertRaisesRegex(ValueError, "only-installing"):
                variant.source_buildorder(index(root, only), target, "aarch64")
        root.deps = {("only", "okay")}
        with self.assertRaisesRegex(ValueError, "only-installing"):
            variant.source_buildorder(index(root, only, package("okay")), root, "aarch64")

    def test_antideps_do_not_mutate_declarations_or_hide_missing(self):
        root = package("root", ["dep"], antideps=["dep"])
        dep = package("dep")
        self.assertEqual(variant.source_buildorder(index(root, dep), root, "aarch64"), [])
        self.assertEqual(root.deps, {"dep"})
        with self.assertRaisesRegex(ValueError, "non-existing"):
            variant.source_buildorder(index(root), root, "aarch64")

    def test_glibc_preference_matches_upstream_and_does_not_break_cycles(self):
        root = package("root", ["dep"])
        dep, mapped = package("dep"), package("dep-glibc")
        packages = index(root, dep, mapped)
        self.assertEqual(names(variant.source_buildorder(packages, root, "aarch64", "true", "glibc")),
                         ["dep-glibc"])
        mapped.deps.add("root")
        with self.assertRaisesRegex(ValueError, "cycle"):
            variant.source_buildorder(packages, root, "aarch64", "true", "glibc")

    def test_transform_rejects_nonpin_and_wrong_types(self):
        for text in ("", "# changed\n", b"not text", None):
            with self.subTest(text=text), self.assertRaises(ValueError):
                variant.transform(text)


class PinnedSolverIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        location = os.getenv("NEKOPORT_TERMUX_FIXTURE",
                             "/root/workspace/NekoPort-validation/termux-audit-c4325fc")
        path = Path(location) / "scripts/buildorder.py"
        if not path.is_file():
            raise unittest.SkipTest("complete pinned Termux solver fixture unavailable; integration NOT run")
        cls.original = path.read_bytes().decode("utf-8")
        if hashlib.sha256(cls.original.encode()).hexdigest() != variant.UPSTREAM_SHA256:
            raise AssertionError("provided integration fixture is not the pinned upstream solver")
        cls.patched = variant.transform(cls.original)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "scripts").mkdir()
        (self.root / "packages").mkdir()
        (self.root / "repo.json").write_text(json.dumps({"packages": {}, "pkg_format": "debian"}))
        (self.root / "scripts/buildorder.py").write_text(self.patched)
        (self.root / "scripts/original_buildorder.py").write_text(self.original)

    def recipe(self, name, deps="", extra="", children=None, directory="packages"):
        target = self.root / directory / name
        target.mkdir(parents=True)
        (target / "build.sh").write_text('TERMUX_PKG_DEPENDS="' + deps + '"\n' + extra)
        for sub, text in (children or {}).items():
            (target / (sub + ".subpackage.sh")).write_text(text)

    def invoke(self, arguments, *, original=False):
        env = dict(os.environ, TERMUX_ARCH="aarch64", TERMUX_ON_DEVICE_BUILD="false",
                   TERMUX_GLOBAL_LIBRARY="false", TERMUX_PACKAGE_LIBRARY="bionic")
        script = "scripts/original_buildorder.py" if original else variant.SCRIPT_PATH
        return subprocess.run([sys.executable, script, *arguments], cwd=self.root,
                              env=env, capture_output=True, text=True, timeout=20)

    def test_full_file_pin_context_repeat_and_apply_evidence(self):
        for changed in (self.original + "\n", self.original.replace("resolve_package_dependencies", "changed", 1),
                        self.patched):
            with self.assertRaises(ValueError):
                variant.transform(changed)
        target = self.root / variant.SCRIPT_PATH
        target.write_text(self.original)
        evidence = variant.apply_variant(self.root)
        self.assertEqual(target.read_text(), self.patched)
        self.assertEqual(evidence["files"][variant.SCRIPT_PATH], {
            "beforeSha256": variant.UPSTREAM_SHA256,
            "afterSha256": hashlib.sha256(self.patched.encode()).hexdigest()})
        self.assertFalse(evidence["targetRepositoryGuardChanged"])
        self.assertFalse(evidence["sourceDependencyAllowlistChanged"])
        before = target.read_bytes()
        with self.assertRaises(ValueError):
            variant.apply_variant(self.root)
        self.assertEqual(target.read_bytes(), before)

    def test_unrelated_failure_target_source_and_actual_build_argv_agree(self):
        self.recipe("php", "codec")
        self.recipe("codec")
        self.recipe("phpmyadmin", "php-apache")
        # prepare's relative invocation and get_dependencies' absolute root
        # invocation intentionally hit exactly the same patched script.
        prepare = self.invoke(["packages/php", "packages"])
        build = self.invoke([str(self.root / "packages/php"), "packages"])
        self.assertEqual(prepare.returncode, 0, prepare.stderr)
        self.assertEqual(build.returncode, 0, build.stderr)
        self.assertEqual(prepare.stdout, build.stdout)
        self.assertEqual(prepare.stdout.split()[0], "codec")
        failed = self.invoke(["packages/phpmyadmin", "packages"])
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(failed.stdout, "")
        self.assertIn("php-apache", failed.stderr)

    def test_full_and_fast_mode_remain_globally_strict(self):
        self.recipe("root")
        self.recipe("unrelated", "missing")
        for arguments in ([], ["-i", "packages/root", "packages"]):
            patched, original = self.invoke(arguments), self.invoke(arguments, original=True)
            self.assertNotEqual(patched.returncode, 0)
            self.assertEqual(patched.returncode, original.returncode)
            self.assertEqual(patched.stdout, original.stdout)
            self.assertEqual(patched.stderr, original.stderr)

    def test_full_fast_and_normal_outputs_agree_on_valid_acyclic_fixture(self):
        self.recipe("root", "dep")
        self.recipe("dep")
        for arguments in ([], ["-i", "packages/root", "packages"], ["packages/root", "packages"]):
            patched, original = self.invoke(arguments), self.invoke(arguments, original=True)
            self.assertEqual(patched.returncode, 0, patched.stderr)
            self.assertEqual(original.returncode, 0, original.stderr)
            self.assertEqual(patched.stdout, original.stdout)

    def test_cycle_or_late_missing_has_no_partial_stdout(self):
        self.recipe("root", "a-leaf, z-cycle")
        self.recipe("a-leaf")
        self.recipe("z-cycle", "root")
        cycle = self.invoke(["packages/root", "packages"])
        self.assertNotEqual(cycle.returncode, 0)
        self.assertEqual(cycle.stdout, "")
        self.assertIn("cycle", cycle.stderr)
        (self.root / "packages/z-cycle/build.sh").write_text('TERMUX_PKG_DEPENDS="missing"\n')
        missing = self.invoke(["packages/root", "packages"])
        self.assertNotEqual(missing.returncode, 0)
        self.assertEqual(missing.stdout, "")
        self.assertIn("missing", missing.stderr)

    def test_reachable_real_child_missing_and_abi_excluded_dependency_fail(self):
        self.recipe("root", children={"root-gd": 'TERMUX_SUBPKG_DEPENDS="missing"\n'})
        child_failure = self.invoke(["packages/root", "packages"])
        self.assertNotEqual(child_failure.returncode, 0)
        self.assertEqual(child_failure.stdout, "")
        self.assertIn("root-gd", child_failure.stderr)
        self.recipe("other", "excluded")
        self.recipe("excluded", extra='TERMUX_PKG_EXCLUDED_ARCHES="aarch64"\n')
        abi_failure = self.invoke(["packages/other", "packages"])
        self.assertNotEqual(abi_failure.returncode, 0)
        self.assertIn("excluded", abi_failure.stderr)

    def test_global_duplicate_index_still_fails_even_unrelated(self):
        self.recipe("root")
        self.recipe("dup")
        self.recipe("dup", directory="other-packages")
        failed = self.invoke(["packages/root", "packages", "other-packages"])
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(failed.stdout, "")
        self.assertIn("Duplicated package", failed.stderr)

    def test_root_path_identity_excluded_root_and_only_installing_fail(self):
        self.recipe("root", extra='TERMUX_PKG_ONLY_INSTALLING=true\n')
        only = self.invoke(["packages/root", "packages"])
        self.assertNotEqual(only.returncode, 0)
        self.assertIn("only-installing", only.stderr)
        self.recipe("consumer", "root")
        dependency = self.invoke(["packages/consumer", "packages"])
        self.assertNotEqual(dependency.returncode, 0)
        self.assertEqual(dependency.stdout, "")
        self.assertIn("only-installing", dependency.stderr)
        self.recipe("excluded", extra='TERMUX_PKG_EXCLUDED_ARCHES="aarch64"\n')
        excluded = self.invoke(["packages/excluded", "packages"])
        self.assertNotEqual(excluded.returncode, 0)
        self.assertIn("excluded", excluded.stderr)
        namespace = {"__name__": "pinned_solver_test_only"}
        exec(compile(self.patched, variant.SCRIPT_PATH, "exec"), namespace)
        wrong = package("consumer")
        wrong.dir = str(self.root / "packages/root")
        with self.assertRaisesRegex(SystemExit, "does not identify"):
            namespace["generate_target_buildorder"](str(self.root / "packages/consumer"),
                                                     {"consumer": wrong}, False)


if __name__ == "__main__":
    unittest.main()
