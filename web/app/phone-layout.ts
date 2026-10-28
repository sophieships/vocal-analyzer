// The phone layout: below Tailwind's sm breakpoint (640px), where the stylesheet's phone rules
// apply. Null in jsdom, which has no matchMedia.
export const phoneLayout = typeof window.matchMedia === 'function' ? window.matchMedia('(max-width: 639px)') : null;
// A phone held sideways: landscape and too short for the portrait layout, where Practice's running
// view puts the gauge beside a vertical transport rail (PRACTICE.md decision 9). Null in jsdom.
export const landscapePhone = typeof window.matchMedia === 'function'
  ? window.matchMedia('(orientation: landscape) and (max-height: 500px)') : null;
