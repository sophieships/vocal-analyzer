import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';

export function mappedError(error: unknown): Contracts['OperationError'] {
  if (error instanceof ApplicationError) return { code: error.code, message: error.message };
  if (
    error instanceof RangeError &&
    /^(Recording (is empty|contains non-finite)|invalid sample rate)/.test(error.message)
  )
    return { code: 'INVALID_AUDIO', message: error.message };
  const message = String(error);
  if (
    (error instanceof RangeError && error.message.startsWith('Cannot allocate ')) ||
    /MemoryError|out of memory|allocation failed|failed to allocate|insufficient memory|failed to grow memory|memory\.grow.*(?:failed|maximum)/i.test(
      message
    )
  )
    return {
      code: 'RESOURCE_EXHAUSTED',
      message: 'The recording exceeds available browser memory.',
    };
  return { code: 'ENGINE_ERROR', message };
}
