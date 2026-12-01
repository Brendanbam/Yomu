# Yomu foldable optimization and stability audit

## Scope

Target the Pixel 11 Pro Fold's cover and inner displays without device-name checks or changes
to the bookshelf themes, database schema, or app identity. Keep the changes on the preview
branch until CI and runtime validation are complete. Use available window dimensions, not
physical inches, so the same behavior works in split-screen and on other foldables.

## Findings and changes

| Area | Finding / change | Verification |
| --- | --- | --- |
| Backup and sync restore | The baseline emulator run failed with a ConcurrentModificationException in BackupNotifier.showRestoreProgress while restore jobs ran concurrently. Build a fresh notification each time rather than sharing a mutable builder. | Existing restored-library emulator fixture |
| Library and navigation | The 840dp content threshold and smallest-screen classification excluded medium unfolded windows. Size navigation to the window, calculate pane minimums after the rail and divider, cap cover columns, and move inspector details to a full-screen route on folding. | Window layout tests and cover/inner/expanded emulator scenarios |
| Reader | A prior chapter's saved page index could be applied to a different chapter; chapter and page now resolve together before publishing viewer state. Preserve the requested page through viewer settings changes, and recognize near-square wide reading windows. | Reader position and layout tests; read a local chapter, move a page, resize twice, check the page indicator |
| Category appearance | Category shelf material keys contain database IDs. Remap old IDs to matching category names even for settings-only restores; skip unmapped custom IDs to avoid applying a style to an unrelated category. | Category shelf preference tests |
| Downloads and library updates | Reusing mutable notification builders could carry old actions or private manga titles into later updates. Build individual notifications, snapshot the pages for progress, preserve throttling, and respect hidden notification content on error. | Existing download tests and full project checks; live concurrent download and notification privacy checks remain manual |
| Source browsing | Explicit column settings can become too dense on a cover display or in a narrow window. Bound columns by the available grid width. | Layout tests; manual browsing with installed sources |
| Navigation lifecycle | An inspector already explicitly opened full screen must not reopen itself when Back is pressed after folding. Preserve the expanded-route state, only promote details when Home is active, and test this transition. | Emulator fold-after-expand scenario |

## Broader review and release gates

- Home, continue-reading, statistics, offline readiness, shelf classification and updater:
  retain existing behavior and tests. A populated personal library is not available for profiling.
- Database: no schema changes. Run SQLDelight migration verification and the full Gradle check.
- Security: keep existing extension signature trust checks, immutable pending intents, and
  private backup opt-in. Network security permits cleartext traffic and user-added certificates
  for source compatibility; this is an existing policy tradeoff, not a new change. Reconsider
  only with an explicit source compatibility and privacy migration plan.
- Dependencies: GitHub dependency review is enabled on the pull request; do not suppress failures.
- Live integrations: installed third-party sources, tracking-service authentication, downloads
  under network changes, and storage-provider behavior require live test accounts or a device.
- Accessibility, physical fold posture, keyboard input, system font scaling, refresh rate,
  battery usage, rapid resizing at chapter transitions, and GPU/page rendering (including WIDE
  double-page mode): test on the actual Pixel Fold, and measure rather
  than claim unmeasured performance improvements.
- Signed upgrade: verify the signing certificate and preservation of an established library
  before releasing a production APK. The CI build is not a signed-upgrade substitute.

## CI matrix

Run formatting, unit tests, SQLDelight migrations, full Gradle check, dependency review,
release APK assembly, and the emulator suite on Android 14 and Android 17 with cover (approximately 411dp), near-square
inner (approximately 768dp), and large tablet widths. The simulated sizes are approximate
window scenarios; they are not hardware posture or Pixel-specific emulator images.

Do not mark runtime or release validation successful until the workflow and its artifacts
have been inspected. Keep main and production releases unchanged until approval.
