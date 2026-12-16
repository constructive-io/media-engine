import { Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@constructive-io/ui/command';
import { Kbd, KbdGroup } from '@constructive-io/ui/kbd';
import { useEffect, useMemo, useRef } from 'react';

import type { KeyGroup, KeyLine } from './Keys';
import { overlaid } from './pressed';

// The names the lists of keys write, as the browser names them.
const NAMED: Record<string, string> = { Space: ' ', '←': 'ArrowLeft', '→': 'ArrowRight', '↑': 'ArrowUp', '↓': 'ArrowDown', Enter: 'Enter', Home: 'Home', End: 'End', Delete: 'Delete', '?': '?' };

/** The key a line is chosen by, as it is pressed: the one it says, when it says one plain key. */
function pressOf(line: KeyLine): string | null {
  if (line.press) return line.press;
  if (line.keys.length !== 1) return null;
  const key = line.keys[0];
  if (/^[A-Z0-9]$/.test(key)) return key.toLowerCase();
  return NAMED[key] ?? null;
}

/** Press a key for the person: the page's own keys take it, as if it came from the keyboard. */
function press(spoken: string): void {
  const parts = spoken.split('+');
  const key = parts.pop()!;
  const init: KeyboardEventInit = { key, bubbles: true, cancelable: true, shiftKey: parts.includes('Shift'), metaKey: parts.includes('Meta'), ctrlKey: parts.includes('Ctrl'), altKey: parts.includes('Alt') };
  document.body.dispatchEvent(new KeyboardEvent('keydown', init));
}

/** A line is found by every word typed being somewhere in what it does, its part of the page, or its key. */
const matches = (value: string, search: string, keywords?: string[]): number => {
  const text = `${value} ${(keywords ?? []).join(' ')}`.toLowerCase();
  return search.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word)) ? 1 : 0;
};

type Choice = { id: string; group: string; does: string; keys: string[]; act(): void };

function choices(groups: KeyGroup[]): Choice[] {
  const found: Choice[] = [];
  const seen = new Set<string>();
  for (const group of groups) {
    for (const line of group.keys.flatMap((one) => one.each ?? [one])) {
      if (line.quiet) continue;
      const key = line.run ? null : pressOf(line);
      if (!line.run && !key) continue;
      const id = `${group.title}: ${line.does}`;
      if (seen.has(id)) continue;
      seen.add(id);
      found.push({ id, group: group.title, does: line.does, keys: line.keys, act: line.run ?? (() => press(key!)) });
    }
  }
  return found;
}

/**
 * Everything the page can do, in one list to search: opened with ⌘K (Ctrl-K), the same on every page. Each line
 * shows the key that does the same. Choosing a line closes the list, then does it, so what it does lands on the
 * page and not on the list.
 */
export function Palette({ open, onOpenChange, groups }: { open: boolean; onOpenChange(open: boolean): void; groups: KeyGroup[] }) {
  const all = useMemo(() => choices(groups), [groups]);
  const titles = useMemo(() => [...new Set(all.map((one) => one.group))], [all]);
  const waiting = useRef(0);
  useEffect(() => () => window.cancelAnimationFrame(waiting.current), []);

  const choose = (choice: Choice) => {
    onOpenChange(false);
    const from = performance.now();
    // The page's keys are its own again once the list is gone.
    const when = () => {
      if (document.querySelector('[role="dialog"], [role="alertdialog"], [role="menu"]') && performance.now() - from < 1000) waiting.current = window.requestAnimationFrame(when);
      else choice.act();
    };
    waiting.current = window.requestAnimationFrame(when);
  };

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} label="Everything this page can do" className="max-h-none" shouldFilter={false}>
      <Command data-slot="palette" filter={matches}>
        <CommandInput placeholder="Search what this page can do" aria-label="Search what this page can do" />
        <CommandList className="max-h-[min(26rem,calc(80dvh-5rem))]">
          <CommandEmpty>Nothing by that name. Try a plainer word.</CommandEmpty>
          {titles.map((title) => (
            <CommandGroup key={title} heading={title}>
              {all
                .filter((one) => one.group === title)
                .map((one) => (
                  <CommandItem key={one.id} value={one.id} keywords={[one.does, ...one.keys]} onSelect={() => choose(one)} data-slot="palette-item">
                    <span className="min-w-0 flex-1">{one.does}</span>
                    {one.keys.length > 0 && (
                      <KbdGroup className="ms-auto shrink-0">
                        {one.keys.map((key) => (
                          <Kbd key={key}>{key}</Kbd>
                        ))}
                      </KbdGroup>
                    )}
                  </CommandItem>
                ))}
            </CommandGroup>
          ))}
        </CommandList>
      </Command>
    </CommandDialog>
  );
}

/** ⌘K (Ctrl-K) opens the list from anywhere on the page, a field included; not while a card or a menu is open. */
export function usePaletteKey(open: boolean, onOpenChange: (open: boolean) => void): void {
  const now = useRef(open);
  now.current = open;
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.shiftKey || event.altKey || event.key.toLowerCase() !== 'k') return;
      if (!now.current && overlaid()) return;
      event.preventDefault();
      onOpenChange(!now.current);
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, [onOpenChange]);
}
