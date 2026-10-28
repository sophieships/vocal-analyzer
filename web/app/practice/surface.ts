/*
 * The handles practice.ts passes to the functions it delegates to in practice/: the state, the
 * DOM handles and the parts of the surface those functions call back into.
 */
import type { createTargetSketch } from './target-sketch';
import type { PracticeState, PracticeUI } from './types';

export interface PracticeSurface {
  state: PracticeState;
  /** DOM handles, filled by build. */
  ui: PracticeUI;
  targetSketch: ReturnType<typeof createTargetSketch>;
  setStatus(msg: string): void;
}
