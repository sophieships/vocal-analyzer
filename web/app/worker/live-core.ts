import { ApplicationError } from '../application/contracts';
import { verifyAsset } from '../packages/manifest';
import { loadVocalCore } from '../../vocal-core/vocal-core';
import type { VocalCore } from '../../vocal-core/vocal-core';
import { VOCAL_CORE_MODULE } from '../../vocal-core/module-pin';
import moduleUrl from '../../vocal-core/vocal_core_wasm.wasm?url';

let core: Promise<VocalCore> | undefined;
let compiled: WebAssembly.Module | undefined;

/**
 * The live analyzer's WebAssembly core, loaded once per worker. The module is a file of the
 * application shell; its bytes must match the size and SHA-256 the build pinned
 * (`web/vocal-core/module-pin.ts`) before they are compiled. A failed load is retried by the
 * next live start.
 */
export function liveCore(): Promise<VocalCore> {
  core ??= newCore().catch((error: unknown) => {
    core = undefined;
    throw error;
  });
  return core;
}

/** Drops the loaded core after a trap; the next `liveCore` instantiates the module again. */
export function discardLiveCore(): void {
  core = compiled = undefined;
}

/** Saved batches get a separate instance because WASM memory cannot shrink after a take. */
export async function newCore(): Promise<VocalCore> {
  if (compiled) return loadVocalCore(compiled, { onProfileTrap: discardLiveCore });
  if (typeof WebAssembly !== 'object')
    throw new ApplicationError('UNSUPPORTED_BROWSER', 'WebAssembly is required for live analysis.');
  const response = await fetch(new URL(moduleUrl, import.meta.url));
  if (!response.ok)
    throw new ApplicationError(
      'ENGINE_ERROR',
      `The live analyzer could not be loaded (HTTP ${response.status}).`
    );
  const bytes = new Uint8Array(await response.arrayBuffer());
  await verifyAsset(bytes, VOCAL_CORE_MODULE);
  compiled = await WebAssembly.compile(bytes);
  return loadVocalCore(compiled, { onProfileTrap: discardLiveCore });
}
