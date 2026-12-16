import { Dialog, DialogDescription, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Kbd, KbdGroup } from '@constructive-io/ui/kbd';

/**
 * What a key does: the keys pressed together, and the words. The same lines fill the list of keys (`?`) and
 * the list of everything the page can do (`⌘K`), so the two never say different things.
 *
 * In the second list a line is something to choose. A line with one plain key (`P`, `Space`, `Home`) is chosen
 * by pressing that key for the person; `press` names the key where the line does not (`Shift+ArrowLeft`), `run`
 * does it without a key, and `each` splits a line that speaks of several keys at once (`←` `→`) into one line a
 * key. `quiet` keeps a line out of that list: something done with the pointer, or to what is open.
 */
export type KeyLine = { keys: string[]; does: string; press?: string; run?: () => void; each?: KeyLine[]; quiet?: boolean };
export type KeyGroup = { title: string; keys: KeyLine[] };

/** The page's keys, listed over it: opened with `?`. */
export function Keys({ open, onOpenChange, groups }: { open: boolean; onOpenChange(open: boolean): void; groups: KeyGroup[] }) {
  const shown = groups.map((group) => ({ ...group, keys: group.keys.filter((line) => line.keys.length) })).filter((group) => group.keys.length);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogPopup className="sm:max-w-xl" data-slot="keys">
        <DialogHeader>
          <DialogTitle>Keys</DialogTitle>
          <DialogDescription>
            Everything here can be done with the pointer too. <Kbd>⌘K</Kbd> lists everything the page can do, to search and choose.
          </DialogDescription>
        </DialogHeader>
        <DialogPanel className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
          {shown.map((group) => (
            <section key={group.title} className="flex flex-col gap-2">
              <h3 className="text-xs font-medium text-muted-foreground">{group.title}</h3>
              {group.keys.map((line) => (
                <div key={line.does} className="flex items-center justify-between gap-4 text-sm">
                  <span>{line.does}</span>
                  <KbdGroup>
                    {line.keys.map((key) => (
                      <Kbd key={key}>{key}</Kbd>
                    ))}
                  </KbdGroup>
                </div>
              ))}
            </section>
          ))}
        </DialogPanel>
      </DialogPopup>
    </Dialog>
  );
}
