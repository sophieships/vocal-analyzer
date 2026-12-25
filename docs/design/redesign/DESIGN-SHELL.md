# Vocal Analyzer — design system: app shell (Session 0, §6)

Part of the Session 0 design system; [Design system](DESIGN.md) is the index.

## 6. App shell

**Wordmark and icon.** "Vocal Analyzer" in the text face at 600, −0.01 em. The icon is three rounded bars in accent.on on an ink rounded square (radius 9/32; white bars on near-black in dark, the reverse in light): a value with its band either side — the band-scale, not a waveform. It works at 16 px.

**Pages and routes (29 Oct 2026).** Four pages: Practice (`#practice`, the page the app opens on), Recordings (`#recordings` is the library, `#recordings/<id>` one reading, `#recordings/<a>/vs/<b>` Compare), Progress (`#progress`, the trend) and Settings (`#settings`). Benchmarks (`#benchmarks`) is reached by its URL and from Settings in the installed app. Old links still open: `#studio` and `#analyze`, with their argument, are rewritten to `#recordings` and `#home` to `#practice`, in place, so Back never returns to them; a URL with no hash is rewritten to `#practice` the same way, so the address always names the page. Home is gone: its trend is the Progress page ([Progress](PROGRESS.md)), its rows are the Recordings library, and its goal question for someone on the old feminine default is a notice above the library.

A page chosen from the sidebar, the tab bar or the brand opens at its top, and pressing the current page's own link returns to the top, both at once, without a scroll animation; Recordings opens its library, and the rail beside a reading, at the top. The focus stays on the link. Browser Back returns to the place the page was left at, and the phone header's Back to the library's ([Recordings library](LIBRARY.md)).

The browser tab starts with the page name, followed by ` | Vocal Analyzer`.
A reading uses "Analysis" and a comparison uses "Compare".

**Sidebar (640 px and wider).** An aside at the left edge, the height of the viewport: the brand (icon and wordmark, a link to Practice), then a navigation landmark named "Main" with a link to each of the four pages, each a 24 px icon with its label, then at the foot Help (opens `/docs/` in a new tab), the Offline chip and the theme toggle. The current page's link carries `aria-current="page"`, and only one does. There is no header on these widths; each page's `h1` names it. Two widths, both from `--sidebar-w`:

- **Expanded, 240 px,** from 1280 px: icons with labels.
- **Collapsed, 64 px,** from 640 to 1279 px, and at every width while a take runs: from Start until Stop (decision 6; the maintainer, 4 Nov 2026: the recap keeps the sidebar expanded, as every other page has it from 1280 px; it was collapsed until the recap was saved or discarded from 29 Oct 2026). Collapsed, the labels are not drawn (a container query on the sidebar's own width) and every link keeps its name for assistive technology.

The body's left padding is the sidebar's width, so each page starts beside it. A page keeps the shared content frame (`--content-max`, 1120 px) unless its spec widens it: from 1024 px the reading spans the width beside its library rail, and from 640 px Practice's recap spans the width between the sidebar and Practice's side inset (Practice screens §Recap). Every control in the sidebar is at least 44 px tall, and its links are 1 rem, capped at 20 px, so a larger browser text size enlarges them without breaking the column. Between 640 and 1279 px the pages use their desktop layout (the specs' "desktop" starts at 640 px) beside the 64 px sidebar.

**Header/Phone (under 640 px).** 56 px: wordmark at the left, theme toggle at the right. It has four states:

- **Rest:** wordmark and theme toggle.
- **Scrolled:** once the page's `h1` passes under the header, 48 px on `--surface-1` with the page name in place of the wordmark.
- **Back:** a sub-page (a reading in Recordings, a Settings sub-page) shows a chevron with the parent's name ("Recordings"), the sub-page's title, and at most two trailing icon actions. The button is named "Back to <parent>"; under 20 rem of header the parent's name hides and the chevron stays.
- **Running:** Practice puts the exercise and feedback chips in the header's slot; the wordmark and the toggle give way to them.

Running takes priority over Back, and Back over Scrolled. Tab bar at the bottom is a navigation landmark named "Main", 84 px tall plus the safe area. Its links are Practice · Recordings · Progress · Settings, four equal links, each an icon over its label and at least 44 px, the current one with `aria-current="page"`. The center action circle of Session 5 is gone (the maintainer, 29 Oct 2026): Practice draws its own Start in its transport, in the page at Idle, and while a take runs the transport takes the tab bar's place (elapsed time, a 72 px Stop, the input level and "Recording") and the header reduces to the exercise as a label and the feedback chip — chrome recedes. Gutters 16; cards full width; one column.

**Theme.** Follows the system by default. The toggle (in the sidebar's foot, or the phone header) switches between dark and light; a switch to the device's own theme follows the system again (the maintainer, 3 Nov 2026). Settings › Display holds the three choices, System, Dark and Light. Settings is a page of its own on every width, reached from the sidebar or the Settings tab, with Targets first.

**Help, Privacy and Benchmarks.** Help is in the sidebar's foot and a row in Settings (More settings on phones, the desktop index); Privacy, the guide's privacy page, is the row after it; Benchmarks is a row in Settings and shows only in the installed app, which serves them. The app has no footer (the maintainer, 2026-10-24). The browser build's "Source code and licenses" and "Notices" links, which its license requires on every page, are a caption line at the end of every page (`#release-links`), not a footer.

**Offline chip.** While the browser reports no connection, a neutral "Offline" chip with the wifi-off icon sits before the theme toggle, in the sidebar's foot and in the phone header. Pressing it reopens the Offline Notice.
