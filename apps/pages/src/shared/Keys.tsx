import { Dialog, DialogDescription, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Kbd, KbdGroup } from '@constructive-io/ui/kbd';

/** What a key does, for the overlay: the keys pressed together, and the words. */
export type KeyLine = { keys: string[]; does: string };

/** The page's keys, listed over it: opened with `?`. */
export function Keys({ open, onOpenChange, groups }: { open: boolean; onOpenChange(open: boolean): void; groups: { title: string; keys: KeyLine[] }[] }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogPopup className="sm:max-w-xl" data-slot="keys">
        <DialogHeader>
          <DialogTitle>Keys</DialogTitle>
          <DialogDescription>Everything here can be done with the pointer too.</DialogDescription>
        </DialogHeader>
        <DialogPanel className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
          {groups.map((group) => (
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
