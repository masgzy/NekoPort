#!/usr/bin/env python3
"""Offline fixture tests; no native compiler, network, or Docker required."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import sys
import unittest

import bundle
import prepare


PREFIX = "/data/data/io.github.masgzy.nekoport/files/runtime/usr"
BAKED = PREFIX[1:]
SMOKE_COMPONENTS = ("lighttpd", "nginx", "pure-ftpd", "apache2")


def elf(arch="aarch64"):
    data = bytearray(64 if arch in ("aarch64", "x86_64") else 52)
    data[:6] = b"\x7fELF" + bytes([2 if arch in ("aarch64", "x86_64") else 1, 1])
    data[6] = 1
    data[18:20] = bundle.ARCHES[arch].to_bytes(2, "little")
    return bytes(data)


def tar_bytes(entries):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:xz") as archive:
        for name, value in entries.items():
            entry = tarfile.TarInfo(name)
            if isinstance(value, bundle.Entry):
                entry.type = {"sym": tarfile.SYMTYPE, "hard": tarfile.LNKTYPE, "dir": tarfile.DIRTYPE,
                              "device": tarfile.CHRTYPE}[value.kind]
                entry.linkname = value.link
                archive.addfile(entry)
            else:
                entry.size = len(value)
                archive.addfile(entry, io.BytesIO(value))
    return stream.getvalue()


def make_deb(directory, name="lighttpd", version="1.4.85-1", depends="", entries=None, pre_depends=""):
    control = ("Package: " + name + "\nVersion: " + version + "\nArchitecture: aarch64\n" +
               "Depends: " + depends + "\nPre-Depends: " + pre_depends + "\n").encode()
    if entries is None:
        entries = {BAKED + "/bin/lighttpd": elf(),
                   BAKED + "/share/doc/" + name + "/copyright": b"fixture license"}
    members = {"debian-binary": b"2.0\n", "control.tar.xz": tar_bytes({"./control": control}),
               "data.tar.xz": tar_bytes(entries)}
    output = bytearray(b"!<arch>\n")
    for member, data in members.items():
        header = (f"{member + '/':<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n").encode()
        assert len(header) == 60
        output.extend(header + data + (b"\n" if len(data) % 2 else b""))
    path = directory / (name + ".deb")
    path.write_bytes(output)
    return path


def write_smoke_fixture(output, component="lighttpd", pure_pw_bytes=None, apache_dso_bytes=None, target_pins=None):
    """Use the real producer/schema unmodified for consumer interoperability."""
    with tempfile.TemporaryDirectory(prefix="nekoport-native-fixture-") as temp:
        root = Path(temp)
        # PHP's dedicated fixture additionally needs independently authenticated
        # prepared sources; this legacy helper must not fabricate those pins.
        if component not in SMOKE_COMPONENTS:
            raise ValueError("unsupported fixture component")
        recipes = json.loads((Path(__file__).resolve().parents[2] / "native/recipes.json").read_text())
        entries = {BAKED + "/bin/" + component: elf(),
                   BAKED + "/share/doc/" + component + "/copyright": b"fixture license"}
        source_names = [component]
        depends = ""
        if component == "apache2":
            del entries[BAKED + "/bin/apache2"]
            entries[BAKED + "/bin/httpd"] = elf()
            entries[BAKED + "/etc/apache2/mime.types"] = b"text/html html\n"
            for name in bundle.APACHE_MODULES:
                entries[BAKED + "/libexec/apache2/mod_" + name + ".so"] = elf() if apache_dso_bytes is None else apache_dso_bytes
            entries[BAKED + "/bin/apachectl"] = b"#!/bin/sh\n"
            entries[BAKED + "/libexec/apache2/libdummy-mod_proxy.so"] = elf()
            source_names.append("util-linux")
            depends = "libuuid (= 2.42.4-1)"
            make_deb(root, name="libuuid", version="2.42.4-1", entries={
                BAKED + "/lib/libuuid.so": elf(), BAKED + "/share/doc/libuuid/copyright": b"fixture license"})
            if target_pins is not None:
                recipes["components"][component]["targetPackages"] = target_pins
        if component == "pure-ftpd":
            entries[BAKED + "/bin/pure-pw"] = elf() if pure_pw_bytes is None else pure_pw_bytes
            entries[BAKED + "/etc/pure-ftpd.conf"] = b"# fixture configuration\n"
            entries[BAKED + "/bin/pure-config.pl"] = b"#!/usr/bin/perl\n"
        if component == "nginx":
            entries[BAKED + "/etc/nginx/mime.types"] = b"types {}\n"
            entries[BAKED + "/share/nginx/html/index.html"] = b"fixture page"
            entries[BAKED + "/bin/nginx-dev-tool"] = b"not a runtime tool"
        make_deb(root, name=component, version=recipes["components"][component]["packageVersion"], entries=entries, depends=depends)
        for source in source_names:
            recipe_dir = root / "packages" / source
            recipe_dir.mkdir(parents=True)
            (recipe_dir / "build.sh").write_text("# Synthetic fixture recipe: never an actual Android build.\n")
        provenance = {
            "applicationId": "io.github.masgzy.nekoport", "arch": "aarch64", "prefix": PREFIX,
            "recipeSha256": prepare.digest_tree(root / "packages" / component), "termuxCommit": recipes["termuxCommit"],
            "sourcePackages": source_names, "component": component, "toolchainRuntimeExceptions": {},
            "sourceRecipeSha256": {name: prepare.digest_tree(root / "packages" / name) for name in source_names},
            "verification": "candidate", "syntheticFixture": True, "deviceTested": False,
        }
        return bundle.build_bundle(root, root, recipes, provenance, output)


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def test_exact_property_context(self):
        self.assertEqual(prepare.replace_once("a=x\nb=y\n", "a=x", "a=z"), "a=z\nb=y\n")
        for text in ["other", "a=xa=x"]:
            with self.assertRaises(ValueError):
                prepare.replace_once(text, "a=x", "a=z")

    def test_pinned_digest(self):
        self.assertTrue(prepare.DIGEST.fullmatch("sha256:" + "a" * 64))
        self.assertFalse(prepare.DIGEST.fullmatch("latest"))
        self.assertFalse(prepare.DIGEST.fullmatch("sha256:" + "a" * 63))

    def test_recipe_pin_zero_revision_and_epoch(self):
        pin = {"upstreamVersion": "2.4.72", "recipeVersion": "1:2.4.72", "recipeRevision": 1,
               "packageVersion": "1:2.4.72-1", "sourceSha256": "a" * 64}
        text = 'TERMUX_PKG_VERSION="1:2.4.72"\nTERMUX_PKG_REVISION=1\nTERMUX_PKG_SHA256=' + "a" * 64
        prepare.validate_recipe_pin(text, pin)
        zero = dict(pin, recipeRevision=0, packageVersion="1:2.4.72")
        prepare.validate_recipe_pin(text.replace("TERMUX_PKG_REVISION=1\n", ""), zero)
        for invalid, config in [(text, zero), (text + "\nTERMUX_PKG_REVISION=1", pin),
                                (text, dict(pin, packageVersion="2.4.72-1"))]:
            with self.assertRaises(ValueError):
                prepare.validate_recipe_pin(invalid, config)

    def test_ca_store_patch_exact_context_and_shell(self):
        original = '\tmkdir -p $CERTDIR\n'
        patched = prepare.patch_ca_store(original)
        for invalid in ["missing", original * 2, patched]:
            with self.assertRaises(ValueError):
                prepare.patch_ca_store(invalid)
        store = self.root / "directory with spaces"
        subprocess.run(["bash", "-euc", 'CERTDIR="$1"\n' + patched, "fixture", str(store)], check=True)
        self.assertEqual((store / "certs/.nekoport-empty-store").read_bytes(), b"")

    def test_ca_directory_marker_preserves_strict_links(self):
        lighttpd = bundle.read_deb(make_deb(self.root))
        pem = b"fixture PEM trust store\n"
        ca = bundle.read_deb(make_deb(self.root, name="ca-certificates", entries={
            BAKED + "/etc/tls/cert.pem": pem,
            BAKED + "/share/doc/ca-certificates/copyright": b"CA license"}))
        openssl = bundle.read_deb(make_deb(self.root, name="openssl3", entries={
            BAKED + "/etc/tls-3/certs": bundle.Entry("sym", link="../tls/certs"),
            BAKED + "/etc/tls-3/cert.pem": bundle.Entry("sym", link="../tls/cert.pem"),
            BAKED + "/share/doc/openssl3/copyright": b"OpenSSL license"}))
        packages = {p.name: p for p in [lighttpd, ca, openssl]}
        closure = list(packages)
        with self.assertRaisesRegex(ValueError, "dangling payload link"):
            bundle.collect_runtime(packages, closure, PREFIX, self.root)
        marker = "etc/tls/certs/.nekoport-empty-store"
        ca.entries[BAKED + "/" + marker] = bundle.Entry("file", b"")
        for explicit_directory in [False, True]:
            if explicit_directory:
                ca.entries[BAKED + "/etc/tls/certs"] = bundle.Entry("dir")
            files, owned, _ = bundle.collect_runtime(packages, closure, PREFIX, self.root)
            self.assertEqual(files[marker], b"")
            self.assertIn(marker, owned["ca-certificates"])
            self.assertEqual(files["etc/tls/cert.pem"], pem)
            self.assertEqual(files["etc/tls-3/cert.pem"], pem)
            archive = self.root / "ca.tar.gz"
            bundle.write_tar(archive, {"prefix/" + p: data for p, data in files.items()})
            with tarfile.open(archive) as tar:
                self.assertTrue(tar.getmember("prefix/etc/tls/certs").isdir())
                self.assertEqual(tar.getmember("prefix/" + marker).size, 0)
                self.assertFalse(any("java/cacerts" in m.name for m in tar))
        self.assertFalse(bundle.runtime_path("etc/tls/certs/other"))
        self.assertFalse(bundle.runtime_path("etc/tls/certs/java/cacerts"))

    def test_paths(self):
        for path in ["/etc/passwd", "../a", "a/../b", "a//b", "a/./b", "a\\b", "a\x00b", "a\nb"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                bundle.safe_path(path)
        self.assertEqual(bundle.safe_path("./prefix/lib/a.so"), "prefix/lib/a.so")

    def test_fixture_deb_control(self):
        package = bundle.read_deb(make_deb(self.root, depends="zlib (>= 1.2)", pre_depends="libc++"))
        self.assertEqual(package.name, "lighttpd")
        self.assertEqual(package.dependencies, [[("libc++", None, None)], [("zlib", ">=", "1.2")]])

    def test_traversal_and_special_input(self):
        for path, value in [("../evil", b"a"), (BAKED + "/device", bundle.Entry("device"))]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                bundle.read_deb(make_deb(self.root, entries={path: value}))

    def test_missing_and_wrong_version_dependency(self):
        root = bundle.read_deb(make_deb(self.root, depends="zlib (>= 2)"))
        with self.assertRaises(ValueError):
            bundle.dependency_closure({"lighttpd": root}, "lighttpd", "aarch64")
        dep = bundle.read_deb(make_deb(self.root, name="zlib", version="1"))
        with self.assertRaises(ValueError):
            bundle.dependency_closure({"lighttpd": root, "zlib": dep}, "lighttpd", "aarch64")

    def test_alternative_and_predependency_closure(self):
        root = bundle.read_deb(make_deb(self.root, depends="absent | zlib (>= 1)", pre_depends="libc++"))
        zlib = bundle.read_deb(make_deb(self.root, name="zlib", version="1"))
        cpp = bundle.read_deb(make_deb(self.root, name="libc++", version="30"))
        self.assertEqual(bundle.dependency_closure({p.name: p for p in [root, zlib, cpp]}, "lighttpd", "aarch64"),
                         ["libc++", "zlib", "lighttpd"])

    def test_cycle(self):
        package = bundle.read_deb(make_deb(self.root, depends="lighttpd"))
        with self.assertRaises(ValueError):
            bundle.dependency_closure({package.name: package}, package.name, "aarch64")

    def test_unsafe_dependency_syntax(self):
        for value in ["a; touch /tmp/pwn", "a:any", "a [arm64]", "a (>= 1) junk"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                bundle.parse_dependencies(value)

    def collect(self, package):
        return bundle.collect_runtime({package.name: package}, [package.name], PREFIX, self.root / "licenses")

    def test_symlink_materialized_and_development_omitted(self):
        package = bundle.read_deb(make_deb(self.root, entries={
            BAKED + "/bin/lighttpd": elf(), BAKED + "/lib/libtest.so.1": elf(),
            BAKED + "/lib/libtest.so": bundle.Entry("sym", link="libtest.so.1"),
            BAKED + "/include/dev.h": b"dev", BAKED + "/bin/dev-tool": b"#!/bin/sh\n",
            BAKED + "/share/doc/lighttpd/copyright": b"license"}))
        files, owned, _ = self.collect(package)
        self.assertEqual(files["lib/libtest.so"], elf())
        self.assertNotIn("include/dev.h", files)
        self.assertNotIn("bin/dev-tool", files)
        self.assertIn("bin/lighttpd", owned["lighttpd"])

    def test_escaping_dangling_and_cyclic_runtime_links(self):
        for target in ["/etc/passwd", "../../../outside", "missing.so", "libtest.so"]:
            with self.subTest(target=target):
                package = bundle.read_deb(make_deb(self.root, entries={
                    BAKED + "/bin/lighttpd": elf(),
                    BAKED + "/share/doc/lighttpd/copyright": b"license",
                    BAKED + "/lib/libtest.so": bundle.Entry("sym", link=target)}))
                with self.assertRaises(ValueError):
                    self.collect(package)

    def test_default_prefix_and_wrong_prefix_rejected(self):
        package = bundle.read_deb(make_deb(self.root, entries={
            BAKED + "/bin/lighttpd": elf() + b"/data/data/com.termux/files/usr",
            BAKED + "/share/doc/lighttpd/copyright": b"license"}))
        with self.assertRaises(ValueError):
            self.collect(package)
        package = bundle.read_deb(make_deb(self.root))
        package.entries["etc/escape"] = bundle.Entry("file", b"evil")
        with self.assertRaises(ValueError):
            self.collect(package)

    def test_existing_directory_link_and_dangling_unused_link(self):
        package = bundle.read_deb(make_deb(self.root))
        package.entries[BAKED + "/etc/empty"] = bundle.Entry("dir")
        package.entries[BAKED + "/etc/alias"] = bundle.Entry("sym", link="empty")
        self.collect(package)
        package.entries[BAKED + "/include/unused"] = bundle.Entry("sym", link="missing")
        with self.assertRaises(ValueError):
            self.collect(package)

    def test_license_link_uses_pinned_source_and_rejects_missing(self):
        package = bundle.read_deb(make_deb(self.root, entries={
            BAKED + "/bin/lighttpd": elf(), BAKED + "/share/doc/lighttpd/copyright":
            bundle.Entry("sym", link="../../LICENSES/Apache-2.0.txt")}))
        with self.assertRaises(ValueError):
            self.collect(package)
        (self.root / "licenses").mkdir()
        (self.root / "licenses/Apache-2.0.txt").write_text("license text")
        files, _, used = self.collect(package)
        self.assertEqual(files["share/doc/lighttpd/copyright"], b"license text")
        self.assertIn("Apache-2.0.txt", used)

    def test_cross_package_conflicts_and_same_content_first_owner(self):
        one = bundle.read_deb(make_deb(self.root))
        two = bundle.read_deb(make_deb(self.root, name="zlib", entries={
            BAKED + "/bin/lighttpd": elf(), BAKED + "/share/doc/zlib/copyright": b"zlib license"}))
        _, owned, _ = bundle.collect_runtime({"lighttpd": one, "zlib": two}, ["lighttpd", "zlib"], PREFIX, self.root)
        self.assertNotIn("bin/lighttpd", owned["zlib"])
        two.entries[BAKED + "/bin/lighttpd"] = bundle.Entry("file", b"different")
        with self.assertRaises(ValueError):
            bundle.collect_runtime({"lighttpd": one, "zlib": two}, ["lighttpd", "zlib"], PREFIX, self.root)

    def test_candidate_archive_and_hashes(self):
        make_deb(self.root)
        (self.root / "packages/lighttpd").mkdir(parents=True)
        (self.root / "packages/lighttpd/build.sh").write_text("fixture")
        recipes = {"revision": 1, "termuxCommit": "a" * 40, "minSdk": 26, "components": {"lighttpd": {
            "packageVersion": "1.4.85-1", "upstreamVersion": "1.4.85", "branch": "1.4",
            "supportStatus": "active", "supportCheckedAt": "2027-01-01", "supportUntil": None,
            "sourceUrl": "https://example.invalid/source"}}}
        provenance = {"applicationId": "io.github.masgzy.nekoport", "arch": "aarch64", "prefix": PREFIX,
            "recipeSha256": "b" * 64, "termuxCommit": "a" * 40, "sourcePackages": ["lighttpd"],
            "toolchainRuntimeExceptions": {}}
        out = self.root / "out"
        catalog = bundle.build_bundle(self.root, self.root, recipes, provenance, out)
        release = catalog["releases"][0]
        self.assertEqual(release["verification"], "candidate")
        self.assertIsNone(release["verifiedAt"])
        self.assertEqual(release["minSdk"], 26)
        self.assertEqual(release["branch"], "1.4")
        self.assertIn("/releases/download/runtime-", release["archiveUrl"])
        archive = out / release["archiveUrl"].rsplit("/", 1)[1]
        self.assertEqual(release["archiveSha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(release["archiveBytes"], archive.stat().st_size)
        with tarfile.open(archive) as tar:
            members = tar.getmembers()
            self.assertTrue(all(m.isdir() or m.isfile() for m in members))
            self.assertTrue(all(m.name == "bundle.json" or m.name == "prefix" or m.name.startswith("prefix/") for m in members))
            self.assertEqual(release["unpackedBytes"], sum(m.size for m in members
                             if m.isfile() and m.name.startswith("prefix/")))
            manifest = json.load(tar.extractfile("bundle.json"))
            self.assertEqual(manifest["components"], {"lighttpd": "1.4.85-1"})
            owned = manifest["packages"]["lighttpd"]["files"]
            self.assertIn("bin/lighttpd", owned)
            self.assertTrue(all(not p.startswith("prefix/") for p in owned))
        provenance["sourceRecipeSha256"] = {"lighttpd": prepare.digest_tree(self.root / "packages/lighttpd")}
        (self.root / "packages/lighttpd/build.sh").write_text("changed after preparation")
        with self.assertRaisesRegex(ValueError, "source recipe changed"):
            bundle.build_bundle(self.root, self.root, recipes, provenance, self.root / "changed")

    def test_ustar_fails_without_format_downgrade(self):
        with self.assertRaises(ValueError):
            bundle.write_tar(self.root / "long.tar.gz", {"prefix/" + "x" * 256: b"a"})

    def test_nginx_candidate_and_component_isolation(self):
        catalog = write_smoke_fixture(self.root / "nginx", "nginx")
        release = catalog["releases"][0]
        self.assertEqual(release["component"], "nginx")
        self.assertEqual(release["components"], {"nginx": "1.31.11-1"})
        self.assertEqual(release["verification"], "candidate")
        with tarfile.open(self.root / "nginx" / release["archiveUrl"].rsplit("/", 1)[1]) as tar:
            self.assertEqual(tar.getmember("prefix/bin/nginx").mode, 0o755)
            self.assertEqual(tar.extractfile("prefix/etc/nginx/mime.types").read(), b"types {}\n")
            self.assertEqual(tar.extractfile("prefix/share/nginx/html/index.html").read(), b"fixture page")
            self.assertNotIn("prefix/bin/nginx-dev-tool", tar.getnames())
            self.assertNotIn("prefix/bin/lighttpd", tar.getnames())
        self.assertFalse(bundle.runtime_path("bin/lighttpd", "nginx"))
        self.assertFalse(bundle.runtime_path("etc/lighttpd/lighttpd.conf", "nginx"))
        self.assertFalse(bundle.runtime_path("share/nginx/html/index.html", "lighttpd"))
        with self.assertRaises(ValueError):
            bundle.collect_runtime({}, [], PREFIX, self.root, "unsupported")

    def test_pure_ftpd_runtime_tools_and_isolation(self):
        for invalid in [b"not ELF", elf("x86_64")]:
            with self.assertRaises(ValueError):
                write_smoke_fixture(self.root / "invalid-ftp", "pure-ftpd", pure_pw_bytes=invalid)
        catalog = write_smoke_fixture(self.root / "ftp", "pure-ftpd")
        release = catalog["releases"][0]
        self.assertEqual(release["components"], {"pure-ftpd": "1.0.55"})
        with tarfile.open(self.root / "ftp" / release["archiveUrl"].rsplit("/", 1)[1]) as tar:
            for name in ["pure-ftpd", "pure-pw"]:
                self.assertEqual(tar.getmember("prefix/bin/" + name).mode, 0o755)
            self.assertIn("prefix/etc/pure-ftpd.conf", tar.getnames())
            self.assertNotIn("prefix/bin/pure-config.pl", tar.getnames())
        for name in ["bin/pure-pw", "etc/pure-ftpd.conf"]:
            self.assertFalse(bundle.runtime_path(name, "nginx"))
        self.assertFalse(bundle.runtime_path("etc/pure-ftpd/unaudited", "pure-ftpd"))
        modes = self.root / "modes.tar.gz"
        bundle.write_tar(modes, {"prefix/bin/allowed": b"a", "prefix/bin/other": b"b"}, {"prefix/bin/allowed"})
        with tarfile.open(modes) as tar:
            self.assertEqual(tar.getmember("prefix/bin/allowed").mode, 0o755)
            self.assertEqual(tar.getmember("prefix/bin/other").mode, 0o644)
        package = bundle.read_deb(make_deb(self.root, name="pure-ftpd", version="1.0.55", entries={
            BAKED + "/bin/pure-ftpd": elf(), BAKED + "/share/doc/pure-ftpd/copyright": b"ISC"}))
        with self.assertRaisesRegex(ValueError, "missing pure-pw"):
            bundle.collect_runtime({"pure-ftpd": package}, ["pure-ftpd"], PREFIX, self.root, "pure-ftpd")

    def test_apache_subpackage_mapping_modules_and_epoch(self):
        catalog = write_smoke_fixture(self.root / "apache", "apache2")
        release = catalog["releases"][0]
        self.assertEqual(release["packageVersion"], "1:2.4.72-1")
        self.assertNotIn(":", release["id"])
        self.assertNotIn(":", release["archiveUrl"].removeprefix("https:"))
        with tarfile.open(self.root / "apache" / release["archiveUrl"].rsplit("/", 1)[1]) as tar:
            self.assertEqual(tar.getmember("prefix/bin/httpd").mode, 0o755)
            self.assertIn("prefix/libexec/apache2/mod_proxy_fcgi.so", tar.getnames())
            self.assertNotIn("prefix/bin/apachectl", tar.getnames())
            self.assertNotIn("prefix/libexec/apache2/libdummy-mod_proxy.so", tar.getnames())
            manifest = json.load(tar.extractfile("bundle.json"))
            self.assertEqual(set(manifest["packages"]), {"apache2", "libuuid"})
        with tarfile.open(self.root / "apache/source-recipes.tar.gz") as tar:
            self.assertIn("recipes/util-linux/build.sh", tar.getnames())
            self.assertNotIn("recipes/libuuid/build.sh", tar.getnames())
        for invalid in [b"not ELF", elf("x86_64")]:
            with self.assertRaises(ValueError):
                write_smoke_fixture(self.root / "bad-apache", "apache2", apache_dso_bytes=invalid)
        for source, version in [("libuuid", "2.42.4-1"), ("util-linux", "0")]:
            pins = {"apache2": {"source": "apache2", "version": "1:2.4.72-1"},
                    "libuuid": {"source": source, "version": version}}
            with self.assertRaises(ValueError):
                write_smoke_fixture(self.root / "bad-mapping", "apache2", target_pins=pins)
        package = bundle.read_deb(make_deb(self.root, name="apache2", version="1:2.4.72-1", entries={
            BAKED + "/bin/httpd": elf(), BAKED + "/share/doc/apache2/copyright": b"fixture"}))
        with self.assertRaisesRegex(ValueError, "missing Apache runtime"):
            bundle.collect_runtime({"apache2": package}, ["apache2"], PREFIX, self.root, "apache2")

    def test_elf_architecture(self):
        bundle.check_elf(elf(), "aarch64")
        with self.assertRaises(ValueError):
            bundle.check_elf(elf(), "arm")

    def test_elf_complete_header_and_ident_version(self):
        for arch in bundle.ARCHES:
            valid = elf(arch)
            bundle.check_elf(valid, arch)
            self.assertEqual(len(valid), 64 if arch in ("aarch64", "x86_64") else 52)
            for invalid in [valid[:-1], valid[:20], valid[:6] + b"\x00" + valid[7:],
                            valid[:6] + b"\x02" + valid[7:]]:
                with self.subTest(arch=arch, size=len(invalid)), self.assertRaises(ValueError):
                    bundle.check_elf(invalid, arch)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--write-smoke-fixture"]:
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("--write-smoke-fixture", type=Path, required=True)
        parser.add_argument("--component", choices=SMOKE_COMPONENTS, default="lighttpd")
        args = parser.parse_args()
        destination = args.write_smoke_fixture
        write_smoke_fixture(destination, args.component)
        print(destination / "catalog-fragment.json")
    else:
        unittest.main()
