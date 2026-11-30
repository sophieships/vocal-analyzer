import assert from 'node:assert/strict';
import { resolve } from 'node:path';
import test from 'node:test';
import ts from 'typescript';
import { makeReportProvenance, makeTimeline } from './analysis-report-fixture';
import { makeEditedTranscript, makeRowWord } from './transcript-fixture';

test('fixture builders reject undefined required overrides at runtime', () => {
  for (const [builder, key] of [
    [makeRowWord, 'outside'],
    [makeEditedTranscript, 'words'],
    [makeTimeline, 'pitch_contour'],
    [makeReportProvenance, 'profile'],
  ] as const) {
    assert.throws(() => Reflect.apply(builder, undefined, [{ [key]: undefined }]), {
      name: 'TypeError',
      message: `Required fixture field ${key} cannot be undefined`,
    });
  }
  assert.equal(makeRowWord({}).outside, null);
  assert.deepEqual(
    makeEditedTranscript().words.map((word) => word.text),
    ['hello', 'there']
  );
  assert.equal(makeReportProvenance({ rerun_of: undefined }).rerun_of, undefined);
});

test('fixture builder types accept omission and reject undefined for required fields', () => {
  const probe = resolve(import.meta.dirname, 'fixture-overrides-probe.ts');
  const config = ts.getParsedCommandLineOfConfigFile(
    resolve(import.meta.dirname, '../../tsconfig.tests.json'),
    {},
    {
      ...ts.sys,
      onUnRecoverableConfigFileDiagnostic: (diagnostic) =>
        assert.fail(ts.flattenDiagnosticMessageText(diagnostic.messageText, '\n')),
    }
  );
  assert.ok(config);
  const host = ts.createCompilerHost(config.options);
  const getSourceFile = host.getSourceFile.bind(host);
  host.getSourceFile = (name, ...args) =>
    name === probe
      ? ts.createSourceFile(
          name,
          `
import { makeEditedTranscript, makeRowWord } from './transcript-fixture';
import { makeReportProvenance, makeTimeline } from './analysis-report-fixture';
makeRowWord();
makeRowWord({ outside: null });
makeEditedTranscript({});
makeTimeline({ pitch_contour: [] });
makeReportProvenance({ rerun_of: undefined });
makeRowWord({ outside: undefined });
makeEditedTranscript({ words: undefined });
makeTimeline({ pitch_contour: undefined });
makeReportProvenance({ profile: undefined });
`,
          config.options.target ?? ts.ScriptTarget.ES2022
        )
      : getSourceFile(name, ...args);
  const program = ts.createProgram([probe], config.options, host);
  const file = program.getSourceFile(probe);
  assert.ok(file);
  assert.deepEqual(
    program.getSemanticDiagnostics(file).map((diagnostic) => {
      assert.ok(diagnostic.start !== undefined);
      return [file.getLineAndCharacterOfPosition(diagnostic.start).line + 1, diagnostic.code];
    }),
    [
      [9, 2322],
      [10, 2322],
      [11, 2322],
      [12, 2322],
    ]
  );
});
