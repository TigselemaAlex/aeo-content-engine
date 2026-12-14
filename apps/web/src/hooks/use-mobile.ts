import * as React from "react";

/** Screen width, in CSS pixels, from which the layout counts as desktop (Tailwind's `md`). */
const MOBILE_BREAKPOINT = 768;
/** Media query that matches screens narrower than `MOBILE_BREAKPOINT` (767 px or less). */
const query = `(max-width: ${MOBILE_BREAKPOINT - 1}px)`;

/** Call `onChange` whenever the screen crosses the mobile breakpoint; return the unsubscribe function. */
function subscribe(onChange: () => void) {
  const mql = window.matchMedia(query);
  mql.addEventListener("change", onChange);
  return () => mql.removeEventListener("change", onChange);
}

/**
 * Tell whether the screen is narrower than 768 CSS pixels.
 *
 * Reads the media query through `useSyncExternalStore`, so the component
 * re-renders when the window crosses the breakpoint and no state is set inside
 * an effect. The server render has no screen, so it answers `false` (desktop);
 * on a phone the first client render corrects it.
 *
 * @returns `true` when the width is 767 px or less, `false` otherwise.
 */
export function useIsMobile() {
  return React.useSyncExternalStore(
    subscribe,
    () => window.matchMedia(query).matches,
    () => false,
  );
}
