import { el } from './shared/dom-helpers';
import { settingRow } from './settings-row';

// More settings: Help and Benchmarks, which the header and the tab bar do not carry (the app
// has no footer). Benchmarks needs the installed build's benchmark history, so its row is
// shown there only, as the other native sections are.
export function buildMoreSection(main: HTMLElement) {
  const linkClass = "btn-ghost rounded-lg px-4 h-11 inline-flex items-center text-sm shrink-0";
  const benchmarks = settingRow("Benchmarks",
    "How the analyzer's measurements compare with recordings whose values are known.",
    el("a", { class: linkClass, text: "Open benchmarks", attrs: { href: "#benchmarks" } }));
  benchmarks.setAttribute("data-native-settings", "");
  benchmarks.hidden = true;
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("h2", { class: "kicker mb-2", text: "More settings" }),
    // A new tab, so leaving for the guide never ends a take, a recap waiting for Save or an
    // analysis running in this page.
    settingRow("Help", "The user guide: recording tips, what each measurement means, and your data.",
      el("a", { class: linkClass, text: "Open the user guide",
        attrs: { href: "/docs/", target: "_blank", rel: "noopener" } })),
    benchmarks,
  ] }));
}
