import { el } from './dom-helpers';

/** A Settings row: a label and help text beside the row's control. */
export function settingRow(label: string, help: string, control: HTMLElement) {
  return el("div", { class: "set-row", children: [
    el("div", { class: "min-w-0", children: [
      el("div", { class: "set-label", text: label }),
      el("div", { class: "set-help", text: help }),
    ] }),
    control,
  ] });
}
