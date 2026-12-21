/** The detail pane holds a skeleton, pending take or error until the reading is ready. */
export function createReportStandIn(pane: HTMLElement) {
  let shown: HTMLElement | null = null;
  return {
    show(node: HTMLElement | null) {
      shown?.remove();
      shown = node;
      if (!node) return;
      pane.prepend(node);
      node.scrollIntoView?.({ block: 'nearest', behavior: 'instant' });
    },
  };
}
