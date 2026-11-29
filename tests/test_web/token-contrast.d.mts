export function readTokensCss(): Promise<string>;
export function themeTokens(css: string, theme: string): Record<string, string>;
export function parseColor(value: string): number[];
export function composite(top: number[], backdrop: number[]): number[];
export function contrast(a: number[], b: number[]): number;
