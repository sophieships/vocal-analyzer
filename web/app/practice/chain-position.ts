/*
 * Where a vowel chain stands: the vowel, the 1-based chain number and the 1-based step. A chain is a
 * segment sequence with the id `chain-<vowel>-<n>` (rust/crates/vocal-core/src/exercise_texts.rs),
 * and its step is the segment the take starts on or the selection's cursor before a take.
 */
import type { SegmentSequenceView } from '../application/generated';
import type { Exercise, PracticeState } from './types';

export interface ChainPosition {
  vowel: string;
  chainIndex: number;
  step: number;
}

const CHAIN_ID = /^chain-([a-z]{1,16})-([1-9])$/;

export function chainSequences(exercise: Exercise | null | undefined): SegmentSequenceView[] {
  return (exercise?.sequences ?? []).filter((sequence) => isChainId(sequence.id));
}

function chainPosition(
  sequence: SegmentSequenceView | null | undefined,
  segmentId: string | null | undefined
): ChainPosition | null {
  const match = sequence && CHAIN_ID.exec(sequence.id);
  const index = match ? sequence.segments.findIndex((segment) => segment.id === segmentId) : -1;
  return match && index >= 0
    ? { vowel: match[1], chainIndex: Number(match[2]), step: index + 1 }
    : null;
}

/** The take context's fields for a chain start, all null for any other take. */
export function chainFields(
  exercise: Exercise | null,
  sequenceId: string | null,
  segmentId: string | null
) {
  const position = chainPosition(
    exercise?.sequences?.find((sequence) => sequence.id === sequenceId),
    segmentId
  );
  return {
    chain_vowel: position?.vowel ?? null,
    chain_index: position?.chainIndex ?? null,
    chain_step: position?.step ?? null,
  };
}

/** The chain a take practices: the frozen take's position while it lives, the selection otherwise. */
export function currentChain(state: PracticeState): ChainPosition | null {
  if (state.take) {
    const { chain_vowel, chain_index, chain_step } = state.take.supplied;
    return chain_vowel && chain_index && chain_step
      ? { vowel: chain_vowel, chainIndex: chain_index, step: chain_step }
      : null;
  }
  // The sequence `segmentMachine` (take-context.ts) will start.
  const sequences = state.exercisesById[state.exercise]?.sequences;
  const sequence = sequences?.find((item) => item.id === state.sequenceId) ?? sequences?.[0];
  return sequence
    ? chainPosition(sequence, sequence.segments[state.segmentCursors.get(sequence.id) ?? 0]?.id)
    : null;
}

export function isChainId(id: string | null | undefined) {
  return !!id && CHAIN_ID.test(id);
}
