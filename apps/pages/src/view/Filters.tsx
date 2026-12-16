import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { Input } from '@constructive-io/ui/input';
import { Label } from '@constructive-io/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { ListFilter, X } from 'lucide-react';

import { Tip } from '../shared/Tip';
import { type Filters, NO_FILTERS } from './types';

const PLACE = { folder: 'In the folder', floor: 'On the floor', all: 'Both' } as const;
const KIND = { '': 'All', photo: 'Photos', video: 'Videos', audio: 'Recordings' } as const;
const RATED = { '': 'All', todo: 'To go', done: 'Rated' } as const;
const STARS = { '': 'Any', '0': 'No stars', '1': '1+', '2': '2+', '3': '3+', '4': '4+', '5': '5' } as const;
const FLAG = { '': 'Any', pick: 'Picked', keep: 'Not rejected', reject: 'Rejected', none: 'Neither' } as const;

/** The filters that are on, each in words, with what turning it off sets. */
export function active(filters: Filters): { key: keyof Filters; label: string }[] {
  const out: { key: keyof Filters; label: string }[] = [];
  if (filters.place !== 'folder') out.push({ key: 'place', label: filters.place === 'floor' ? 'On the cutting room floor' : 'Folder and floor' });
  if (filters.rated) out.push({ key: 'rated', label: filters.rated === 'todo' ? 'To go: not rated yet' : 'Rated' });
  if (filters.kind) out.push({ key: 'kind', label: KIND[filters.kind] });
  if (filters.stars) out.push({ key: 'stars', label: filters.stars === '0' ? 'No stars' : filters.stars === '5' ? '5 stars' : `${filters.stars} stars or more` });
  if (filters.flag) out.push({ key: 'flag', label: FLAG[filters.flag] });
  if (filters.text.trim()) out.push({ key: 'text', label: `Name or tag has “${filters.text.trim()}”` });
  return out;
}

function Choice<K extends string>({ label, options, value, onChange }: { label: string; options: Record<K, string>; value: K; onChange(value: K): void }) {
  // The choice that asks for nothing ('') comes first, whatever order the others are written in.
  const order = (Object.keys(options) as K[]).sort((a, b) => Number(b === '') - Number(a === ''));
  return (
    <div className="flex flex-col gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      <ToggleGroup
        variant="outline"
        size="sm"
        value={[value || 'any']}
        onValueChange={(values: string[]) => values.length && onChange((values[0] === 'any' ? '' : values[0]) as K)}
        aria-label={label}
        className="flex-wrap justify-start"
      >
        {order.map((key) => (
          <ToggleGroupItem key={key} value={key || 'any'} data-filter={`${label}:${key}`}>
            {options[key]}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  );
}

/** One button for every filter: what is shown of the folder. */
export function FilterButton({ filters, onChange, open, onOpenChange }: { filters: Filters; onChange(filters: Filters): void; open: boolean; onOpenChange(open: boolean): void }) {
  const on = active(filters).length;
  const set = <K extends keyof Filters>(key: K, value: Filters[K]) => onChange({ ...filters, [key]: value });
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <Tip text="Filter what is shown" keys="F" side="bottom">
        <PopoverTrigger asChild>
          <Button variant="outline" size="sm" data-slot="filter-button" aria-label="Filter">
            <ListFilter />
            <span className="max-sm:hidden">Filter</span>
            {on > 0 && (
              <Badge variant="default" size="sm" className="-me-1">
                {on}
              </Badge>
            )}
          </Button>
        </PopoverTrigger>
      </Tip>
      <PopoverContent align="end" className="flex w-[26rem] max-w-[calc(100vw-1.5rem)] flex-col gap-3.5" data-slot="filters">
        <Choice label="Progress" options={RATED} value={filters.rated} onChange={(value) => set('rated', value)} />
        <Choice label="Stars" options={STARS} value={filters.stars} onChange={(value) => set('stars', value)} />
        <Choice label="Pick or reject" options={FLAG} value={filters.flag} onChange={(value) => set('flag', value)} />
        <Choice label="Kind" options={KIND} value={filters.kind} onChange={(value) => set('kind', value)} />
        <Choice label="Where" options={PLACE} value={filters.place} onChange={(value) => set('place', value)} />
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="filter-text" className="text-xs text-muted-foreground">
            Name or tag
          </Label>
          <Input id="filter-text" size="sm" placeholder="part of a name, or a tag" value={filters.text} onChange={(event) => set('text', event.target.value)} />
        </div>
        <Button variant="ghost" size="sm" disabled={!on} onClick={() => onChange(NO_FILTERS)} className="self-end">
          Clear all filters
        </Button>
      </PopoverContent>
    </Popover>
  );
}

/** The filters that are on, each one a click from off, and all of them one click from off. */
export function FilterChips({ filters, onChange, shown, of }: { filters: Filters; onChange(filters: Filters): void; shown: number; of: number }) {
  const on = active(filters);
  if (!on.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs" data-slot="filter-chips">
      <span className="text-muted-foreground">
        Showing {shown.toLocaleString()} of {of.toLocaleString()}:
      </span>
      {on.map((one) => (
        <Badge key={one.key} variant="secondary" className="gap-1 pe-1">
          {one.label}
          <button
            type="button"
            aria-label={`Turn off: ${one.label}`}
            onClick={() => onChange({ ...filters, [one.key]: NO_FILTERS[one.key] })}
            className="rounded-full p-0.5 outline-none hover:bg-foreground/10 focus-visible:ring-2 focus-visible:ring-ring"
          >
            <X className="size-3" />
          </button>
        </Badge>
      ))}
      <Button variant="ghost" size="xs" onClick={() => onChange(NO_FILTERS)} data-slot="clear-filters">
        Clear filters
      </Button>
    </div>
  );
}
