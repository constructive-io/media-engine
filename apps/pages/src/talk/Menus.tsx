import { Button } from '@constructive-io/ui/button';
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@constructive-io/ui/dropdown-menu';
import { Kbd } from '@constructive-io/ui/kbd';
import { Tooltip, TooltipContent, TooltipTrigger } from '@constructive-io/ui/tooltip';
import { ChevronDown, ClipboardCopy, Ellipsis, MessageSquarePlus } from 'lucide-react';
import type { ReactElement, ReactNode } from 'react';

import type { Device } from './sound';
import type { About, MicSettings } from './types';

/** What a control does, and the key that does the same, shown when it is pointed at or has the focus. */
export function Tip({ text, keys, side = 'top', children }: { text: ReactNode; keys?: string; side?: 'top' | 'bottom' | 'left' | 'right'; children: ReactElement }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent side={side}>
        <span className="flex items-center gap-2">
          {text}
          {keys && <Kbd>{keys}</Kbd>}
        </span>
      </TooltipContent>
    </Tooltip>
  );
}

const Note = ({ children }: { children: ReactNode }) => <p className="max-w-72 px-2 py-1.5 text-xs text-muted-foreground">{children}</p>;

/** Which microphone is listened to, and what the browser does to its sound: beside the microphone's button. */
export function MicMenu({
  disabled,
  on,
  devices,
  opened,
  settings,
  onChange,
}: {
  disabled: boolean;
  on: boolean;
  devices: Device[];
  /** The microphone that is open, as the browser knows it. */
  opened: string;
  settings: MicSettings;
  onChange(next: Partial<MicSettings>): void;
}) {
  const chosen = devices.some((device) => device.id === settings.device) ? settings.device : '';
  const system = on && !chosen ? devices.find((device) => device.id === opened)?.label : undefined;
  return (
    <DropdownMenu>
      <Tip text="Which microphone, and how it is cleaned up">
        <DropdownMenuTrigger asChild>
          <Button type="button" variant="outline" size="icon" className="w-7" aria-label="Microphone settings" disabled={disabled} data-slot="mic-menu">
            <ChevronDown className="opacity-70" />
          </Button>
        </DropdownMenuTrigger>
      </Tip>
      <DropdownMenuContent align="start" side="top" className="w-80 max-w-[calc(100vw-1rem)]" data-slot="mic-menu-content">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Microphone</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={chosen} onValueChange={(value) => onChange({ device: value as string })}>
            <DropdownMenuRadioItem value="" data-device="">
              <span className="flex min-w-0 flex-col">
                <span>The system’s own choice</span>
                {system && <span className="truncate text-xs text-muted-foreground">{system}</span>}
              </span>
            </DropdownMenuRadioItem>
            {devices.map((device) => (
              <DropdownMenuRadioItem key={device.id} value={device.id} data-device={device.label}>
                <span className="truncate">{device.label}</span>
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
          {devices.length === 0 && <Note>The browser names the others once the microphone has been turned on.</Note>}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Done to its sound by the browser</DropdownMenuLabel>
          <DropdownMenuCheckboxItem checked={settings.echo} onCheckedChange={(echo) => onChange({ echo })} data-setting="echo">
            Take the answer back out
          </DropdownMenuCheckboxItem>
          <DropdownMenuCheckboxItem checked={settings.noise} onCheckedChange={(noise) => onChange({ noise })} data-setting="noise">
            Quieten the room
          </DropdownMenuCheckboxItem>
          <DropdownMenuCheckboxItem checked={settings.level} onCheckedChange={(level) => onChange({ level })} data-setting="level">
            Even out how loud you are
          </DropdownMenuCheckboxItem>
          <Note>{settings.echo ? 'If it still stops at the sound of its own answers, wear headphones.' : 'It now hears its own answers and will stop at them: wear headphones.'}</Note>
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** What is done to the whole conversation, and what is on the other end of it. */
export function MoreMenu({ about, any, timings, onTimings, onAfresh, onCopy }: { about: About | null; any: boolean; timings: boolean; onTimings(shown: boolean): void; onAfresh(): void; onCopy(): void }) {
  const parts: [string, string | undefined][] = about
    ? [
        ['Answers', about.text],
        ['Voice', about.speech],
        ['Hearing', about.hears ? [about.transcription, about.ears && `speech told from the room by ${about.ears}`].filter(Boolean).join(', ') : 'nothing: turns are typed'],
      ]
    : [];
  return (
    <DropdownMenu>
      <Tip text="More" side="bottom">
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label="More" data-slot="more-menu">
            <Ellipsis />
          </Button>
        </DropdownMenuTrigger>
      </Tip>
      <DropdownMenuContent align="end" className="w-80 max-w-[calc(100vw-1rem)]" data-slot="more-menu-content">
        <DropdownMenuItem onClick={onAfresh} data-slot="afresh">
          <MessageSquarePlus />
          Start a new conversation
        </DropdownMenuItem>
        <DropdownMenuItem onClick={onCopy} disabled={!any} data-slot="copy">
          <ClipboardCopy />
          Copy the conversation
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuCheckboxItem checked={timings} onCheckedChange={onTimings} data-slot="timings">
          Show how long each turn waited
        </DropdownMenuCheckboxItem>
        {parts.some(([, model]) => model) && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuLabel>Talking with</DropdownMenuLabel>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 px-2 pb-2 text-xs" data-slot="about">
                {parts.map(
                  ([part, model]) =>
                    model && (
                      <div key={part} className="contents">
                        <dt className="text-muted-foreground">{part}</dt>
                        <dd className="[overflow-wrap:anywhere]">{model}</dd>
                      </div>
                    ),
                )}
              </dl>
              <Note>Nothing of a conversation is kept: it is gone when this page is closed.</Note>
            </DropdownMenuGroup>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
