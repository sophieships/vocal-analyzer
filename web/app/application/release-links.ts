export interface ReleaseLinks {
  sourcesUrl: string;
  noticesUrl: string;
}

// The acoustic runtime is GPL object code that this page downloads, so its source
// offer and notices are linked from every page before and during that download.
export function showReleaseLinks(footer: Element, links: ReleaseLinks): void {
  const document = footer.ownerDocument;
  const nav = document.createElement('nav');
  nav.className = 'flex items-center gap-4';
  nav.setAttribute('aria-label', 'Source code and licenses');
  for (const [label, href] of [['Source code and licenses', links.sourcesUrl], ['Notices', links.noticesUrl]]) {
    const link = document.createElement('a');
    link.className = 'underline underline-offset-2';
    link.setAttribute('href', href);
    link.textContent = label;
    nav.append(link);
  }
  footer.append(nav);
}
