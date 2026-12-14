// At d decimal places the exact binary ties are odd multiples of 1 / 2^(d+1).
// toFixed rounds from the exact value, but resolves those ties away from zero.
export function roundLikePython(value: number, decimals: number): number {
  const units = value * 2 ** (decimals + 1);
  if (Math.abs(units) % 2 !== 1) {
    // The formant grid rounds an index for every sampled pole.
    if (decimals === 0) return value === 0 ? 0 : Math.round(value);
    return Number(value.toFixed(decimals));
  }
  const scale = 10 ** decimals;
  const floor = Math.floor(value * scale);
  return (floor % 2 === 0 ? floor : floor + 1) / scale;
}
