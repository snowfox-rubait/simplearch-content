#!/usr/bin/env python3
"""Offline tests for scripts/verify_tokens.py (stdlib unittest only).

No network: a small sync DB tarball is built in memory and the AUR
answer is a fixed set, so CI proves the logic even when the mirror or
the AUR is down. The live check is verify_tokens.py itself.
Run: python3 -B scripts/test_verify_tokens.py
"""
import io
import json
import shutil
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_tokens as vt  # noqa: E402


def fake_db(packages):
    """Build a sync DB tarball: packages = {dir: desc text}."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for dirname, desc in packages.items():
            info = tarfile.TarInfo(f"{dirname}/")
            info.type = tarfile.DIRTYPE
            tar.addfile(info)
            data = desc.encode()
            info = tarfile.TarInfo(f"{dirname}/desc")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    buf.seek(0)
    return buf


DB = {
    "gnome-shell-49.0-1": "%NAME%\ngnome-shell\n\n%GROUPS%\ngnome\n\n",
    "rofi-2.0.0-1": "%NAME%\nrofi\n\n%PROVIDES%\nrofi-wayland=2.0.0\n\n",
    "awww-0.11-1": "%NAME%\nawww\n\n%PROVIDES%\nswww\nlibawww.so=1-64\n\n",
    "thunar-4.20-1": "%NAME%\nthunar\n\n%GROUPS%\nxfce4\n\n",
    "firefox-140-1": "%NAME%\nfirefox\n\n%DESC%\nweb browser\n\n",
}
AUR = {"paru", "yay", "brave-bin"}


class ParseSyncDb(unittest.TestCase):
    def test_names_provides_groups(self):
        names, provides, groups = vt.parse_sync_db(fake_db(DB))
        self.assertEqual(names, {"gnome-shell", "rofi", "awww", "thunar",
                                 "firefox"})
        # Versions and sonames are cut at '='.
        self.assertEqual(provides, {"rofi-wayland", "swww", "libawww.so"})
        self.assertEqual(groups, {"gnome", "xfce4"})


class Check(unittest.TestCase):
    def setUp(self):
        self.repo_sets = vt.parse_sync_db(fake_db(DB))

    def errs(self, *tokens):
        return vt.check([("f.json: package 'x'", t, s) for t, s in tokens],
                        self.repo_sets, AUR)

    def test_names_groups_provides_and_aur_pass(self):
        # gnome/xfce4 are groups, rofi-wayland/swww provides (#15).
        self.assertEqual(self.errs(
            ("firefox", "repo"), ("gnome", "repo"), ("xfce4", "repo"),
            ("rofi-wayland", "repo"), ("swww", "repo"), ("paru", "aur")), [])

    def test_repo_token_only_on_aur_is_a_mismatch(self):
        [e] = self.errs(("yay", "repo"))
        self.assertIn("f.json: package 'x'", e)
        self.assertIn("'yay'", e)
        self.assertIn("only on the AUR (source mismatch)", e)

    def test_aur_token_in_repos_is_a_mismatch(self):
        for token in ("firefox", "swww", "gnome"):
            with self.subTest(token=token):
                [e] = self.errs((token, "aur"))
                self.assertIn("in the official repos (source mismatch)", e)

    def test_aur_token_also_on_aur_still_fails_if_in_repos(self):
        [e] = vt.check([("w", "firefox", "aur")], self.repo_sets,
                       AUR | {"firefox"})
        self.assertIn("source mismatch", e)

    def test_invented_tokens_fail_both_sources(self):
        errs = self.errs(("no-such-pkg", "repo"), ("no-such-pkg", "aur"))
        self.assertEqual(len(errs), 2)
        for e in errs:
            self.assertIn("'no-such-pkg'", e)
            self.assertNotIn("mismatch", e)


class CollectTokens(unittest.TestCase):
    """Tokens from the catalog, and the selector-concept allowlist."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for f in vt.CATEGORIES.glob("*.json"):
            shutil.copy(f, self.tmp / f.name)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, name, change):
        path = next(self.tmp.glob(f"*-{name}.json"))
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_real_catalog_has_no_allowlist_errors(self):
        tokens, errors = vt.collect_tokens(self.tmp)
        self.assertEqual(errors, [])
        got = {t for _, t, _ in tokens}
        self.assertTrue(got)
        self.assertFalse(got & set(vt.PLACEHOLDER_PACKAGE_NAMES))

    def test_extra_packages_keep_their_own_source(self):
        def add(data):
            data["packages"][0]["extraPackages"] = [
                {"name": "extra-one", "source": "aur"}]
        self.edit("terminal", add)
        tokens, _ = vt.collect_tokens(self.tmp)
        self.assertIn("aur", {s for _, t, s in tokens if t == "extra-one"})

    def test_new_concept_entry_fails_until_allowlisted(self):
        def add(data):
            data["packages"].append({
                "id": "mode-9-new", "name": "Mode 9", "source": "repo",
                "packageName": "brand-new-concept", "description": "x"})
        self.edit("installation-mode", add)
        _, errors = vt.collect_tokens(self.tmp)
        self.assertEqual(len(errors), 1)
        self.assertIn("'mode-9-new'", errors[0])
        self.assertIn("SELECTOR_CONCEPT_IDS", errors[0])

    def test_placeholder_token_outside_concept_category_fails(self):
        def add(data):
            data["packages"][0]["packageName"] = "none"
        self.edit("terminal", add)
        _, errors = vt.collect_tokens(self.tmp)
        self.assertEqual(len(errors), 1)
        self.assertIn("selector-concept entry", errors[0])

    def test_removed_concept_entry_makes_allowlist_stale(self):
        def drop(data):
            data["packages"] = [p for p in data["packages"]
                                if p["id"] != "no-dm"]
        self.edit("display-manager", drop)
        _, errors = vt.collect_tokens(self.tmp)
        self.assertEqual(len(errors), 1)
        self.assertIn("'no-dm' is not in the catalog", errors[0])


class Unreachable(unittest.TestCase):
    """A network or mirror failure exits 2, never 1 and never 0."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = vt.CACHE_ROOT, vt.ARCH_MIRROR
        vt.CACHE_ROOT = self.tmp
        # Port 9 (discard) on localhost: refused at once, no real network.
        vt.ARCH_MIRROR = "http://127.0.0.1:9"

    def tearDown(self):
        vt.CACHE_ROOT, vt.ARCH_MIRROR = self.saved
        shutil.rmtree(self.tmp)

    def run_main(self):
        out, real = io.StringIO(), sys.stdout
        sys.stdout = out
        try:
            return vt.main(), out.getvalue()
        finally:
            sys.stdout = real

    def test_unreachable_mirror_exits_2(self):
        code, out = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("UNREACHABLE", out)
        self.assertIn("127.0.0.1:9", out)

    def test_unreadable_cached_db_exits_2_and_is_dropped(self):
        # e.g. a captive portal page saved as core.db
        today = vt.datetime.datetime.now(
            vt.datetime.timezone.utc).strftime("%Y-%m-%d")
        bad = self.tmp / today / "core.db"
        bad.parent.mkdir()
        bad.write_bytes(b"<html>captive portal</html>")
        code, out = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("not a readable sync DB", out)
        self.assertFalse(bad.exists())


if __name__ == "__main__":
    unittest.main()
