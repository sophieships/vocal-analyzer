import './style.css';
import { button } from '../../../app/components/button';
import { el, setText } from '../../../app/shared/dom-helpers';
import { type Clip, play, type Recorder } from '../kit/audio';
import { page, show } from '../kit/page';

const main = page(
  'A conversation with yourself',
  'Questions you left for yourself come back. You answer aloud, then see what you said last time.'
);

export const text = (value: string, cls = '') => el('p', { class: cls, text: value });
export const caption = (value: string) => text(value, 'va-caption');
export const heading = (value: string) => el('h2', { class: 'va-section', text: value });
export const status = () => el('p', { class: 'va-caption lt-status', attrs: { role: 'status' } });
export const card = (...children: Array<Node | null>) =>
  el('section', { class: 'np-card', children });
export const actions = (...children: Array<Node | null>) =>
  el('div', { class: 'np-actions', children });

type Press = () => void;
export const primary = (label: string, onPress: Press) =>
  button({ label, kind: 'primary', onPress });
export const second = (label: string, onPress: Press) =>
  button({ label, kind: 'secondary', onPress });
export const quiet = (label: string, onPress: Press) => button({ label, kind: 'quiet', onPress });

/** Tells apart buttons that share a label. The name still starts with the words on the button. */
export function named(node: HTMLButtonElement, about: string) {
  node.setAttribute('aria-label', `${node.textContent}: ${about}`);
  return node;
}

let playing: ReturnType<typeof play> | undefined;
let recorder: Recorder | undefined;
let view = 0;

/** Which screen is showing, so slow work that ends after the person moved on can be dropped. */
export const currentView = () => view;

/** Shows a screen. Leaving one always silences playback and releases the microphone. */
export function screen(...nodes: Array<Node | null>) {
  view++;
  playing?.stop();
  void recorder?.stop().catch(() => undefined);
  recorder = undefined;
  show(main, ...nodes);
}

/** The recording that the next screen change must end. */
export const holdRecorder = (live: Recorder | undefined) => {
  recorder = live;
};
export const isRecording = (live: Recorder) => recorder === live;

/** Plays only when pressed. The same button stops it. */
export function hear(label: string, clip: Clip) {
  let current: ReturnType<typeof play> | undefined;
  const node = second(label, () => {
    if (current) return current.stop();
    playing?.stop();
    const started = play([clip]);
    playing = started;
    current = started;
    setText(node, 'Stop');
    void started.done.then(() => {
      current = undefined;
      setText(node, label);
    });
  });
  return node;
}

export function field(label: string, placeholder = '') {
  const id = crypto.randomUUID();
  const input = el('textarea', { attrs: { id, placeholder, maxlength: 400 } });
  return {
    input,
    node: el('div', {
      class: 'lt-field',
      children: [el('label', { text: label, attrs: { for: id } }), input],
    }),
  };
}
