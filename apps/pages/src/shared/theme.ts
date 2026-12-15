import { useEffect, useState } from 'react';

export type Theme = 'light' | 'dark';

/** The page in the colours the machine is set to, light or dark, and changed with it. `?theme=dark` (or
 * `light`) in the address says which, whatever the machine says. */
export function useTheme(): Theme {
  const asked = new URLSearchParams(location.search).get('theme');
  const media = window.matchMedia('(prefers-color-scheme: dark)');
  const [dark, setDark] = useState(asked ? asked === 'dark' : media.matches);
  useEffect(() => {
    if (asked) return;
    const changed = () => setDark(media.matches);
    media.addEventListener('change', changed);
    return () => media.removeEventListener('change', changed);
  }, [asked, media]);
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light';
  }, [dark]);
  return dark ? 'dark' : 'light';
}
