# AçorOS website

This directory contains the static site. It has no build dependencies.

Preview from the builder checkout with `python3 -m http.server 8000 --directory website`
and open `http://localhost:8000/`.

For GitHub Pages in the builder repository, place the contents of this
directory, including `.nojekyll`, at the root of the `gh-pages` branch. In
**Settings → Pages**, select **Deploy from a branch**, `gh-pages`, and
**/(root)**. Confirm the published URL in Pages settings before updating the
builder's Welcome links.

Update `releases.json` when an edition is published. Each edition is either
`null` or an object with the following fields:

- `version` contains the public release version.
- `size` contains the size of the ISO as shown to visitors.
- `sha256` contains the 64 hexadecimal characters from the ISO's checksum.
- `url` contains the HTTPS download URL for that exact ISO.

Update `release-notes.html` for the same release. The ISO download host can
change independently from the website.

The builder already sets `HOME_URL` and `DOCUMENTATION_URL` in
`configs/customization/branding.json`. Check those URLs when deploying.
The manual reads artwork directly from `website/assets/`. The standalone
website preview does not include the generated manual. Use the combined
preview below to test all links.

## Publishing the HTML manual

The website's `first-steps.html` is the guide for new desktop users. Publish
the Sphinx builder manual under `docs/` on the same `gh-pages` branch. From
the builder checkout, assemble both in a fresh staging directory:

```bash
pages_dir=$(mktemp -d)
cp -a website/. "$pages_dir/"
sphinx-build -W -b html -d "$pages_dir-doctrees" docs "$pages_dir/docs"
python3 tools/check-manual.py "$pages_dir"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$pages_dir"
```

The staging directory should contain both `index.html` and
`docs/index.html`. Keep `.nojekyll` at the root so Pages serves Sphinx
directories such as `docs/_static/`. Publish the staged tree together so
website updates preserve the manual and manual updates preserve the website.

The Atlantic Coast image and AçorOS mark come from the builder's Atlantic
artwork. The Cinnamon and XFCE screenshots come from the project's live
ISO previews.
