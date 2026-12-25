import { fullyBlind, pitchOutcome } from '../practice/ear-calibration';
import { exerciseName } from '../recordings-format';
import { dayKeyOf, median, type PracticeRecord } from './trend-math';

function summarize(label: string, takes: PracticeRecord[]) {
  const scored = takes.flatMap((take) => {
    const score = pitchOutcome(take);
    return score ? [{ take, ...score }] : [];
  });
  const latest = scored.at(-1);
  const days = new Map<string, number[]>();
  for (const { take, key, share } of scored) {
    if (key !== latest?.key) continue;
    const day = dayKeyOf(start(take));
    const shares = days.get(day) ?? [];
    shares.push(share);
    days.set(day, shares);
  }
  const count = label + ' · ' + takes.length + (takes.length === 1 ? ' take. ' : ' takes. ');
  if (!latest || days.size < 3) return count + 'Too few comparable days for a pitch trend.';
  const values = Array.from(days.values())
    .slice(-3)
    .map((rows) => Math.round(median(rows)!) + '%');
  const { exercise_adherence: adherence, context, exercise_id: exercise } = latest.take;
  const band = (context?.exercise?.id ?? exercise) ? 'in the target' : 'in your band';
  const where = adherence != null ? 'on the exercise target' : band;
  return (
    count +
    exerciseName(latest.take.exercise) +
    ' · median time ' +
    where +
    ' over the last 3 comparable days, oldest first · ' +
    values.join(', ') +
    '.'
  );
}

function start(take: PracticeRecord) {
  return Date.parse(take.context?.started_at ?? take.timestamp);
}

export function transferNotes(records: PracticeRecord[]) {
  const retention: PracticeRecord[] = [];
  const carryover: PracticeRecord[] = [];
  const lastGuidedDay = new Map<string, string>();
  for (const take of [...records].sort((a, b) => start(a) - start(b))) {
    const at = start(take);
    if (!Number.isFinite(at)) continue;
    const day = dayKeyOf(at);
    const goal = take.context?.target.goal_fingerprint ?? 'unknown';
    if (take.feedback_mode === 'guide' || take.feedback_mode === 'glance') {
      lastGuidedDay.set(goal, day);
    } else if (fullyBlind(take)) {
      if (lastGuidedDay.has(goal) && lastGuidedDay.get(goal) !== day) retention.push(take);
      if (
        take.stage_kind === 'carryover' ||
        (take.context?.exercise?.id ?? take.exercise_id) === 'carryover-prompt'
      )
        carryover.push(take);
    }
  }
  const notes = [];
  if (retention.length) notes.push(summarize('Blind retention on later days', retention));
  if (carryover.length) notes.push(summarize('Blind carryover in spontaneous speech', carryover));
  return notes;
}
