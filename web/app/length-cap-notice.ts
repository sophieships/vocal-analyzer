import { ANALYSIS_MAX_SECONDS, durationText } from './application/audio-length';
import { notice } from './components/notice';

/**
 * Answers the length-cap question of startAnalysisWithinCap with a Warning notice that
 * `place` puts in the surface: continue first, then Cancel. The notice leaves on either.
 */
export function lengthCapAsk(place: (node: HTMLElement) => void): (message: string) => Promise<boolean> {
  return message => new Promise(resolve => {
    const answer = (value: boolean) => () => { node.remove(); resolve(value); };
    const node = notice({
      kind: 'warning',
      title: message,
      actions: [
        { label: `Analyze the first ${durationText(ANALYSIS_MAX_SECONDS)}`, kind: 'secondary', onPress: answer(true) },
        { label: 'Cancel', kind: 'quiet', onPress: answer(false) },
      ],
    });
    place(node);
    node.querySelector('button')!.focus();
  });
}
