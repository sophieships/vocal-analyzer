import { roundLikePython } from '../shared/round';
import { VTL_SPEED_OF_SOUND_CM_S } from './acoustics.generated';

export function tractLengthCm(dispersionHz: number) {
  return roundLikePython(VTL_SPEED_OF_SOUND_CM_S / (2 * dispersionHz), 2);
}
