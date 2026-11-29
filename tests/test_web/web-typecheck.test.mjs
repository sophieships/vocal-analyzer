import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, symlinkSync, writeFileSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';

const root = resolve(import.meta.dirname, '../..');
const ceiling = 'tests/test_web/typecheck-ceiling.txt';

async function project(t) {
  const cwd = await mkdtemp(join(tmpdir(), 'web-typecheck-'));
  t.after(() => rm(cwd, { recursive: true, force: true }));
  mkdirSync(join(cwd, 'tests/test_web'), { recursive: true });
  for (const path of ['.repo-gates.toml', 'Makefile', 'package.json', 'tsconfig.tests.json']) {
    cpSync(join(root, path), join(cwd, path));
  }
  mkdirSync(join(cwd, 'web'));
  for (const path of ['node_modules', 'package-lock.json', 'benchmarks', 'rust', 'web/deploy', 'tests/test_web/check-test-types.mjs']) {
    symlinkSync(join(root, path), join(cwd, path));
  }
  const write = (path, contents) => writeFileSync(join(cwd, path), contents);
  write('tsconfig.json', JSON.stringify({ compilerOptions: { strict: true, types: [] }, files: ['app.ts'] }));
  write('app.ts', 'export const app: number = 1;\n');
  write('tests/test_web/existing.ts', 'export const existing: number = "old error";\n');
  write(ceiling, '1\n');
  const git = (...args) => execFileSync('git', args, { cwd, stdio: 'pipe' });
  git('init', '-q');
  git('add', '--', ceiling);
  const base = git('write-tree').toString().trim();
  return {
    cwd, write,
    check: (...options) => spawnSync('make', [...options, 'web-typecheck', 'NODE_DEPS=', `BASE_REF=${base}`], { cwd, encoding: 'utf8' }),
  };
}

test('web-typecheck accepts existing test errors and fails when a test adds a wrong type', async t => {
  const { write, check } = await project(t);
  const within = check();
  assert.equal(within.status, 0, within.stderr);

  write('tests/test_web/probe.ts', 'export const probe: boolean = "wrong";\n');
  const over = check();
  assert.equal(over.status, 2, over.stdout + over.stderr);
  assert.match(over.stdout + over.stderr, /probe\.ts\(1,14\): error TS2322/);
});

test('web-typecheck rejects an increased ceiling even when the error count fits', async t => {
  const { cwd, write, check } = await project(t);
  t.after(() => assert.equal(existsSync(cwd), false));
  write(ceiling, '2\n');

  const raised = check();

  assert.equal(raised.status, 2, raised.stdout + raised.stderr);
  assert.match(raised.stdout + raised.stderr, /ceiling increased from 1 to 2/);
});

test('nested web-typecheck uses the installed dependencies when the lockfile is newer', async t => {
  const { check } = await project(t);

  const plan = check('--dry-run', '--assume-new=package-lock.json');

  assert.equal(plan.status, 0, plan.stderr);
  assert.match(plan.stdout, /^npm run typecheck$/m);
  assert.doesNotMatch(plan.stdout, /^npm ci$/m);
});
