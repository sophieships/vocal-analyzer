import { el } from '../shared/dom-helpers';
import { button } from './button';

/** Why the next take's target stays, said after "Next take: target stays at 180 Hz". */
type HoldReason = 'unusable' | 'inside' | 'spread' | 'unsteady' | 'overshoot' | 'edge';

/**
 * What the recap says about the next take's target (save-only stepping, D1). Values are display
 * text ("185.3 Hz"). `pending` is the one state before the rating or Skip: it is the same for every
 * outcome, so Keep can be pressed without learning what the take earned.
 */
export type TargetDecisionState =
  | { kind: 'pending'; kept: boolean }
  | { kind: 'step'; direction: 'up' | 'down'; next: string }
  | { kind: 'hold'; target: string; reason: HoldReason; tolerance: number }
  | { kind: 'kept'; target: string }
  | { kind: 'changed' }
  | { kind: 'offer'; offered: string; current: string }
  | { kind: 'accepted'; target: string }
  | { kind: 'declined'; target: string };

export interface TargetDecisionProps {
  /** Keep today's target: the take's Save applies no step. */
  onKeep(this: void): void;
  /** Use the offered pitch as the starting target. */
  onAccept(this: void): void;
  /** Keep the default anchor. */
  onDecline(this: void): void;
}

const HOLD_TEXT: Record<HoldReason, (tolerance: number) => string> = {
  unusable: () => '; this take was too short or unclear to judge',
  inside: () => ', inside your band',
  spread: (tolerance) => '; moving it needs 4 in 5 scored frames within ±' + tolerance + ' cents',
  unsteady: () => '; moving it back needs 4 in 5 scored frames off on the same side',
  overshoot: () => '; your median sat past it, toward your band',
  edge: () => ', the edge of its range',
};
const stays = (target: string) => 'Next take: target stays at ' + target;

// TargetDecision: the line that says where the next take's target goes, with the actions that
// change it. When a change removes the control that had focus, or follows a press on one, focus goes
// to the line that says what changed. `show(null)` empties and hides it.
export function targetDecision(props: TargetDecisionProps) {
  const root = el('div', { class: 'va-target-decision', attrs: { hidden: '' } });
  let line = el('p');

  function action(label: string, onPress: () => void) {
    const node: HTMLButtonElement = button({
      label,
      kind: 'secondary',
      dense: true,
      onPress: () => {
        onPress();
        if (!node.isConnected) line.focus();
      },
    });
    return node;
  }

  function show(state: TargetDecisionState | null) {
    const focused = root.contains(document.activeElement);
    root.hidden = !state;
    if (!state) {
      root.replaceChildren();
      return;
    }
    const actions: HTMLButtonElement[] = [];
    let text: string;
    switch (state.kind) {
      case 'pending':
        text = state.kept
          ? "The next take keeps today's target."
          : "Saving can move the next take's target.";
        if (!state.kept) actions.push(action("Keep today's target", props.onKeep));
        break;
      case 'step':
        text =
          'Next take: target steps ' + state.direction + ' to ' + state.next + ' when you save';
        actions.push(action("Keep today's target", props.onKeep));
        break;
      case 'hold':
        text = stays(state.target) + HOLD_TEXT[state.reason](state.tolerance);
        break;
      case 'kept':
        text = stays(state.target) + " (you kept today's target)";
        break;
      case 'changed':
        text = 'Your band or anchor changed during this take, so the next target is not moved';
        break;
      case 'offer':
        text = 'Your pitch sat near ' + state.offered + ' in this take.';
        actions.push(
          action('Use ' + state.offered + ' as my starting target', props.onAccept),
          action('Keep the default ' + state.current, props.onDecline)
        );
        break;
      case 'accepted':
        text = 'Next take: target ' + state.target;
        break;
      case 'declined':
        text = stays(state.target) + ' (you kept the default)';
        break;
    }
    line = el('p', { class: 'va-target-decision__line', text, attrs: { tabindex: '-1' } });
    root.replaceChildren(
      line,
      ...(actions.length
        ? [el('div', { class: 'va-target-decision__actions', children: actions })]
        : [])
    );
    if (focused) line.focus();
  }

  return { root, show };
}
