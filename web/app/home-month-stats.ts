// Home's "This month" block: session, streak and practice-time counts and a
// dot per day of the month.
import * as M from './home-math';
import type { SessionSummary } from './application/generated';
import { el } from './shared/dom-helpers';

function monthStatCell(value: string | number, label: string, amber?: boolean) {
  return el("div", { children: [
    el("div", { class: "mono text-xl font-600" + (amber ? " text-amber" : ""), text: value }),
    el("div", { class: "kicker justify-center mt-1.5", text: label }),
  ] });
}

// A gentle consistency row: one dot per day of the current month, mint for
// days with a saved practice take. Deliberately NOT streak-shaped — no red,
// no "broken streak", just a neutral "N days this month" count. Missing days
// are muted, never marked as failures.
function practicedDotsRow(stats: ReturnType<typeof M.monthStats>) {
  var practiced: Record<number, boolean> = {};
  stats.practicedDays.forEach(function (d) { practiced[d] = true; });
  var dots = [];
  for (var day = 1; day <= stats.daysInMonth; day++) {
    var on = !!practiced[day];
    dots.push(el("span", {
      attrs: { "aria-hidden": "true" },
      style: "width:8px;height:8px;border-radius:2px;display:inline-block;"
        + (on ? "background:var(--mint)" : "background:var(--line-2);opacity:.55"),
    }));
  }
  var count = stats.practicedDays.length;
  var noun = count === 1 ? " day this month" : " days this month";
  return el("div", { class: "mt-6 max-w-[22rem]", children: [
    el("div", {
      class: "flex flex-wrap gap-1.5",
      attrs: { role: "img", "aria-label": count + (count === 1 ? " day" : " days") + " practiced this month" },
      children: dots,
    }),
    el("p", { class: "text-xs text-fog2 mt-3", text: count + noun }),
  ] });
}

export function monthStatsSection(state: {sessions: SessionSummary[]; practiceRecords: M.PracticeRecord[]}) {
  var stats = M.monthStats(state.sessions, state.practiceRecords, Date.now());
  return el("section", {
    class: "reveal rule pt-7 pb-9",
    attrs: { "data-block": "this_month" },
    children: [
      el("p", { class: "kicker mb-4", text: "This month" }),
      el("div", { class: "grid grid-cols-3 gap-3 text-center max-w-[22rem]", children: [
        monthStatCell(String(stats.sessions), "sessions"),
        monthStatCell(String(stats.streakDays), "days in a row", stats.streakDays > 0),
        monthStatCell(M.practicedLabel(stats.practicedSeconds), "practiced"),
      ] }),
      practicedDotsRow(stats),
    ],
  });
}
