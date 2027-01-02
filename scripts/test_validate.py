#!/usr/bin/env python3
"""Mutation tests for scripts/validate.py (stdlib unittest only).

Each test copies one real category into a temporary folder, breaks one
field, and checks that validate_categories() reports it by name.
Run: python3 scripts/test_validate.py
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate  # noqa: E402


def first_category():
    """Return the path of the first category file in the real catalog."""
    return sorted(validate.CATEGORIES.glob("*.json"))[0]


class ServiceTokens(unittest.TestCase):
    """`services` / `userServices` must be plain systemd unit names (#51)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = first_category()
        self.dst = self.tmp / self.src.name
        shutil.copy(self.src, self.dst)
        self.real_categories = validate.CATEGORIES
        validate.CATEGORIES = self.tmp
        validate.errors.clear()

    def tearDown(self):
        validate.CATEGORIES = self.real_categories
        validate.errors.clear()
        shutil.rmtree(self.tmp)

    def set_units(self, key, value):
        """Give the first package of the copied category `key: value`."""
        data = json.loads(self.dst.read_text(encoding="utf-8"))
        data["packages"][0][key] = value
        self.dst.write_text(json.dumps(data), encoding="utf-8")
        return data["packages"][0]["id"]

    def errors_for(self, key):
        validate.validate_categories()
        return [e for e in validate.errors if key in e]

    def test_unchanged_copy_is_clean(self):
        validate.validate_categories()
        self.assertEqual(validate.errors, [])

    def test_valid_units_pass(self):
        self.set_units("services", ["NetworkManager", "sshd.service",
                                    "getty@tty1.service"])
        self.set_units("userServices", ["pipewire-pulse"])
        validate.validate_categories()
        self.assertEqual(validate.errors, [])

    def test_shell_metacharacters_fail(self):
        for key in validate.SERVICE_KEYS:
            for token in ("foo; rm -rf ~", "a$(id)", "x`id`", "-foo",
                          "a b", "a|b", "a&&b", "a\nb", "sshd\n"):
                with self.subTest(key=key, token=token):
                    validate.errors.clear()
                    pkg_id = self.set_units(key, ["ok", token])
                    found = self.errors_for(key)
                    self.assertEqual(len(found), 1, validate.errors)
                    self.assertIn(repr(token), found[0])
                    self.assertIn(repr(pkg_id), found[0])

    def test_wrong_shape_fails(self):
        for value in ("sshd", [], [3], {"a": 1}, None):
            with self.subTest(value=value):
                validate.errors.clear()
                self.set_units("services", value)
                self.assertTrue(self.errors_for("services"), value)


if __name__ == "__main__":
    unittest.main()
