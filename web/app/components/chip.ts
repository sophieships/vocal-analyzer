import { el } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';

/** Status kinds take the status fill and ink; error is for failures only; metric kinds carry a dot. */
type ChipKind =
  | 'neutral'
  | 'in'
  | 'near'
  | 'out'
  | 'error'
  | 'pitch'
  | 'resonance'
  | 'expressiveness';

interface ChipProps {
  text: string;
  kind?: ChipKind;
  icon?: IconName;
  /** A glyph after the text, such as the chevron of a chip that opens a choice. */
  trailing?: IconName;
  /** Makes the chip a button with a 44 px hit area. */
  onPress?: () => void;
}

const METRIC_KINDS: ReadonlySet<ChipKind> = new Set(['pitch', 'resonance', 'expressiveness']);

// Chip: a 28 px pill that describes, never judges. Event: onPress on click, when it acts.
export function chip(props: ChipProps): HTMLElement {
  const kind = props.kind || 'neutral';
  const lead = props.icon
    ? icon(props.icon, 16)
    : METRIC_KINDS.has(kind)
      ? el('span', { class: 'va-chip__dot', attrs: { 'aria-hidden': 'true' } })
      : null;
  const options = {
    class: 'va-chip va-chip--' + kind,
    children: [
      lead,
      el('span', { text: props.text }),
      props.trailing ? icon(props.trailing, 16) : null,
    ],
  };
  const onPress = props.onPress;
  return onPress
    ? el('button', { ...options, attrs: { type: 'button' }, on: { click: () => onPress() } })
    : el('span', options);
}
