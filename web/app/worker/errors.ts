import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';

export function mappedError(error: unknown): Contracts['OperationError'] {
  if (error instanceof ApplicationError) return { code: error.code, message: error.message };
  const message = String(error);
  if (/MemoryError|out of memory|memory access out of bounds|allocation failed/i.test(message))
    return {
      code: 'RESOURCE_EXHAUSTED',
      message: 'The recording exceeds available browser memory.',
    };
  return { code: 'ENGINE_ERROR', message };
}
