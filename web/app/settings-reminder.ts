import { downloadBlob, el } from './shared/dom-helpers';
import { practiceReminderIcs, type ReminderFrequency } from './practice-reminder';
import { settingRow } from './settings-row';

// Practice reminder: an opt-in recurring calendar event (#403). The calendar
// app keeps and fires it, so nothing is stored here and the one-save form is
// not involved.
const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

export function buildReminderSection(main: HTMLElement) {
  const frequency = el("select", { class: "sel", attrs: { "aria-label": "Reminder frequency" } });
  frequency.appendChild(el("option", { text: "Every day", attrs: { value: "daily" } }));
  frequency.appendChild(el("option", { text: "Once a week", attrs: { value: "weekly" } }));
  const weekday = el("select", { class: "sel", attrs: { "aria-label": "Reminder day", hidden: true } });
  WEEKDAYS.forEach(function (name, index) {
    weekday.appendChild(el("option", { text: name, attrs: { value: index } }));
  });
  weekday.value = String(new Date().getDay());
  frequency.addEventListener("change", function () { weekday.hidden = frequency.value !== "weekly"; });
  const time = el("input", { class: "sel", attrs: { type: "time", value: "18:00", required: true, "aria-label": "Reminder time" } });
  const status = el("p", { class: "set-help", attrs: { role: "status" } });

  function download() {
    if (!time.value) { status.textContent = "Choose a time for the reminder."; return; }
    const ics = practiceReminderIcs({
      frequency: frequency.value as ReminderFrequency,
      time: time.value.slice(0, 5),
      weekday: Number(weekday.value),
      timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      now: new Date(),
      uid: Date.now().toString(36) + "-" + Math.random().toString(36).slice(2) + "@vocal-analyzer",
      url: window.location.origin + window.location.pathname + "#practice",
    });
    downloadBlob(new Blob([ics], { type: "text/calendar" }), "practice-reminder.ics");
    status.textContent = "Open the downloaded file to add the event to your calendar, or import it there. "
      + "In Google Calendar on a computer, use Settings, then Import & export.";
  }

  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("h2", { class: "kicker mb-2", text: "Practice reminder" }),
    settingRow("Add a practice reminder",
      "If a nudge would help, download a calendar event that invites you to practise at a time you choose. "
      + "Your calendar app keeps the reminder, so you can move or delete it there; this app stores nothing about it.",
      el("div", { class: "flex flex-col items-end gap-2 min-w-0", style: "max-width:min(22rem,100%)", children: [
        el("div", { class: "flex flex-wrap justify-end gap-2", children: [frequency, weekday, time] }),
        el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm", text: "Add a practice reminder",
          attrs: { type: "button" }, on: { click: download } }),
        status,
      ] })),
  ] }));
}
