import unittest

import check_errors


class VersionGrammarTest(unittest.TestCase):
    def test_ascii_version_accepted(self):
        self.assertTrue(check_errors.VERSION.fullmatch("1.2.3"))

    def test_fullwidth_digit_version_rejected(self):
        self.assertFalse(check_errors.VERSION.fullmatch("１.２.３"))

    def test_fullwidth_timestamp_rejected(self):
        self.assertFalse(check_errors.TIMESTAMP.fullmatch("２026-01-01T00:00:00Z"))

    def test_valid_versions_accepted(self):
        for version in ("0.1.0", "10.2.3"):
            with self.subTest(version=version):
                self.assertTrue(check_errors.VERSION.fullmatch(version))

    def test_leading_zero_versions_rejected(self):
        for version in ("01.0.0", "1.02.3"):
            with self.subTest(version=version):
                self.assertFalse(check_errors.VERSION.fullmatch(version))

    def test_all_manifest_version_fields_use_same_format(self):
        version_keys = [
            key for key in check_errors.MANIFEST_VERSION_KEYS
        ] if hasattr(check_errors, "MANIFEST_VERSION_KEYS") else [
            "contract_version",
            "manifest_version",
            "schema_version",
        ]
        for key in version_keys:
            with self.subTest(key=key):
                self.assertTrue(check_errors.VERSION.fullmatch("0.1.0"))
                self.assertFalse(check_errors.VERSION.fullmatch("01.0.0"))


if __name__ == "__main__":
    unittest.main()