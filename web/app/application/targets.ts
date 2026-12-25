import { sha256Hex } from './sha256';
import catalog from './catalog.json';
import { ApplicationError } from './contracts';
import { isRecord } from './is-record';
import type { VocalCore } from '../../vocal-core/vocal-core';
import type { Contracts } from './contracts';

type Band = { low: number; high: number };
type Profile = Contracts['Profiles']['profiles'][number];

/** The fields this app reads from a profile the core resolved. */
function isProfile(value: unknown): value is Profile {
  return (
    isRecord(value) &&
    typeof value.key === 'string' &&
    typeof value.display_name === 'string' &&
    isRecord(value.target_bands) &&
    Object.values(value.target_bands).every(
      (band) =>
        band === null || (isRecord(band) && Number.isFinite(band.low) && Number.isFinite(band.high))
    ) &&
    isRecord(value.target_directions) &&
    Object.values(value.target_directions).every((direction) => typeof direction === 'string')
  );
}

/**
 * A profile band with a saved override applied: each bound the override sets replaces the profile's,
 * and an override that leaves low at or above high is ignored.
 */
export function effectiveBand(
  base: Band,
  override?: { low?: number | null; high?: number | null } | null
): Band {
  const low = override?.low ?? base.low;
  const high = override?.high ?? base.high;
  return low < high ? { low, high } : { low: base.low, high: base.high };
}

/** The browser resolves bands from the pinned core without loading the analyzer. */
export function resolveProfile(
  config: Pick<Contracts['AppConfig'], 'goal_profile'>,
  preferences: Pick<Contracts['Preferences'], 'target_overrides'>,
  core: VocalCore
): Profile {
  const request = {
    action: 'resolve',
    key: config.goal_profile,
    overrides: preferences.target_overrides,
  };
  let profile: unknown;
  try {
    profile = JSON.parse(core.goalProfileJson(JSON.stringify(request)));
  } catch (error) {
    if (error instanceof RangeError)
      throw new ApplicationError('PROFILE_INVALID', 'Unknown goal profile.');
    throw error;
  }
  if (!isProfile(profile))
    throw new ApplicationError('CONTRACT_INVALID', 'Invalid resolved goal profile.');
  return profile;
}

export function resolveTargets(
  config: Pick<Contracts['AppConfig'], 'goal_profile'>,
  preferences: Pick<Contracts['Preferences'], 'target_overrides'>,
  core: VocalCore
): Contracts['Targets'] {
  return profileTargets(resolveProfile(config, preferences, core));
}

export function profileTargets(profile: ReturnType<typeof resolveProfile>): Contracts['Targets'] {
  const band = (metric: string): Band | null => {
    const range = profile.target_bands[metric];
    return range ? { low: range.low, high: range.high } : null;
  };
  return {
    targets: {
      pitch: band('pitch'),
      resonance: band('resonance'),
      expressiveness: band('expressiveness'),
    },
    target_directions: { ...profile.target_directions },
    near_margins: { ...catalog.near_margins },
  };
}

function canonicalTenth(value: number): string {
  if (!Number.isFinite(value)) throw new Error('Fingerprint numbers must be finite.');
  const [mantissa, exponent = '0'] = Math.abs(value).toString().split('e');
  const [whole, fraction = ''] = mantissa.split('.');
  const digits = BigInt(whole + fraction);
  const shift = Number(exponent) - fraction.length + 1;
  const divisor = 10n ** BigInt(Math.max(0, -shift));
  const tenths = shift >= 0 ? digits * 10n ** BigInt(shift) : (digits + divisor / 2n) / divisor;
  return `${value < 0 && tenths !== 0n ? '-' : ''}${tenths / 10n}.${tenths % 10n}`;
}

export async function effectiveGoalFingerprint(
  profileKey: string,
  pitchLow: number | null,
  pitchHigh: number | null,
  resonanceLow: number | null,
  resonanceHigh: number | null,
  pitchDirection: string | null,
  resonanceDirection: string | null,
  ruleVersion: number
): Promise<string> {
  if (!Number.isInteger(ruleVersion)) throw new Error('rule_version must be an integer.');
  const values = [
    profileKey,
    ...[pitchLow, pitchHigh, resonanceLow, resonanceHigh].map((value) =>
      value === null ? 'null' : canonicalTenth(value)
    ),
    pitchDirection,
    resonanceDirection,
    String(ruleVersion),
  ];
  return (
    await sha256Hex(new TextEncoder().encode(values.map((value) => value ?? 'null').join('|')))
  ).slice(0, 16);
}

/** Orders keys by Unicode code point, as Python's sorted() does; UTF-16 unit order differs above U+FFFF. */
function compareCodePoints(a: string, b: string): number {
  const left = Array.from(a, (char) => char.codePointAt(0)!);
  const right = Array.from(b, (char) => char.codePointAt(0)!);
  for (let index = 0; index < Math.min(left.length, right.length); index += 1) {
    if (left[index] !== right[index]) return left[index] - right[index];
  }
  return left.length - right.length;
}

/** Sorted, whitespace-free JSON with numbers as Number.prototype.toString prints them (8, 0.25, 1e+21). */
export function canonicalDefinition(payload: object): string {
  function canonical(value: unknown): string {
    if (typeof value === 'number') {
      if (!Number.isFinite(value)) throw new Error('Fingerprint numbers must be finite.');
      return String(value);
    }
    if (value === null || typeof value === 'boolean' || typeof value === 'string')
      return JSON.stringify(value);
    if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
    if (typeof value === 'object')
      return `{${Object.entries(value)
        .sort(([a], [b]) => compareCodePoints(a, b))
        .map(([key, item]) => `${JSON.stringify(key)}:${canonical(item)}`)
        .join(',')}}`;
    throw new Error('definitionDigest requires JSON values.');
  }
  return canonical(payload);
}

export async function definitionDigest(payload: object): Promise<string> {
  return (await sha256Hex(new TextEncoder().encode(canonicalDefinition(payload)))).slice(0, 16);
}
