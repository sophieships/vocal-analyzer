/** Why a package operation cannot go ahead in this state. `PackageDamagedError` sits with the verification in installer.ts. */
export class PackageNotInstalledError extends Error {
  constructor(readonly id: string) {
    super(`Package is not installed: ${id}`);
    this.name = 'PackageNotInstalledError';
  }
}
export class PackageInUseError extends Error {
  constructor(readonly id: string) {
    super('Package is in use; finish or cancel the active job before removing it');
    this.name = 'PackageInUseError';
  }
}
/** The browser lacks a capability the package needs, so retrying in this browser cannot install it. */
export class PackageUnsupportedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'PackageUnsupportedError';
  }
}
/** The package worker did not take control of the page in time; a reload lets it. */
export class WorkerControlError extends Error {
  constructor() {
    super('The offline application worker did not take control of this page; reload the page');
    this.name = 'WorkerControlError';
  }
}

export function isPackageQuotaExceeded(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'QuotaExceededError';
}
