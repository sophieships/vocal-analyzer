import '../../../../src/vocal_analyzer/web/static/tokens.css';
import '../../../ui-src/input.css';
import './page.css';
import { button } from '../../../app/components/button';
import { el } from '../../../app/shared/dom-helpers';
import { apply, preferred } from '../../../app/theme';

apply(preferred());

/** The page frame: product name, an honest prototype label, a theme switch and the main column. */
export function page(title: string, lead: string): HTMLElement {
  const main = el('div', { class: 'np-main' });
  const theme = button({
    label: 'Switch theme',
    kind: 'quiet',
    onPress: () => apply(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'),
  });
  document.title = title + ' — prototype';
  document.body.append(
    el('header', {
      class: 'np-header',
      children: [
        el('div', {
          children: [
            el('p', { class: 'np-header__name', text: 'Vocal Analyzer' }),
            el('p', {
              class: 'va-caption',
              text: 'Prototype. Nothing you say or write leaves this device.',
            }),
          ],
        }),
        theme,
      ],
    }),
    el('main', {
      children: [
        el('div', {
          class: 'np-title',
          children: [el('h1', { text: title }), el('p', { text: lead })],
        }),
        main,
      ],
    })
  );
  return main;
}

/** Replaces the main column with a new screen, moves focus to its heading and scrolls to the top. */
export function show(main: HTMLElement, ...nodes: Array<Node | null>): void {
  main.replaceChildren(...nodes.filter((node) => node !== null));
  const heading = main.querySelector<HTMLElement>('h2');
  if (heading) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
  window.scrollTo({ top: 0 });
}
