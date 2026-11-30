import { ApplicationError } from './application/contracts';

export interface BenchmarkRecord {
  run_id?: string;
  timestamp?: string;
  branch?: string;
  short_sha?: string;
  suite?: string;
  pass_count?: number;
  warn_count?: number;
  fail_count?: number;
  both_median_ms?: number | null;
  whole_median_ms?: number | null;
  peak_rss_mb?: number | null;
}
export interface MetricDetail {
  value?: number | null;
  status?: string;
  expected?: number | null;
  allowed?: number;
  delta?: number;
}
export interface BenchmarkResult {
  entry_id: string;
  dataset?: string;
  classifications?: Record<string, string>;
  metric_details?: Record<string, MetricDetail>;
}
export interface BenchmarkComparison {
  metric?: string;
  runs: BenchmarkRecord[];
  entries: Array<{ entry_id: string; values: Array<number | null> }>;
}
export interface BenchmarkRun {
  metadata?: {
    git?: { branch?: string; short_sha?: string; dirty?: boolean };
    timestamp?: string;
    suite?: string;
    subset?: string;
    environment?: { machine?: string };
  };
  result_count?: number;
  failure_count?: number;
  comparison?: { passed?: boolean; warnings?: unknown[] };
}
function invalid(): never {
  throw new ApplicationError('CONTRACT_INVALID', 'Benchmark data has an invalid format.');
}
function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) invalid();
  return value as Record<string, unknown>;
}
function array(value: unknown): unknown[] {
  if (!Array.isArray(value)) invalid();
  return value;
}
function string(value: unknown): string {
  if (typeof value !== 'string') invalid();
  return value;
}
function number(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) invalid();
  return value;
}
function boolean(value: unknown): boolean {
  if (typeof value !== 'boolean') invalid();
  return value;
}
function optional<T>(value: unknown, parse: (value: unknown) => T): T | undefined {
  return value == null ? undefined : parse(value);
}
function nullableNumber(value: unknown): number | null {
  return value == null ? null : number(value);
}
function record(value: unknown): BenchmarkRecord {
  const row = object(value);
  return {
    run_id: optional(row.run_id, string),
    timestamp: optional(row.timestamp, string),
    branch: optional(row.branch, string),
    short_sha: optional(row.short_sha, string),
    suite: optional(row.suite, string),
    pass_count: optional(row.pass_count, number),
    warn_count: optional(row.warn_count, number),
    fail_count: optional(row.fail_count, number),
    both_median_ms: optional(row.both_median_ms, number),
    whole_median_ms: optional(row.whole_median_ms, number),
    peak_rss_mb: optional(row.peak_rss_mb, number),
  };
}
export function benchmarkRecords(value: unknown): BenchmarkRecord[] {
  return array(object(value).records ?? []).map(record);
}
export function benchmarkRun(value: unknown): BenchmarkRun {
  const run = object(value);
  const metadata = optional(run.metadata, object);
  const git = optional(metadata?.git, object);
  const environment = optional(metadata?.environment, object);
  const comparison = optional(run.comparison, object);
  return {
    metadata: metadata && {
      timestamp: optional(metadata.timestamp, string),
      suite: optional(metadata.suite, string),
      subset: optional(metadata.subset, string),
      git: git && {
        branch: optional(git.branch, string),
        short_sha: optional(git.short_sha, string),
        dirty: optional(git.dirty, boolean),
      },
      environment: environment && { machine: optional(environment.machine, string) },
    },
    result_count: optional(run.result_count, number),
    failure_count: optional(run.failure_count, number),
    comparison: comparison && {
      passed: optional(comparison.passed, boolean),
      warnings: optional(comparison.warnings, array),
    },
  };
}
export function benchmarkResults(value: unknown): {
  results: BenchmarkResult[];
  has_baseline: boolean;
} {
  const data = object(value);
  return {
    has_baseline: data.has_baseline === undefined ? false : boolean(data.has_baseline),
    results: array(data.results ?? []).map((value) => {
      const row = object(value);
      const classifications = Object.fromEntries(
        Object.entries(object(row.classifications ?? {})).map(([key, value]) => [
          key,
          string(value),
        ])
      );
      const metric_details = Object.fromEntries(
        Object.entries(object(row.metric_details ?? {})).map(([key, value]) => {
          const metric = object(value);
          const status = optional(metric.status, string);
          if (metric.value != null && status === 'pass') number(metric.allowed);
          return [
            key,
            {
              value: nullableNumber(metric.value),
              status,
              expected: nullableNumber(metric.expected),
              allowed: optional(metric.allowed, number),
              delta: optional(metric.delta, number),
            },
          ];
        })
      );
      return {
        entry_id: string(row.entry_id),
        dataset: optional(row.dataset, string),
        classifications,
        metric_details,
      };
    }),
  };
}
export function benchmarkTolerances(value: unknown): string[] {
  return Object.keys(object(object(value).tolerances ?? {}));
}
export function benchmarkComparison(value: unknown): BenchmarkComparison {
  const data = object(value);
  return {
    metric: optional(data.metric, string),
    runs: array(data.runs).map(record),
    entries: array(data.entries).map((value) => {
      const entry = object(value);
      return { entry_id: string(entry.entry_id), values: array(entry.values).map(nullableNumber) };
    }),
  };
}
