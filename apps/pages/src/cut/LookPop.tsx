import { Button } from '@constructive-io/ui/button';
import { Input } from '@constructive-io/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Switch } from '@constructive-io/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { Palette, RotateCcw } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Tip } from '../shared/Tip';
import { cn } from '../shared/cn';
import { say } from '../shared/toasts';
import { Dial } from './Dial';
import type { Look } from './types';

const STYLES: Record<string, [string, string]> = {
  pop: ['Pop', 'A few big words at a time'],
  lines: ['Lines', 'A line of up to eight words'],
  card: ['Card', 'Capitals on a box, the word being said in the accent'],
  chip: ['Chip', 'White words, the one being said on a chip'],
  off: ['Off', 'No captions'],
};
const SWATCHES = ['#ffffff', '#111111', '#ffd400', '#01a1ff', '#e4572e', '#2a6fdb', '#19a974', '#f4f1ea'];

/** A colour chosen from a few, or typed as six hex digits; `rest` gives it back to the render. */
function Colour({ label, value, fallback, slot, onSet }: { label: string; value: string | undefined; fallback: string; slot: string; onSet(value: string | null): void }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState(value ?? '');
  useEffect(() => setTyped(value ?? ''), [value, open]);
  const set = (next: string | null) => {
    setOpen(false);
    if (next !== (value ?? null)) onSet(next);
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" className="justify-start gap-2" data-slot={slot}>
          <span className="size-3.5 shrink-0 rounded-full border" style={{ background: value ?? fallback }} />
          {label}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="flex w-56 flex-col gap-2.5 p-3" data-slot="colour-popover">
        <div className="grid grid-cols-8 gap-1.5">
          {SWATCHES.map((one) => (
            <button key={one} type="button" aria-label={one} data-colour={one} onClick={() => set(one)} className={cn('size-5 rounded-full border outline-none focus-visible:ring-2 focus-visible:ring-ring', value === one && 'ring-2 ring-primary')} style={{ background: one }} />
          ))}
        </div>
        <Input
          size="sm"
          aria-label={`${label}: six hex digits`}
          placeholder="#01a1ff"
          value={typed}
          className="tabular"
          onChange={(event) => setTyped(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'Enter') return;
            event.preventDefault();
            if (/^#?[0-9a-fA-F]{6}$/.test(typed.trim())) set(`#${typed.trim().replace('#', '').toLowerCase()}`);
            else say.info({ message: 'A colour is six hex digits, as in #01a1ff' });
          }}
        />
        <Button variant="ghost" size="xs" className="self-start" disabled={!value} onClick={() => set(null)}>
          <RotateCcw />
          The render’s own
        </Button>
      </PopoverContent>
    </Popover>
  );
}

export type CaptionsAsked = { style?: string; colour?: string | null; accent?: string | null; box?: string | null; upper?: boolean; at?: number | null; size?: number | null; shade?: boolean | null; font?: string | null };
export type GradeAsked = { log?: boolean; contrast?: number | null; saturation?: number | null; brightness?: number | null; warmth?: number | null };

/**
 * How the whole short looks, behind one button: its captions, its shape and loudness, and its colour. Each is the
 * script's own mark (`[captions]`, `[output]`, `[grade]`), written again as it is changed here.
 */
