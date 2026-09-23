import * as validators from './validators.js';
import type { ApplicationContracts } from './generated';

export type Contracts = {
  [K in keyof ApplicationContracts]-?: NonNullable<ApplicationContracts[K]>;
};
export type ContractName = keyof Contracts;
export type AnalysisSettings = Contracts['AnalysisSettings'];
export type AnalysisReport = Contracts['AnalysisReport'];
export interface ErrorInfo {
  code: string;
  message: string;
  details?: Record<string, unknown> | null;
}
export class ApplicationError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status?: number,
    public readonly details?: Record<string, unknown> | null,
  ) {
    super(message);
  }
}
export function validate<K extends ContractName>(name: K, value: unknown): Contracts[K] {
  const validator = validators[name];
  if (!validator(value)) {
    const reason = validator.errors
      ?.map((error) => `${error.instancePath} ${error.message}`)
      .join('; ');
    throw new ApplicationError('CONTRACT_INVALID', `Invalid ${name}: ${reason}`);
  }
  return value as Contracts[K];
}
export function validateSettings(value: unknown): AnalysisSettings {
  const settings = validate('AnalysisSettings', value);
  if (
    settings.pitch_floor != null &&
    settings.pitch_ceiling != null &&
    settings.pitch_ceiling <= settings.pitch_floor
  ) {
    throw new ApplicationError(
      'CONTRACT_INVALID',
      'pitch_ceiling must be greater than pitch_floor',
    );
  }
  return settings;
}
