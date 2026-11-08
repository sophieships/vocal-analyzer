// The folder an e2e run makes its temporary directories in. On a GitHub Actions runner that is
// RUNNER_TEMP, which the runner empties at the start of every job, so a cancelled or killed run's
// directories are removed by the next job; elsewhere it is the system temporary folder.
import { tmpdir } from 'node:os';

export const tempRoot = () => process.env.RUNNER_TEMP || tmpdir();
