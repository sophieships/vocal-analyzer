import { el, errorMessage } from './shared/dom-helpers';
import { application } from './application/bootstrap';

// Someone who never chose a goal but had recordings when tracking only became
// the unchosen default keeps the feminine reference, marked legacy_default.
// Home asks them to keep it or choose; either answer clears the marker.
export function showLegacyGoalNotice(view: HTMLElement, before: Element | null) {
  application.getConfig().then(function (config) {
    var existing = view.querySelector<HTMLElement>("#home-goal-notice");
    if (config.goal_profile_origin !== "legacy_default") {
      if (existing) existing.remove();
      return;
    }
    if (existing) return;
    var status = el("p", { class: "text-sm mt-2", attrs: { role: "status" } });
    var keep = el("button", { class: "btn-amber rounded-lg px-4 h-9 text-sm", attrs: { type: "button" },
      text: "Keep the feminine reference" });
    var notice = el("section", {
      class: "text-sm leading-relaxed",
      attrs: { id: "home-goal-notice", role: "region", "aria-label": "Choose a goal" },
      style: "border:1px solid var(--line);border-radius:12px;padding:16px;margin:16px auto;max-width:44rem",
      children: [
        el("p", { text: "Your recordings are shown against the feminine reference, the old default. Keep it or choose a goal." }),
        el("div", { class: "flex items-center flex-wrap gap-3 mt-3", children: [
          keep,
          el("a", { class: "btn-ghost rounded-lg px-4 h-9 text-sm inline-flex items-center",
            attrs: { href: "#settings" }, text: "Choose a goal" }),
        ] }),
        status,
      ],
    });
    keep.addEventListener("click", function () {
      keep.disabled = true;
      application.updateConfig({ goal_profile: "feminine_reference" }).then(function () {
        notice.remove();
      }, function (err) {
        keep.disabled = false;
        status.textContent = "Couldn't save your goal: " + errorMessage(err);
      });
    });
    view.insertBefore(notice, before);
  }, function (err) {
    console.warn("Home: failed to load config", err);
  });
}
