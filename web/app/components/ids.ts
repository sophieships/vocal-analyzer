let last = 0;

/** A page-unique id for linking a control to its label and messages. */
export function uniqueId(prefix: string): string {
  last += 1;
  return prefix + '-' + last;
}
