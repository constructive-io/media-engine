import { Spinner } from '@constructive-io/ui/spinner';
import { AudioLines, Keyboard, Mic, MicOff, Unplug, Volume2 } from 'lucide-react';

import { cn } from '../shared/cn';
import type { Showing } from './types';

/** What each thing the page can be doing is called, and a line on what to do about it. */
export function said(showing: Showing, { aloud, mic }: { aloud: boolean; mic: boolean }): { title: string; hint: string } {
  switch (showing) {
    case 'connecting':
      return { title: 'Connecting', hint: 'Reaching the engine' };
    case 'lost':
      return { title: 'Disconnected', hint: 'Trying to reach the engine again' };
    case 'off':
      return { title: 'Microphone off', hint: 'Turn it on to speak, or type a turn' };
    case 'typed':
      return { title: 'Typed turns', hint: aloud ? 'Nothing is listening here. Answers are still said aloud' : 'Nothing is listening here: type a turn' };
    case 'listening':
      return { title: 'Listening', hint: 'Speak whenever you like' };
    case 'hearing':
      return { title: 'Hearing you', hint: 'It answers when you stop' };
    case 'thinking':
      return { title: 'Thinking', hint: 'Writing the answer' };
    case 'speaking':
      return { title: aloud ? 'Speaking' : 'Answering', hint: mic ? 'Speak over it to stop it' : 'Stop it whenever you like' };
  }
}

const TONE: Record<Showing, string> = {
  connecting: 'bg-muted text-muted-foreground',
  lost: 'bg-destructive/15 text-destructive',
  off: 'bg-muted text-muted-foreground',
  typed: 'bg-muted text-muted-foreground',
  listening: 'bg-primary/15 text-primary',
  hearing: 'bg-primary text-primary-foreground',
  thinking: 'bg-warning/15 text-warning',
  speaking: 'bg-info/15 text-info',
};

/** What the page is doing, in a mark and two lines: the one thing always on show. */
export function Presence({ showing, aloud, mic }: { showing: Showing; aloud: boolean; mic: boolean }) {
  const { title, hint } = said(showing, { aloud, mic });
  return (
    <div role="status" data-slot="presence" data-showing={showing} className="flex min-w-0 items-center gap-3">
      <span className={cn('relative flex size-10 shrink-0 items-center justify-center rounded-full transition-colors duration-300 [&_svg]:size-5', TONE[showing])}>
        {showing === 'listening' && <span className="absolute inset-0 rounded-full bg-primary/20 motion-safe:animate-ping motion-safe:[animation-duration:2.4s]" />}
        {showing === 'connecting' || showing === 'thinking' ? (
          <Spinner decorative />
        ) : showing === 'lost' ? (
          <Unplug />
        ) : showing === 'off' ? (
          <MicOff />
        ) : showing === 'typed' ? (
          <Keyboard />
        ) : showing === 'listening' ? (
          <Mic className="relative" />
        ) : showing === 'hearing' ? (
          <AudioLines />
        ) : (
          <Volume2 />
        )}
      </span>
      <span className="flex min-w-0 flex-col">
        <span className="truncate text-sm leading-tight font-semibold" data-slot="presence-title">
          {title}
        </span>
        <span className="truncate text-xs text-muted-foreground">{hint}</span>
      </span>
    </div>
  );
}
