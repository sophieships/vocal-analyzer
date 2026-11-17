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
