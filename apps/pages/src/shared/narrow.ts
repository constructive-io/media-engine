import { useSyncExternalStore } from 'react';

/** Below this the window is a phone's: what sits beside the work on a wide window comes up over it as a sheet. */
export const NARROW = '(max-width: 639px)';

/** Whether the window is as narrow as a phone's, kept current as it is resized or turned. */
export function useNarrow(query = NARROW): boolean {
  return useSyncExternalStore(
    (changed) => {
      const media = window.matchMedia(query);
      media.addEventListener('change', changed);
      return () => media.removeEventListener('change', changed);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );
}