export function LookPop({ look, onCaptions, onOutput, onGrade }: { look: Look; onCaptions(asked: CaptionsAsked): void; onOutput(asked: { aspect?: string; loud?: number }): void; onGrade(asked: GradeAsked): void }) {
  const [open, setOpen] = useState(false);
  const [font, setFont] = useState(look.captions.font ?? '');
  useEffect(() => setFont(look.captions.font ?? ''), [look.captions.font, open]);
  const captions = look.captions;
  const style = captions.style;
  const size = { pop: 0.075, lines: 0.048, card: 0.1, chip: 0.093 }[style] ?? 0.075;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tip text="How the short looks: captions, shape, loudness, colour" side="bottom">
        <PopoverTrigger asChild>
          <Button variant="outline" size="sm" aria-label="How the short looks" data-slot="look-toggle">
            <Palette />
            <span className="max-md:hidden">Look</span>
          </Button>
        </PopoverTrigger>
      </Tip>
      <PopoverContent align="end" className="flex max-h-[calc(100vh-4.5rem)] w-[26rem] max-w-[calc(100vw-1.5rem)] flex-col gap-4 overflow-y-auto p-4" data-slot="look">
        <section className="flex flex-col gap-2.5">
          <h2 className="text-sm font-semibold">Captions</h2>
          <ToggleGroup variant="outline" size="sm" className="w-full" value={[style]} onValueChange={(values: string[]) => values[0] && values[0] !== style && onCaptions({ style: values[0] })} data-slot="caption-style">
            {look.styles.map((one) => (
              <ToggleGroupItem key={one} value={one} className="flex-1" title={STYLES[one]?.[1]}>
                {STYLES[one]?.[0] ?? one}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <p className="text-xs text-muted-foreground">{STYLES[style]?.[1]}. Drawn roughly on the picture; true in the preview.</p>
          {style !== 'off' && (
            <>
              <div className="flex flex-wrap gap-1.5">
                <Colour label="Words" slot="colour-words" value={captions.colour} fallback={style === 'card' ? '#111111' : '#ffffff'} onSet={(colour) => onCaptions({ colour })} />
                <Colour label="Accent" slot="colour-accent" value={captions.highlight} fallback="#ffd400" onSet={(accent) => onCaptions({ accent })} />
                {style === 'card' && <Colour label="Box" slot="colour-box" value={captions.box} fallback="#ffffff" onSet={(box) => onCaptions({ box })} />}
              </div>
              <Dial label="How far down" unit="%" min={5} max={95} step={1} value={Math.round(captions.place * 100)} slot="caption-at" resting={captions.at == null} rest={() => onCaptions({ at: null })} onSet={(value) => onCaptions({ at: value / 100 })} />
              <Dial label="Size" unit=" px" min={24} max={220} step={2} value={captions.size ?? Math.round(1080 * size)} slot="caption-size" resting={captions.size == null} rest={() => onCaptions({ size: null })} onSet={(value) => onCaptions({ size: value })} />
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={captions.upper} onCheckedChange={(checked) => onCaptions({ upper: checked })} data-slot="caption-upper" />
                  Capitals
                </label>
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={captions.shade == null ? style === 'chip' : !!captions.shade} onCheckedChange={(checked) => onCaptions({ shade: checked })} data-slot="caption-shade" />
                  Shade the bottom
                </label>
              </div>
              <label className="flex items-center gap-3 text-sm">
                <span className="w-24 shrink-0">Font</span>
                <Input
                  size="sm"
                  aria-label="The captions' font: a font's name, or a font file"
                  placeholder="The engine's own"
                  value={font}
                  data-slot="caption-font"
                  onChange={(event) => setFont(event.target.value)}
                  onKeyDown={(event) => event.key === 'Enter' && (event.target as HTMLElement).blur()}
                  onBlur={() => font.trim() !== (captions.font ?? '') && onCaptions({ font: font.trim() || null })}
                />
              </label>
            </>
          )}
        </section>
        <section className="flex flex-col gap-2.5 border-t pt-4">
          <h2 className="text-sm font-semibold">What is made</h2>
          <ToggleGroup variant="outline" size="sm" className="w-full" value={[look.aspect]} onValueChange={(values: string[]) => values[0] && values[0] !== look.aspect && onOutput({ aspect: values[0] })} data-slot="aspect">
            {look.aspects.map((one) => (
              <ToggleGroupItem key={one} value={one} className="flex-1">
                {one}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <Dial label="Loudness" unit=" LUFS" min={-24} max={-9} step={0.5} value={look.loud} slot="loud" pad onSet={(loud) => onOutput({ loud })} />
        </section>
        <section className="flex flex-col gap-2.5 border-t pt-4">
          <h2 className="text-sm font-semibold">Colour</h2>
          <label className="flex items-start gap-2.5 text-sm">
            <Switch checked={!!look.grade.log} onCheckedChange={(checked) => onGrade({ log: checked })} className="mt-0.5" data-slot="grade-log" />
            <span>
              Shot flat (a log profile)
              <span className="block text-xs text-muted-foreground">Black, white and colour are brought back for a phone.</span>
            </span>
          </label>
          <Dial label="Contrast" min={0.5} max={1.5} step={0.01} value={look.grade.contrast ?? 1} slot="grade-contrast" resting={look.grade.contrast == null} rest={() => onGrade({ contrast: null })} onSet={(contrast) => onGrade({ contrast })} />
          <Dial label="Saturation" min={0} max={2} step={0.01} value={look.grade.saturation ?? 1} slot="grade-saturation" resting={look.grade.saturation == null} rest={() => onGrade({ saturation: null })} onSet={(saturation) => onGrade({ saturation })} />
          <Dial label="Brightness" min={-0.3} max={0.3} step={0.01} value={look.grade.brightness ?? 0} slot="grade-brightness" resting={look.grade.brightness == null} rest={() => onGrade({ brightness: null })} onSet={(brightness) => onGrade({ brightness })} />
          <Dial label="Warmth" min={-0.5} max={0.5} step={0.01} value={look.grade.warmth ?? 0} slot="grade-warmth" resting={look.grade.warmth == null} rest={() => onGrade({ warmth: null })} onSet={(warmth) => onGrade({ warmth })} />
          <p className="text-xs text-muted-foreground">Tinted roughly here; warmth and a log profile show in the preview.{look.grade.lut ? ` A LUT is set in the script (${look.grade.lut}) and is kept.` : ''}</p>
        </section>
      </PopoverContent>
    </Popover>
  );
}
