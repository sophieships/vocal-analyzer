# Vocal Analyzer — design system: app shell (Session 0, §6)

Part of the Session 0 design system; [DESIGN.md](DESIGN.md) is the index.

## 6. App shell

**Wordmark and icon.** "Vocal Analyzer" in the text face at 600, −0.01 em. The icon is three rounded bars in accent.on on an ink rounded square (radius 9/32; white bars on near-black in dark, the reverse in light): a value with its band either side — the band-scale, not a waveform. It works at 16 px.

**Desktop (1280).** Header 64 px: wordmark, then Home · Studio · Practice as text links with the link underline (`--underline-thickness` at `--underline-offset`) in ink on the current one, which also carries `aria-current="page"` (none is current on Settings, which the gear opens); at the right, the theme toggle (sun/moon icon button) and Settings (gear). Practice is reached from the nav and from the "Next" card on Home — there is no second header button. Page frame: content max 1120 px, gutters 80 at 1280 (32 below 1024), a 12-column grid with 24 px gaps. Vertical rhythm: 32 px from header to first section, 40 between sections, 56 between the three standings, 24 between cards, 20–22 inside cards, 4 px base. Home's standings are one instrument in one row on the page, the trend sits on the page beside the Next card, and the recordings are rows.

**Phone (390).** Header 56 px: wordmark at the left, theme toggle at the right. It has four states (`data-state` on `.va-header`):

- **Rest:** wordmark and theme toggle.
- **Scrolled:** once the page's `h1` passes under the header, 48 px on `--surface-1` with the page name in place of the wordmark.
- **Back:** a sub-page (Studio's reading, a Settings sub-page) shows a chevron with the parent's name ("Library"), the sub-page's title, and at most two trailing icon actions. The button is named "Back to <parent>"; under 20 rem of header the parent's name hides and the chevron stays.
- **Running:** Practice puts the exercise and feedback chips in the header's slot; the wordmark and the toggle give way to them.

The states are set through `shell.setBack()` and `shell.setHeaderSlot()` (`web/app/shell.ts`); a slot wins over Back, and Back over Scrolled. The three standings stack on the page with 22 px between them; Next is a card below. Bottom tab bar 84 px (plus safe area): Home · Studio · **centre circle** · Settings (Session 5, SYSTEM-STATES.md §5). The centre circle is a raised 60 px ink circle: it reads Practice and opens Practice on Home, Studio and Settings, and reads Start on Practice, where it is Practice's Start: on phones Practice draws no Start of its own. A surface sets the circle with `shell.setActionCircle({label, name?, icon, onActivate})`. Gutters 16; cards full width; one column. While a take runs, the tab bar is replaced by the transport (elapsed time, a 72 px Stop, the input level and "Recording") and the header reduces to the exercise as a label and the feedback chip — chrome recedes.

**Theme.** Follows the system by default; the toggle in the header overrides and the choice also lives in Settings › Display. Settings is the gear at the top right on desktop and the Settings tab on phones; it opens as a page (desktop) or full-height sheet (phone) with Targets first.

**Help and Benchmarks.** Both are rows in Settings → More settings (phone) and in the desktop Settings index; Benchmarks shows only in the installed app, which serves them. The app has no footer (Sophie, 2026-10-24 on #899). The browser build's "Source code and licenses" and "Notices" links, which its licence requires on every page, are a caption line at the end of every page (`#release-links`), not a footer.

**Offline chip.** While the browser reports no connection, a neutral "Offline" chip with the wifi-off icon sits before the theme toggle, on both sizes. Pressing it dispatches `va-offline-notice` so the offline notice can open again.
