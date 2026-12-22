# Contributing to SimpleArch Content

Thanks for helping. This repo is the **content** for
[simplearch.live](https://simplearch.live): package categories
(`categories/*.json`), the pre-install guide (`guides/simplearch-guide/`),
and the package submission template (`package-template/`). There is no
website code here.

**Two ways to contribute to SimpleArch:**

| You want to change… | Go to |
| --- | --- |
| Packages, categories, guide text/screenshots | **This repo** |
| Selector UI, script generation, API, tests, deploy | [snowfox-rubait/simplearch](https://github.com/snowfox-rubait/simplearch) |

## Before you open a PR

1. **New package?** Follow [`package-template/README.md`](package-template/README.md):
   exact pacman/AUR package name, correct category, honest pros/cons.
2. **New category?** Add `categories/NN-<id>.json` where `<id>` matches the
   file's `"id"` field and `NN` sets display order. Copy the shape of an
   existing category file.
3. **Guide change?** Kebab-case media filenames, relative references from
   `index.html`, reasonably sized screenshots.
4. **Validate:**

   ```bash
   python3 scripts/validate.py
   ```

   CI runs the same validator on every PR; a red check means the content
   would break the site build, so fix it in the PR rather than asking for
   an exception.

## Pull requests

- Branch from `main`, one logical change per PR, link the issue if any.
- Merging to `main` auto-deploys to simplearch.live — PRs should be
  merge-ready, not work-in-progress dumps (use a draft PR for those).
- If your change needs a new catalog field the website doesn't support
  yet, say so in the PR: the website change lands first in
  [simplearch](https://github.com/snowfox-rubait/simplearch), then this
  content change.

## Reporting / requesting

- Add / edit / remove a catalog entry: use the issue forms here
  (**Add software**, **Edit entry**, **Request removal**) — one
  operation per submission. Screenshots/icons are encouraged, never
  required; only submit media you made or that is licensed for reuse.
- New category proposals: open an issue describing the need. Categories
  carry phase/selection/script semantics, so they are maintainer
  design, not direct additions.
- Website bugs (selector, generated script, delivery): open them in
  [simplearch](https://github.com/snowfox-rubait/simplearch/issues).
