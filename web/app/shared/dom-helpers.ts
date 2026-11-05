export interface ElementOptions<Tag extends keyof HTMLElementTagNameMap> {
  class?: string;
  text?: unknown;
  attrs?: Record<string, string | number | boolean | null | undefined>;
  style?: string;
  title?: string;
  on?: { [EventName in keyof HTMLElementEventMap]?: (
    this: HTMLElementTagNameMap[Tag], event: HTMLElementEventMap[EventName]
  ) => void };
  children?: Array<Node | null | undefined | false>;
}

/** A text slot's content: a string, or strings and nodes (such as a host name kept on one line). */
export type Inline = string | Array<string | Node>;

/** `content` as nodes to append, each string as a text node. */
export function inlineNodes(content: Inline): Node[] {
  return (typeof content === 'string' ? [content] : content).map(part => typeof part === 'string' ? document.createTextNode(part) : part);
}

export function el<Tag extends keyof HTMLElementTagNameMap>(
  tag: Tag, opts: ElementOptions<Tag> = {},
): HTMLElementTagNameMap[Tag] {
  const node = document.createElement(tag);
  if (opts.class) node.className = opts.class;
  if (opts.text != null) node.textContent = String(opts.text);
  if (opts.attrs) {
    for (const [name, value] of Object.entries(opts.attrs)) node.setAttribute(name, String(value));
  }
  if (opts.style) node.setAttribute("style", opts.style);
  if (opts.title) node.title = opts.title;
  if (opts.on) {
    for (const name of Object.keys(opts.on) as Array<keyof HTMLElementEventMap>) {
      const listener = opts.on[name];
      if (listener) node.addEventListener(name, listener as EventListener);
    }
  }
  for (const child of opts.children || []) {
    if (child) node.appendChild(child);
  }
  return node;
}

export function svgEl<Tag extends keyof SVGElementTagNameMap>(
  tag: Tag, attrs: Record<string, string | number> = {}, text?: string | number,
): SVGElementTagNameMap[Tag] {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, String(value));
  if (text != null) node.textContent = String(text);
  return node;
}

// Setters for surfaces repainted every animation frame: each writes only when
// the value differs, so an unchanged readout costs no mutation, style
// recalculation or layout.
export function setText(node: Node, text: string): void {
  if (node.textContent !== text) node.textContent = text;
}

export function setAttr(node: Element, name: string, value: string): void {
  if (node.getAttribute(name) !== value) node.setAttribute(name, value);
}

export function setClass(node: HTMLElement, className: string): void {
  if (node.className !== className) node.className = className;
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function triggerDownload(url: string, filename: string): void {
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
}

/** Download a blob as a file, then release its object URL. */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  triggerDownload(url, filename);
  setTimeout(function () { URL.revokeObjectURL(url); }, 0);
}

// Offers a take that could not be saved for download.
export function recordingDownloadButton(recording: File, className?: string): HTMLButtonElement {
  return el("button", {
    class: className, text: "Download the take", attrs: { type: "button" },
    on: { click() {
      const url = URL.createObjectURL(recording);
      triggerDownload(url, recording.name);
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } },
  });
}
