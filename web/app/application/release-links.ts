export interface ReleaseLinks {
  sourcesUrl: string;
  noticesUrl: string;
}

// The acoustic runtime is GPL object code that this page downloads, so its source
// offer and notices are linked from every page before and during that download.
export function showReleaseLinks(host: Element, links: ReleaseLinks): void {
  const document = host.ownerDocument;
  const nav = document.createElement('nav');
  nav.setAttribute('aria-label', 'Source code and licenses');
  for (const [label, href] of [
    ['Source code and licenses', links.sourcesUrl],
    ['Notices', links.noticesUrl],
  ]) {
    const link = document.createElement('a');
    link.setAttribute('href', href);
    link.textContent = label;
    nav.append(link);
  }
  host.append(nav);
}
