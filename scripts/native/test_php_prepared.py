#!/usr/bin/env python3
"""Prepared-source authentication checks; no target compilation/execution."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import php_prepared
from test_php_payload import PREPARED, PREPARED_PROVENANCE


@unittest.skipUnless(PREPARED.is_dir() and PREPARED_PROVENANCE.is_file(),
                     "independent prepared checkout/provenance required")
class PreparedSourceTests(unittest.TestCase):
    def setUp(self):
        self.provenance = json.loads(PREPARED_PROVENANCE.read_text())

    def test_actual_prepared_sources_replay_without_modifying_checkout(self):
        before = (PREPARED / "packages/php/build.sh").read_bytes()
        with mock.patch.dict(os.environ, {"GIT_DIR": "/wrong", "GIT_WORK_TREE": "/wrong"}):
            php_prepared.validate_prepared_profile(PREPARED, self.provenance)
        self.assertEqual(before, (PREPARED / "packages/php/build.sh").read_bytes())

    def test_missing_or_forged_metadata_fails_closed(self):
        keys = ("profile", "termuxCommit", "recipeSha256", "sourceRoot", "sourceRoots", "runtimeRoots",
                "originalSourceRecipeSha256", "sourceRecipeSha256", "auxiliaryRecipeFiles",
                "auxiliaryRecipeSha256", "sourceVariants", "buildOrders", "patchedFilesSha256", "sourceOfferComplete")
        for key in keys:
            bad = copy.deepcopy(self.provenance)
            del bad[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                php_prepared.validate_prepared_profile(PREPARED, bad)
        for key, value in (("termuxCommit", "0" * 40), ("recipeSha256", "0" * 64),
                           ("sourceRoots", ["php"]), ("runtimeRoots", ["php-fpm"]),
                           ("auxiliaryRecipeSha256", {}), ("sourceVariants", {}),
                           ("sourceRecipeSha256", {"php": "0" * 64}), ("sourceOfferComplete", True)):
            bad = dict(self.provenance, **{key: value})
            with self.subTest(changed=key), self.assertRaises(ValueError):
                php_prepared.validate_prepared_profile(PREPARED, bad)

    def test_changed_actual_tree_cannot_be_authorized_by_forged_after_hash(self):
        # Simulate post-prepare drift at the read boundary without changing the
        # shared real tree; expected originals/transform bytes remain unmocked.
        real = php_prepared.php_profile._recipe_digest
        def changed(directory):
            if directory == PREPARED / "packages/zlib":
                return "0" * 64
            return real(directory)
        with mock.patch.object(php_prepared.php_profile, "_recipe_digest", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "differs from independent replay: zlib"):
                php_prepared.validate_prepared_profile(PREPARED, self.provenance)
            bad = copy.deepcopy(self.provenance)
            bad["sourceRecipeSha256"]["zlib"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "transformed recipe evidence mismatch"):
                php_prepared.validate_prepared_profile(PREPARED, bad)

    def test_framework_guard_drift_and_caller_rehash_cannot_bypass_replay(self):
        real = Path.read_bytes
        path = PREPARED / "scripts/build/termux_step_get_dependencies.sh"
        def changed(file):
            return b"# disabled guard\n" if file == path else real(file)
        with mock.patch.object(Path, "read_bytes", changed):
            with self.assertRaisesRegex(ValueError, "framework differs from replay"):
                php_prepared.validate_prepared_profile(PREPARED, self.provenance)

    def test_new_source_collector_drift_and_forged_hash_are_rejected(self):
        real = Path.read_bytes
        target = PREPARED / "packages/librav1e/nekoport-cargo-source-offer.py"
        def changed(path):
            return real(path) + b"\n# unreviewed collector\n" if path == target else real(path)
        with mock.patch.object(Path, "read_bytes", changed):
            with self.assertRaisesRegex(ValueError, "differs from independent replay: librav1e"):
                php_prepared.validate_prepared_profile(PREPARED, self.provenance)
            bad = copy.deepcopy(self.provenance)
            bad["sourceRecipeSha256"]["librav1e"] = php_prepared.php_profile._recipe_digest(
                PREPARED / "packages/librav1e")
            with self.assertRaisesRegex(ValueError, "transformed recipe evidence mismatch"):
                php_prepared.validate_prepared_profile(PREPARED, bad)


if __name__ == "__main__":
    unittest.main()
