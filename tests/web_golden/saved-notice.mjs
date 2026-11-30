// The saved take's notice, read from a booted Practice surface (practice_flow_fixture.mjs).

function text(node) {
  return node ? node.textContent : null;
}

// The saved take's notice in Practice's notice slot: "kind | title | caption" as its summary, its
// bar's value and its action labels; null when none shows.
export function savedNotice(ui) {
  const node = ui.noticeSlot.querySelector('.va-notice');
  if (!node) return null;
  const kind = [...node.classList]
    .find((c) => c.startsWith('va-notice--'))
    .slice('va-notice--'.length);
  const part = (name) => text(node.querySelector('.va-notice__' + name)) ?? '';
  const bar = node.querySelector('.va-notice__bar');
  return {
    summary: [kind, part('title'), part('caption')].join(' | '),
    bar: bar ? Number(bar.getAttribute('aria-valuenow')) : null,
    actions: Array.from(node.querySelectorAll('.va-notice__actions button')).map(text),
    node,
  };
}
