#!/usr/bin/env python3
"""Synthetic producer contracts only; never compiled Android PHP fixtures."""
import copy
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock

import bundle
import php_payload as payload
import php_profile as profile
import prepare
from test_native import BAKED, PREFIX, elf, make_deb

PREPARED = Path(os.environ.get("NEKOPORT_PHP_PREPARED_CHECKOUT",
    "/root/workspace/NekoPort-validation/termux-php-source-offer-release-prepare-check"))
PREPARED_PROVENANCE = Path(os.environ.get("NEKOPORT_PHP_PREPARED_PROVENANCE",
    "/root/workspace/NekoPort-validation/php-source-offer-release-prepare-evidence/provenance.json"))

def fixture_files(arch="aarch64"):
    files = {path: b"runtime data\n" for path in payload.CONFIG_FILES | payload.REQUIRED_DATA}
    files.update({path: elf(arch) for path in profile.COMMAND_PATHS})
    for ext in ("gd", "sodium"):
        files["lib/php/" + ext + ".so"] = elf(arch)
        files["etc/php/conf.d/" + ext + ".ini"] = ("extension=" + ext + "\n").encode()
    files[payload.TMP_MARKER] = b""
    owners = {}
    for path in files:
        owners.setdefault(payload.OWNERS[path], []).append(path)
    return files, owners


def write_fixture(directory, output):
    directory.mkdir()
    files, owners = fixture_files()
    deps = {"php": "fontconfig, ncurses, resolv-conf", "fontconfig": "ttf-dejavu"}
    for name in ("php-fpm", "php-gd", "php-sodium"):
        deps[name] = "php (= 8.5.14-2)"
    for name in profile.RUNTIME_ROOTS:
        owners.setdefault(name, [])
    for name, paths in owners.items():
        entries = {BAKED + "/" + path: files[path] for path in paths}
        entries[BAKED + "/share/doc/" + name + "/LICENSE"] = b"synthetic license fixture\n"
        if name == "coreutils":
            entries[BAKED + "/bin/coreutils"] = elf()
            for command in ("dirname", "uname", "cat", "mkdir", "chmod"):
                entries[BAKED + "/bin/" + command] = bundle.Entry("sym", link="coreutils")
        if name == "dash":
            entries[BAKED + "/bin/sh"] = bundle.Entry("sym", link="dash")
        make_deb(directory, name, profile.TARGET_PINS[name]["version"], deps.get(name, ""), entries)
        # The common fixture helper emits target ABI; the actual data-only
        # Debian packages must instead carry their pinned Architecture: all.
        if profile.TARGET_PINS[name]["architecture"] == "all":
            package = bundle.read_deb(directory / (name + ".deb"))
            # Rebuild via a local ar helper with only the control architecture
            # changed, preserving the production reader/validator unmodified.
            from test_native import tar_bytes
            members = bundle.ar_members((directory / (name + ".deb")).read_bytes())
            control = ("Package: " + name + "\nVersion: " + package.version + "\nArchitecture: all\nDepends: " + deps.get(name, "") + "\n").encode()
            members["control.tar.xz"] = tar_bytes({"./control": control})
            ar = bytearray(b"!<arch>\n")
            for member, data in members.items():
                ar.extend((f"{member + '/':<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n").encode())
                ar.extend(data + (b"\n" if len(data) % 2 else b""))
            (directory / (name + ".deb")).write_bytes(ar)
    recipes = {"revision": 1, "termuxCommit": profile.TERMUX_COMMIT, "minSdk": 26,
        "components": {"php-fpm": {
            "packageVersion": "8.5.14-2", "upstreamVersion": "8.5.14", "branch": "8.5",
            "sourceUrl": "https://example.invalid/synthetic-source", "supportStatus": "active",
            "supportCheckedAt": "2027-01-01", "supportUntil": None}}}
    # Use actual prepared source bytes/evidence, never fake recipe hashes. The
    # .debs remain clearly synthetic and are never claimed to have been built.
    provenance = json.loads(PREPARED_PROVENANCE.read_text())
    if provenance["applicationId"] != "io.github.masgzy.nekoport":
        raise ValueError("this fixture requires independently prepared release-identity sources")
    provenance["syntheticFixture"] = True
    return bundle.build_bundle(directory, PREPARED, recipes, provenance, output), recipes, provenance


