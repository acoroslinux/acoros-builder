# Release checklist

## Record what was built

Record the Git commit, base distribution, suite, architecture, installer,
desktop, init system, output format, final filename and build ID. Keep the
log, package manifest and checksum files with each result. A moving suite
can resolve different packages on a later day.

## Before building

1. Review the [configuration](configuration.md), [hook order](hooks.md)
   and [desktop eligibility](desktop-catalog.md).
2. Run the exact build command with `--validate`. Run the relevant tests
   and build the manual with warnings treated as errors.
3. Check that the selected Aurora package and corresponding source archive
   are both present. Confirm the intended greeter and desktop defaults.
4. Use a clean build for release testing. Review the build log for omitted
   optional components even when packaging succeeds.

## Boot and installation gates

| Stage | Evidence to record |
| --- | --- |
| Media | Verify SHA256 against the final file. Boot each advertised firmware mode. |
| Live session | Confirm language, keyboard, network, audio, display, Welcome and installer shortcut. |
| Login | Test logout, manual login, incorrect password, session selection and screen lock separately. |
| Install | Check the selected disk, account, locale, bootloader and optional encryption or autologin. Use disposable storage. |
| Installed system | Eject the ISO. Boot twice. Check account ownership, removal of live shortcuts and persistence of desktop settings. |
| Updates | Test disconnected and connected checks, a known pending update, notification counts and the return to zero. Test administrator cancellation. |
| Recovery | Verify snapshot coverage on a supported test layout. Record a trial boot before testing restore. |

Use [desktop validation](desktop-validation.md) and the [update test plan](update-architecture.md)
for additional checks. Report untested combinations explicitly.

## Publish documentation and downloads

Keep the ISO and the manual separate. `website/releases.json` holds the
published edition entries. Leave an unavailable edition as `null`.
For a release, enter the version, size, SHA256 and HTTPS URL for the **same**
artifact. Update `website/release-notes.html` with tested behavior and known
limitations. Verify the downloadable file against the published digest.

Build the site and manual into a fresh staging directory from the project root.

```bash
pages_dir=$(mktemp -d)
cp -a website/. "$pages_dir/"
sphinx-build -E -W -b html -d "$pages_dir-doctrees" docs "$pages_dir/docs"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$pages_dir"
```

Visit `http://127.0.0.1:8000/` and `http://127.0.0.1:8000/docs/`.
Check the Downloads, First steps and Release notes links, manual search,
light and dark modes and a narrow screen. Stop the local server with Ctrl+C.
Publish the reviewed tree including `.nojekyll` to the Pages branch.
Keep source changes on `main` and preserve existing site files on `gh-pages`.
Check that the project and documentation links in Welcome resolve after
publication.
