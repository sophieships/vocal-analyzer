// The phone layout: below Tailwind's sm breakpoint (640px), where the stylesheet's phone rules
// apply. Null in jsdom, which has no matchMedia.
export const phoneLayout = typeof window.matchMedia === 'function' ? window.matchMedia('(max-width: 639px)') : null;