class PhpPayloadTests(unittest.TestCase):
    def test_exact_data_boundary(self):
        for path in payload.CONFIG_FILES | payload.DATA_FILES | profile.COMMAND_PATHS:
            self.assertTrue(payload.runtime_path(path), path)
            self.assertTrue(bundle.runtime_path(path, "php-fpm"), path)
        for path in ("share/fonts/TTF/DejaVuSans.ttf", "etc/fonts/conf.d/20-unhint-small-dejavu-sans.conf",
                     "share/fontconfig/conf.avail/a.conf", "share/terminfo/a/ansi"):
            self.assertTrue(payload.runtime_path(path))
        for path in ("bin/coreutils", "bin/phpdbg", "bin/phpize", "etc/php/other.ini",
                     "etc/php/conf.d/ldap.ini", "etc/php-fpm.d/other.conf", "share/locale/a",
                     "lib/data", "tmp/anything", "var/service/php-fpm/run"):
            self.assertFalse(bundle.runtime_path(path, "php-fpm"), path)

    def test_required_files_and_correct_elf_on_four_abis(self):
        for arch in profile.ARCHITECTURES:
            files, owners = fixture_files(arch)
            payload.validate_payload(files, owners, arch, bundle.check_elf)
            for path in files:
                with self.subTest(arch=arch, missing=path), self.assertRaises(ValueError):
                    payload.validate_payload({p: d for p, d in files.items() if p != path}, owners, arch, bundle.check_elf)
            for path in profile.COMMAND_PATHS | {"lib/php/gd.so", "lib/php/sodium.so"}:
                for invalid in (b"not ELF", elf("arm" if arch != "arm" else "aarch64")):
                    with self.subTest(arch=arch, invalid=path), self.assertRaises(ValueError):
                        payload.validate_payload(dict(files, **{path: invalid}), owners, arch, bundle.check_elf)

    def test_ini_marker_ownership_and_extra_commands_rejected(self):
        files, owners = fixture_files()
        for ext in ("gd", "sodium"):
            path = "etc/php/conf.d/" + ext + ".ini"
            for invalid in (b"", ("extension=" + ext).encode(), ("extension=" + ext + "\r\n").encode()):
                with self.assertRaises(ValueError):
                    payload.validate_payload(dict(files, **{path: invalid}), owners, "aarch64", bundle.check_elf)
        for changes in ({payload.TMP_MARKER: b"not empty"}, {"bin/coreutils": elf()}, {"bin/tool": elf()}):
            with self.assertRaises(ValueError):
                payload.validate_payload(dict(files, **changes), owners, "aarch64", bundle.check_elf)
        for path, owner in payload.OWNERS.items():
            bad = copy.deepcopy(owners)
            bad[owner].remove(path)
            bad.setdefault("wrong-package", []).append(path)
            with self.subTest(path=path), self.assertRaises(ValueError):
                payload.validate_payload(files, bad, "aarch64", bundle.check_elf)

    def test_multi_root_dfs_keeps_cycles_missing_abi_and_version_guards(self):
        def pkg(name, depends=(), arch="aarch64", version="1"):
            return bundle.Package(name, version, arch, list(depends), {}, "0" * 64)
        packages = {"a": pkg("a", [[("common", ">=", "1")]]),
                    "b": pkg("b", [[("common", "=", "1")]]), "common": pkg("common")}
        self.assertEqual(bundle.dependency_closure(packages, ("a", "b"), "aarch64"), ["common", "a", "b"])
        for roots in ([], ("a", "a"), None, {"a": 1}, ("a", "missing")):
            with self.assertRaises(ValueError):
                bundle.dependency_closure(packages, roots, "aarch64")
        for replacement in (pkg("common", arch="arm"), pkg("common", version="0"),
                            pkg("common", [[("b", None, None)]])):
            with self.assertRaises(ValueError):
                bundle.dependency_closure(dict(packages, common=replacement), ("a", "b"), "aarch64")

    @unittest.skipUnless(PREPARED.is_dir() and PREPARED_PROVENANCE.is_file(),
                         "independently prepared PHP checkout/provenance required")
    def test_synthetic_bundle_single_component_safe_aliases_data_and_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            catalog, recipes, provenance = write_fixture(root / "input", root / "out")
            release = catalog["releases"][0]
            self.assertEqual(release["components"], {"php-fpm": "8.5.14-2"})
            self.assertEqual(release["verification"], "candidate")
            with tarfile.open(root / "out" / release["archiveUrl"].rsplit("/", 1)[1]) as tar:
                manifest = json.load(tar.extractfile("bundle.json"))
                self.assertTrue(set(profile.RUNTIME_ROOTS) <= manifest["packages"].keys())
                self.assertNotIn("prefix/bin/coreutils", tar.getnames())
                for path in profile.COMMAND_PATHS:
                    member = tar.getmember("prefix/" + path)
                    self.assertTrue(member.isfile())
                    self.assertEqual(member.mode, 0o755)
                    self.assertEqual(tar.extractfile(member).read(), elf())
                self.assertTrue(tar.getmember("prefix/tmp").isdir())
                self.assertEqual(tar.extractfile("prefix/" + payload.TMP_MARKER).read(), b"")
            with tarfile.open(root / "out/source-recipes.tar.gz") as tar:
                for relative in bundle.php_prepared.SCRIPTS:
                    self.assertEqual(tar.extractfile("framework/" + relative).read(), (PREPARED / relative).read_bytes())
            # Even unused development links in selected packages remain checked.
            make_deb(root / "input", "sed", "4.10", entries={
                BAKED + "/bin/sed": elf(), BAKED + "/share/doc/sed/LICENSE": b"license",
                BAKED + "/include/unused": bundle.Entry("sym", link="missing")})
            with self.assertRaisesRegex(ValueError, "dangling"):
                bundle.build_bundle(root / "input", PREPARED, recipes, provenance, root / "bad")

    def test_caller_supplied_names_and_after_hashes_cannot_authorize_fake_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            provenance = {"component": "php-fpm", "applicationId": "io.github.masgzy.nekoport",
                "arch": "aarch64", "prefix": PREFIX, "termuxCommit": profile.TERMUX_COMMIT,
                "recipeSha256": profile.SOURCE_PINS["php"]["recipeSha256"],
                "profile": profile.profile_metadata(), "sourceOfferComplete": False,
                "sourceRoot": profile.SOURCE_ROOT, "sourceRoots": list(profile.SOURCE_ROOTS),
                "runtimeRoots": list(profile.RUNTIME_ROOTS),
                "originalSourceRecipeSha256": {n: p["recipeSha256"] for n, p in profile.SOURCE_PINS.items()},
                "sourceRecipeSha256": {n: "0" * 64 for n in profile.AUDITED_SOURCES},
                "auxiliaryRecipeFiles": sorted(profile.AUXILIARY_RECIPE_PINS),
                "auxiliaryRecipeSha256": dict(profile.AUXILIARY_RECIPE_PINS),
                "buildOrders": {s: "" for s in profile.SOURCE_ROOTS}}
            provenance["buildOrders"]["php"] = "".join(
                name + " packages/" + name + "\n" for name in sorted(profile.AUDITED_SOURCES - {"php"}))
            recipes = {"termuxCommit": profile.TERMUX_COMMIT}
            with self.assertRaises(ValueError):
                bundle.build_bundle(root, root, recipes, provenance, root / "out")
            self.assertFalse((root / "out").exists())

    @unittest.skipUnless(PREPARED.is_dir() and PREPARED_PROVENANCE.is_file(),
                         "independently prepared PHP checkout/provenance required")
    def test_real_bundle_boundary_rejects_target_version_abi_roots_and_source_only_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, recipes, provenance = write_fixture(root / "input", root / "good")
            real_read = bundle.read_deb
            for name, field, invalid in (("php-gd", "version", "8.5.14-3"),
                                          ("dash", "version", "0.5.13.7"),
                                          ("php", "arch", "all"), ("sed", "arch", "arm"),
                                          ("resolv-conf", "arch", "aarch64")):
                def changed(path):
                    package = real_read(path)
                    if package.name == name:
                        setattr(package, field, invalid)
                    return package
                with self.subTest(name=name, field=field), mock.patch.object(bundle, "read_deb", side_effect=changed):
                    with self.assertRaises(ValueError):
                        bundle.build_bundle(root / "input", PREPARED, recipes, provenance, root / "bad")
                self.assertFalse((root / "bad").exists())
            original_glob = Path.glob
            for missing in profile.RUNTIME_ROOTS:
                def without(path, pattern):
                    return (p for p in original_glob(path, pattern) if p.name != missing + ".deb")
                with self.subTest(missing=missing), mock.patch.object(Path, "glob", without):
                    with self.assertRaises(ValueError):
                        bundle.build_bundle(root / "input", PREPARED, recipes, provenance, root / "bad")
            make_deb(root / "input", "tcl", "9.1.0")
            def inject_build_only(path):
                package = real_read(path)
                if package.name == "php":
                    package.dependencies.append([("tcl", None, None)])
                return package
            with mock.patch.object(bundle, "read_deb", side_effect=inject_build_only):
                with self.assertRaisesRegex(ValueError, "unreviewed PHP runtime target: tcl"):
                    bundle.build_bundle(root / "input", PREPARED, recipes, provenance, root / "bad")
            self.assertFalse((root / "bad").exists())

    def test_ini_template_is_not_independent_package_license_material(self):
        files, owners = fixture_files()
        # This package contains a retained runtime doc but no license/notice.
        # Other packages' docs must not satisfy PHP's independent requirement.
        packages = {}
        for name, paths in owners.items():
            entries = {BAKED + "/" + path: bundle.Entry("file", files[path]) for path in paths}
            doc = "php.ini-production" if name == "php" else "LICENSE"
            entries[BAKED + "/share/doc/" + name + "/" + doc] = bundle.Entry("file", b"fixture doc")
            packages[name] = bundle.Package(name, "1", "aarch64", [], entries, "0" * 64)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "no license material for package php$"):
                bundle.collect_runtime(packages, list(packages), PREFIX, Path(tmp), "php-fpm")
        self.assertFalse(bundle.license_path("share/doc/php/php.ini-production"))
        self.assertTrue(bundle.license_path("share/doc/php/NOTICE.FPM"))


if __name__ == "__main__":
    unittest.main()
