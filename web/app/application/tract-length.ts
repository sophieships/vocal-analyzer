import { VTL_SPEED_OF_SOUND_CM_S } from './acoustics.generated';

// Python's round(x, 2): half to even, decided on the exact binary value. A
// double is an exact tie at the second decimal only when x * 8 is an odd
// integer (x ends in .125, .375, .625 or .875); toFixed, which picks the
// nearer candidate from the exact value, handles every other input.
export function tractLengthCm(dispersionHz: number) {
  const x = VTL_SPEED_OF_SOUND_CM_S / (2 * dispersionHz);
  const eighths = x * 8;
  if (Number.isInteger(eighths) && Math.abs(eighths) % 2 === 1) {
    const floor = Math.floor(x * 100);
    return (floor % 2 === 0 ? floor : floor + 1) / 100;
  }
  return Number(x.toFixed(2));
}
