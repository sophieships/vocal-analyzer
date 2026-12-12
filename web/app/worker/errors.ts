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
    error instanceof RangeError ||
    /MemoryError|out of memory|memory access out of bounds|allocat|memory growth|insufficient memory/i.test(
      message
    ) ||
    (error instanceof WebAssembly.RuntimeError && /unreachable/i.test(message))
  )
    return {
      code: 'RESOURCE_EXHAUSTED',
      message: 'The recording exceeds available browser memory.',
    };
  return { code: 'ENGINE_ERROR', message };
}
