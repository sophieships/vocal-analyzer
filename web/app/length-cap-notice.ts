import { durationText } from './application/audio-length';
import { notice } from './components/notice';
import { focusBeforeNoticeRemoval } from './components/sheet';

/**
 * Answers the length-cap question of startAnalysisWithinCap with a Warning notice that
 * `place` puts in the surface: continue first, then Cancel. The notice leaves on either.
 */
export function lengthCapAsk(
  place: (node: HTMLElement) => void
): (message: string, maxSeconds: number) => Promise<boolean> {
  return (message, maxSeconds) =>
    new Promise((resolve) => {
      const answer = (value: boolean) => () => {
        focusBeforeNoticeRemoval(node);
        node.remove();
        resolve(value);
      };
      const node = notice({
        kind: 'warning',
        title: message,
        actions: [
          {
            label: `Analyze the first ${durationText(maxSeconds)}`,
            kind: 'secondary',
            onPress: answer(true),
          },
          { label: 'Cancel', kind: 'quiet', onPress: answer(false) },
        ],
      });
      place(node);
      node.querySelector('button')!.focus();
    });
}
