# Design QA

## Comparison setup

- Source visual truth:
  - local visual reference
  - local visual reference
- Browser-rendered implementation:
  - `output/design-qa/ipad-day-1024x768.png`
  - `output/design-qa/ipad-night-1024x768.png`
  - `output/design-qa/mobile-day-sheet-390x844.png`
  - `output/design-qa/ipad-album-empty-1024x768.png`
- Combined comparison evidence:
  - `output/design-qa/ipad-day-comparison.png`
  - `output/design-qa/mobile-sheet-comparison.png`
- Viewports: old base iPad landscape at 1024 × 768 CSS px; phone at 390 × 844 CSS px.
- Pixel normalization:
  - iPad source 1448 × 1086 was fit to 1024 × 768 for comparison.
  - Mobile source 853 × 1844 was fit to 390 × 844 for comparison.
  - Implementation captures were already 1:1 CSS-pixel captures at 1024 × 768 and 390 × 844.
- States: bright dashboard, night dashboard, open milk-record sheet, and iPad album empty state.
- Product constraint: the generated images were used as visual direction. Per user instruction, the running 8001 dashboard structure remained the implementation baseline rather than being replaced by the concept layout.

## Findings

No actionable P0, P1, or P2 findings remain.

- [P3] Quick-action density can leave calm unused space when an account has only four actions.
  - Location: iPad dashboard `.dashboard-quick-actions`.
  - Evidence: the source concept assumes a denser action/status composition; the implementation preserves the 8001 card groups and becomes intentionally quieter with only four defaults.
  - Impact: visual balance only; all primary information and controls remain above the fold.
  - Follow-up: consider an adaptive 2 × 2 layout only when the saved action count is exactly four.

- [P3] Local fake feeding data produces unconventional recent-amount presets.
  - Location: mobile milk sheet `.quick-record-options`.
  - Evidence: the local QA database generated values such as `1.2` and `0.1`; the 8001 account uses practical configured values such as 170 and 210 ml.
  - Impact: QA-fixture presentation only, not a production UI defect.
  - Follow-up: add realistic bottle amounts to a dedicated visual-fixture command.

## Required fidelity surfaces

- Fonts and typography: system/PingFang stack, optical weight hierarchy, tabular numeric metrics, wrapping, and small-label legibility are consistent across day/night. No truncation was found in the 1024 × 768 primary state.
- Spacing and layout rhythm: the existing 8001 rail/main/timeline proportions remain intact. Touch targets are 48 px or larger, card gaps stay within 8–16 px, and both iPad themes fit without page-level horizontal overflow.
- Colors and tokens: warm ivory day surfaces and deep blue-gray night surfaces use shared semantic feeding/sleep/diaper/medication accents. Expensive blur was removed from the primary dashboard and album surfaces.
- Image quality and asset fidelity: existing uploaded photos remain real image assets with object-position focal points. The local dataset had no album photos, so the empty state was verified; the populated asymmetric gallery still needs a production-content smoke check after deployment.
- Copy and content: auto day/night state is visible, save/error/undo copy is concise, and the album empty state is warmer without obscuring the admin-upload path.

## Full-view comparison evidence

The combined iPad comparison confirms that the implementation intentionally retains the 8001 information architecture while adopting the source direction's warm canvas, semantic card accents, visible mode status, labeled touch rail, and calmer elevation. Essential content remains above the fold at 1024 × 768.

## Focused-region comparison evidence

The combined mobile-sheet comparison verifies the most interaction-sensitive region: bottom anchoring, drag handle, visible close action, thumb-zone submit button, 48 px controls, dimmed context, and retained card hierarchy. Native select and datetime controls are intentional for older-iPad/mobile reliability.

## Interaction and runtime checks

- Opened the milk sheet from the iPad quick card and the phone's center action.
- Saved a 180 ml record without navigation; confirmed the dialog closed, URL stayed unchanged, summary changed to 180 ml, and the new timeline row appeared.
- Confirmed the short-lived undo response with backend coverage.
- Verified phone bottom navigation, visible close control, outside-tap handling, and pointer-based downward dismissal support.
- Verified bright and night rendering at 1024 × 768.
- Browser console errors checked: none.

## Comparison history

- Initial P2: saved 8001 shortcuts such as formula and wet-diaper actions did not map to any dialog, so taps appeared inert.
  - Fix: normalized saved action kinds to dialog kinds and added preset amount/type/name/diaper values.
  - Post-fix evidence: iPad and mobile quick actions open the correct sheet; backend/template tests cover the mapping.
- Initial P2: successful quick records navigated/reloaded the whole page.
  - Fix: added JSON success responses, local dashboard-fragment refresh, a signed two-minute undo action, and an inline toast.
  - Post-fix evidence: the browser remained on the same URL while summary and timeline updated in place.
- Initial P2: the phone used a centered modal and drawer-first navigation.
  - Fix: added a touch bottom bar and mobile bottom-sheet presentation with a visible close button, drag handle, safe-area padding, and pointer dismissal.
  - Post-fix evidence: `mobile-day-sheet-390x844.png`.
- Initial P2: the iPad album empty state used a full-screen gradient/glass treatment and lacked album-page hierarchy.
  - Fix: added a dedicated album header, month/count context, asymmetric real-photo grid, warm empty card, and data summary footer without blur.
  - Post-fix evidence: `ipad-album-empty-1024x768.png`.

## Implementation checklist

- [x] Preserve the 8001 dashboard structure.
- [x] Support old base iPad landscape at 1024 × 768.
- [x] Keep day/night automatic mode behavior and expose current state.
- [x] Make primary controls touch-first and at least 48 px.
- [x] Remove full-page refresh from quick-record saves.
- [x] Add signed, short-lived undo.
- [x] Add phone bottom navigation and bottom sheets.
- [x] Add an iPad-only album home and warm empty state.
- [x] Check browser console and responsive captures.
- [ ] Recheck the populated album mosaic with real 8001 photos after an explicitly approved test deployment.

## Follow-up polish

- Add a stable visual-fixture dataset with realistic feeding volumes and three album photos.
- Consider an exact-four-actions modifier for a balanced 2 × 2 iPad quick grid.

final result: passed
