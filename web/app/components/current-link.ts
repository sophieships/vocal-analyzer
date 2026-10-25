// Marks the link for `route` as the current page (.is-current and aria-current="page") and
// clears the others; with no matching link, none is current.
export function markCurrent(links: HTMLElement[], route: string): void {
  for (const link of links) {
    const current = link.dataset.route === route;
    link.classList.toggle('is-current', current);
    if (current) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}
