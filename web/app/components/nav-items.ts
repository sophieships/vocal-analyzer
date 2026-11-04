import type { IconName } from './icons';

// The four destinations of the sidebar and the tab bar, in order (DESIGN-SHELL.md §6).
export const NAV_ITEMS: Array<[route: string, label: string, icon: IconName]> = [
  ['practice', 'Practice', 'mic'],
  ['recordings', 'Recordings', 'library'],
  ['progress', 'Progress', 'chart-line'],
  ['settings', 'Settings', 'settings'],
];
