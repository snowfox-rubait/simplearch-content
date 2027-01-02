# SimpleArch Content

The content behind [simplearch.live](https://simplearch.live): the package
catalog, the pre-install guide, and the contributor package template.

This repo holds **content only — no website code**. The website itself
(selector UI, script generator, Cloudflare Functions, deploy) lives in
[snowfox-rubait/simplearch](https://github.com/snowfox-rubait/simplearch),
which checks this repo out at build time and compiles the catalog into the
site. Merging to `main` here triggers a rebuild and redeploy of
simplearch.live, so `main` here is production content: keep it valid.

## Two ways to contribute to SimpleArch

| You want to change… | Go to |
| --- | --- |
| Packages, categories, the pre-install guide, guide screenshots | **This repo** (`simplearch-content`) |
| Selector UI, script generation, API/Functions, tests, deploy | [simplearch](https://github.com/snowfox-rubait/simplearch) (website/source) |

## What's here

- `categories/` — one JSON file per catalog category (`NN-<id>.json`,
  42 categories). Each file lists the packages offered in that category.
- `guides/simplearch-guide/` — the standalone static pre-install
  (archinstall) guide: `index.html`, `styles.css`, `app.js`, and
  `media/` screenshots.
- `package-template/` — start here to submit a new package: its
  `metadata.json` is a single package entry you paste into the target
  `categories/*.json` file, and its README documents every field and
  lists every category file.

## Adding or changing a package/category

1. Read [`package-template/README.md`](package-template/README.md) — field
   meanings, category list, and submission rules live there.
2. Edit the target file in `categories/` (or add a new `NN-<id>.json`
   category file; the number prefix sets display order and must match the
   file's `id`).
3. Validate before opening a PR:

   ```bash
   python3 scripts/validate.py
   ```

   It checks that every category parses, has the required keys, category
   and package ids are unique, no software is listed twice (duplicate
   package name, software name, or website/repo URL), filenames match
   `NN-<id>.json`, and every local file the guide references actually
   exists. CI runs the same check on every PR.

   A second check, `python3 scripts/verify_tokens.py`, needs the network:
   it confirms every `packageName` word and `extraPackages` entry exists
   where its `source` says (Arch core/extra/multilib by name, provides or
   group for `repo`; the AUR for `aur`). A package found only on the
   other side fails as a source mismatch. It runs in CI on content PRs,
   on pushes to `main` and weekly; exit 2 (log line `UNREACHABLE`) means
   the mirror or the AUR could not be reached, not a bad token.
   Selector-concept entries (installation modes, desktop architectures,
   "no display manager") are skipped through `SELECTOR_CONCEPT_IDS` in
   that script, kept in step with the app's `src/lib/installable.ts`.

Not ready to open a PR? Use the issue forms instead — **Add software**,
**Edit entry**, or **Request removal** — one operation per submission.
New categories are maintainer design; propose one in an issue rather
than adding it directly.
4. Open a PR. Once merged, the site rebuilds and redeploys automatically.

## Guide screenshots

- Screenshots live in `guides/simplearch-guide/media/`, grouped by step.
- Filenames are kebab-case (lowercase, hyphens, no spaces or `&`).
- Reference new media from `index.html` with a relative path; the
  validator fails the PR if a referenced file is missing.
- Keep images reasonably sized (the whole guide is under a megabyte);
  crop to the relevant area instead of uploading full-desktop captures
  where you can.

## Previewing locally

The guide is standalone: open `guides/simplearch-guide/index.html` in a
browser, no build needed.

To preview catalog changes in the actual selector, clone the website repo
beside this one and run it — it reads content from `../simplearch-content`
by default (override with `SIMPLEARCH_CONTENT_DIR`):

```bash
git clone https://github.com/snowfox-rubait/simplearch.git
git clone https://github.com/snowfox-rubait/simplearch-content.git
cd simplearch && npm ci && npm run dev
```

## Cross-cutting changes

If a change needs a **new catalog field** (something the website code
doesn't understand yet), the website change lands first in
[simplearch](https://github.com/snowfox-rubait/simplearch), then the
content change here uses it — never content-first.

## License

MIT — see [LICENSE](LICENSE).

<!-- Content changes merge here and redeploy simplearch.live. -->
