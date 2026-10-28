import { el } from './shared/dom-helpers';

/** A segmented control: one button per option, the chosen one marked "on" by syncSeg. */
export type Segment = HTMLDivElement & {_buttons: HTMLButtonElement[]};

/**
 * A Settings row: a label and help text beside the row's control and its save status. A control
 * that carries its own label (a Select, a Field) passes a null label and stacks over its help.
 */
export function settingRow(label: string | null, help: string, control: HTMLElement, status?: HTMLElement) {
  const helpText = el("p", { class: "va-caption", text: help });
  const controls = el("div", { class: "va-setting__control", children: [control, status || null] });
  if (!label) return el("div", { class: "va-setting va-setting--stacked", children: [controls, helpText] });
  return el("div", { class: "va-setting", children: [
    el("div", { class: "va-setting__text", children: [el("div", { class: "va-setting__label", text: label }), helpText] }),
    controls,
  ] });
}

export function buildSeg<T extends string>(options: {value: T; label: string}[], onPick: (value: T) => void) {
  var seg = el("div", { class: "seg" }) as Segment;
  seg._buttons = options.map(function (opt) {
    var btn = el("button", { text: opt.label, attrs: { type: "button", "data-value": opt.value },
      on: { click: function () { onPick(opt.value); } } });
    seg.appendChild(btn);
    return btn;
  });
  return seg;
}

export function optionLabel(options: {value: string; label: string}[]) {
  return function (value: string) {
    var match = options.find(function (option) { return option.value === value; });
    return match ? match.label : value;
  };
}

export function populateOptions(select: HTMLSelectElement, values: string[], labeler?: (value: string) => string) {
  if (!select) return;
  while (select.firstChild) select.removeChild(select.firstChild);
  values.forEach(function (value) {
    select.appendChild(el("option", { text: labeler ? labeler(value) : value, attrs: { value: value } }));
  });
}

export function syncSeg(seg: Segment, value: string) {
  seg._buttons.forEach(function (btn) {
    btn.classList.toggle("on", btn.getAttribute("data-value") === value);
  });
}
