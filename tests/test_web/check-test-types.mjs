import { execFileSync, spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const ceilingPath = 'tests/test_web/typecheck-ceiling.txt';
const base = process.argv[2];

function parseCeiling(text) {
  const value = Number(text.trim());
  if (!/^\d+$/.test(text.trim()) || !Number.isSafeInteger(value)) {
    throw new Error('The TypeScript test diagnostic ceiling must be a nonnegative integer.');
  }
  return value;
}

const ceiling = parseCeiling(readFileSync(ceilingPath, 'utf8'));
const git = (...args) => execFileSync('git', args, { encoding: 'utf8' });
if (git('ls-tree', base, '--', ceilingPath)) {
  const previous = parseCeiling(git('show', `${base}:${ceilingPath}`));
  if (ceiling > previous) throw new Error(`TypeScript test diagnostic ceiling increased from ${previous} to ${ceiling}.`);
}

const check = spawnSync('npm', ['run', 'typecheck:tests', '--', '--pretty', 'false'], { encoding: 'utf8' });
if (check.error) throw check.error;
const diagnostics = check.stdout.split(/\r?\n/).filter(line => /(^|\): )error TS\d+:/.test(line));
const testDiagnostic = /^tests\/test_web\/.*\(\d+,\d+\): error TS\d+:/;
const testErrors = check.status === 2 && diagnostics.length > 0 && diagnostics.every(line => testDiagnostic.test(line));
if ((check.status !== 0 && !testErrors) || diagnostics.length > ceiling) {
  process.stdout.write(check.stdout);
  process.stderr.write(check.stderr);
  process.exitCode = 1;
}
console.log(`TypeScript test diagnostics: ${diagnostics.length} (ceiling ${ceiling})`);
