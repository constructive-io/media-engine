import { Alert, AlertAction, AlertDescription, AlertTitle } from '@constructive-io/ui/alert';
import { Button } from '@constructive-io/ui/button';
import { ButtonGroup } from '@constructive-io/ui/button-group';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Input } from '@constructive-io/ui/input';
import { Kbd } from '@constructive-io/ui/kbd';
import { Spinner } from '@constructive-io/ui/spinner';
import { toast } from '@constructive-io/ui/toast';
import { AudioLines, CircleHelp, Mic as MicIcon, MicOff, SendHorizontal, Square, TriangleAlert, Unplug, Volume2, VolumeX } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';

import { cn } from '../shared/cn';
import { type KeyLine, Keys } from '../shared/Keys';
import { Frame } from './Frame';
import { Line } from './line';
import { MicMenu, MoreMenu, Tip } from './Menus';
import { Meter } from './Meter';
import { Presence } from './Presence';
import { type Device, Mic, Player, type Trouble, audio, microphones, whyNot } from './sound';
import { Transcript } from './Transcript';
import { type About, type Doing, type Entry, type MicSettings, type Reach, type Sentence, type Showing, type Timing, written } from './types';

const KEYS: { title: string; keys: KeyLine[] }[] = [
  {
    title: 'The conversation',
    keys: [
      { keys: ['M'], does: 'Microphone on or off' },
      { keys: ['Esc'], does: 'Stop the answer' },
      { keys: ['/'], does: 'Type a turn' },
      { keys: ['Enter'], does: 'Send what is typed' },
    ],
  },
  {
    title: 'The page',
    keys: [
      { keys: ['S'], does: 'Answers aloud, or only written' },
      { keys: ['?'], does: 'These keys' },
    ],
  },
];

/** What is kept from one visit to the next, in the browser. */
function kept<T>(name: string, otherwise: T): T {
  try {
    const found = localStorage.getItem(`media-talk:${name}`);
    return found === null ? otherwise : (JSON.parse(found) as T);
  } catch {
    return otherwise;
  }
}

function keep(name: string, value: unknown): void {
  try {
    localStorage.setItem(`media-talk:${name}`, JSON.stringify(value));
  } catch {
    /* a browser that keeps nothing: it is asked again next time */
  }
}

type Conversation = { entries: Entry[]; answer: number | null; next: number };
type Happened =
  | { is: 'you'; text: string }
  | { is: 'said'; sentence: number; text: string }
  | { is: 'sentence'; sentence: number; at: Sentence['at'] }
  | { is: 'hush' }
  | { is: 'unsaid' }
  | { is: 'timing'; timing: Timing }
  | { is: 'trouble'; text: string }
  | { is: 'note'; text: string }
  | { is: 'done' }
  | { is: 'afresh' };

const NOTHING: Conversation = { entries: [], answer: null, next: 1 };

function conversation(was: Conversation, happened: Happened): Conversation {
  const add = (entry: Entry, answer: number | null = was.answer): Conversation => ({ entries: [...was.entries, entry], answer, next: was.next + 1 });
  switch (happened.is) {
    case 'you':
      return add({ kind: 'you', id: was.next, text: happened.text }, null);
    case 'said': {
      const sentence: Sentence = { id: happened.sentence, text: happened.text, at: 'written' };
      if (was.answer === null) return add({ kind: 'it', id: was.next, sentences: [sentence] }, was.next);
      return { ...was, entries: was.entries.map((entry) => (entry.kind === 'it' && entry.id === was.answer ? { ...entry, sentences: [...entry.sentences, sentence] } : entry)) };
    }
    case 'sentence':
      return {
        ...was,
        entries: was.entries.map((entry) =>
          entry.kind === 'it' && entry.sentences.some((sentence) => sentence.id === happened.sentence && sentence.at !== 'dropped')
            ? { ...entry, sentences: entry.sentences.map((sentence) => (sentence.id === happened.sentence && sentence.at !== 'dropped' ? { ...sentence, at: happened.at } : sentence)) }
            : entry,
        ),
      };
    case 'hush':
      // What was being said was heard in part; what was waiting never was.
      return {
        ...was,
        answer: null,
        entries: was.entries.map((entry) => {
          if (entry.kind !== 'it') return entry;
          const cut = entry.sentences.some((sentence) => sentence.at === 'written' || sentence.at === 'sounding');
          if (!cut && entry.id !== was.answer) return entry;
          return { ...entry, stopped: true, sentences: entry.sentences.map((sentence) => (sentence.at === 'written' ? { ...sentence, at: 'dropped' } : sentence.at === 'sounding' ? { ...sentence, at: 'said' } : sentence)) };
        }),
      };
    case 'unsaid':
      // Answers are no longer said aloud: nothing is being said, and what was waiting stays unsaid.
      return { ...was, entries: was.entries.map((entry) => (entry.kind === 'it' && entry.sentences.some((sentence) => sentence.at === 'sounding') ? { ...entry, sentences: entry.sentences.map((sentence) => (sentence.at === 'sounding' ? { ...sentence, at: 'said' } : sentence)) } : entry)) };
    case 'timing':
      return { ...was, entries: was.entries.map((entry) => (entry.kind === 'it' && entry.id === was.answer ? { ...entry, timing: happened.timing } : entry)) };
    case 'trouble':
      return add({ kind: 'trouble', id: was.next, text: happened.text });
    case 'note':
      return add({ kind: 'note', id: was.next, text: happened.text });
    case 'done':
      return { ...was, answer: null };
    case 'afresh':
      return { ...NOTHING, next: was.next };
  }
}

const typing = (target: EventTarget | null): boolean => target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName));

export function App() {
  const [reach, setReach] = useState<Reach>('connecting');
  const [about, setAbout] = useState<About | null>(null);
  const [doing, setDoing] = useState<Doing>('listening');
  const [hearing, setHearing] = useState(false);
  const [sounding, setSounding] = useState(false);
  const [talk, happened] = useReducer(conversation, NOTHING);
  const [words, setWords] = useState('');
  const [keys, setKeys] = useState(false);

  const [mic, setMic] = useState<'off' | 'opening' | 'on'>('off');
  const [trouble, setTrouble] = useState<Trouble | null>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [opened, setOpened] = useState('');
  const [settings, setSettings] = useState<MicSettings>(() => ({ device: kept('device', ''), echo: kept('echo', true), noise: kept('noise', true), level: kept('level', true) }));
  const [aloud, setAloud] = useState(() => kept('aloud', true));
  const [timings, setTimings] = useState(() => kept('timings', true));

  const line = useRef<Line | null>(null);
  const player = useRef<Player | null>(null);
  const microphone = useRef<Mic | null>(null);
  const asked = useRef(0);
  const sentence = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const fails = useRef(0);
  // An answer was stopped here, and the engine has not yet said it stopped: what is still on its way is let go by.
  const dropping = useRef(false);
  const had = useRef(false);
  had.current = talk.entries.length > 0;

  if (!player.current)
    player.current = new Player({
      started: (id) => happened({ is: 'sentence', sentence: id, at: 'sounding' }),
      ended: (id) => happened({ is: 'sentence', sentence: id, at: 'said' }),
      changed: () => setSounding(player.current!.sounding),
    });

  const closeMic = useCallback(() => {
    asked.current += 1;
    microphone.current?.close();
    microphone.current = null;
    setMic('off');
    setHearing(false);
  }, []);

  const openMic = useCallback(async (how: MicSettings) => {
    const mine = (asked.current += 1);
    microphone.current?.close();
    microphone.current = null;
    setMic('opening');
    setTrouble(null);
    try {
      const made = await Mic.open(
        how,
        (sound) => void line.current?.send(sound),
        () => {
          if (microphone.current !== made) return;
          closeMic();
          toast.warning({ message: 'The microphone went away', description: 'It was unplugged or switched off. Turn it on again to go on speaking.' });
        },
      );
      if (mine !== asked.current) return made.close();
      microphone.current = made;
      setOpened(made.device);
      setMic('on');
      setDevices(await microphones());
    } catch (error) {
      if (mine !== asked.current) return;
      setMic('off');
      setTrouble(whyNot(error));
    }
  }, [closeMic]);

  // The conversation's socket, for as long as the page is open.
  useEffect(() => {
    const sound = player.current!;
    const made = new Line({
      open(again) {
        fails.current = 0;
        dropping.current = false;
        setReach('open');
        setDoing('listening');
        if (again) {
          toast.success({ message: 'Connected again' });
          if (had.current) happened({ is: 'note', text: 'Connected again. It is a new conversation to the engine: nothing above is remembered.' });
        }
      },
      told(told) {
        if (told.type === 'ready') {
          setAbout({ hears: told.hears, text: told.text, speech: told.speech, transcription: told.transcription, ears: told.ears });
          if (!told.hears) closeMic();
        } else if (told.type === 'state') {
          if (told.value !== 'speaking') dropping.current = false;
          else if (dropping.current) return;
          setDoing(told.value);
          setHearing(false);
        } else if (told.type === 'hearing') {
          setHearing(true);
        } else if (told.type === 'heard') {
          happened({ is: 'you', text: told.text });
        } else if (dropping.current && (told.type === 'said' || told.type === 'timing' || told.type === 'done')) {
          /* the last of an answer that was stopped here */
        } else if (told.type === 'said') {
          sentence.current += 1;
          happened({ is: 'said', sentence: sentence.current, text: told.text });
        } else if (told.type === 'hush') {
          sound.quiet();
          happened({ is: 'hush' });
        } else if (told.type === 'timing') {
          happened({ is: 'timing', timing: told });
        } else if (told.type === 'trouble') {
          happened({ is: 'trouble', text: told.text });
        } else if (told.type === 'done') {
          happened({ is: 'done' });
        }
      },
      sound(wav) {
        if (!dropping.current) sound.play(wav, sentence.current);
      },
      lost() {
        // What was being answered went with the conversation.
        sound.quiet();
        happened({ is: 'hush' });
        // A first try that fails is not "disconnected" yet; a second is.
        fails.current += 1;
        setReach((was) => (was !== 'connecting' || fails.current > 1 ? 'lost' : 'connecting'));
        setHearing(false);
        setDoing('listening');
      },
    });
    line.current = made;
    return () => {
      made.close();
      line.current = null;
    };
  }, [closeMic]);

  // The microphone is let go with the page, and the list of them kept up as they come and go.
  useEffect(() => {
    const changed = () => void microphones().then(setDevices);
    navigator.mediaDevices?.addEventListener?.('devicechange', changed);
    return () => {
      navigator.mediaDevices?.removeEventListener?.('devicechange', changed);
      asked.current += 1;
      microphone.current?.close();
      microphone.current = null;
    };
  }, []);

  useEffect(() => {
    player.current!.aloud = aloud;
    if (!aloud) {
      player.current!.quiet();
      happened({ is: 'unsaid' });
    }
  }, [aloud]);

  const answering = reach === 'open' && (doing !== 'listening' || sounding);
  const hears = about?.hears ?? false;
  const showing: Showing =
    reach !== 'open' ? reach : doing === 'thinking' && !sounding ? 'thinking' : doing === 'speaking' || sounding ? 'speaking' : mic === 'on' && hearing ? 'hearing' : mic === 'on' ? 'listening' : hears || about === null ? 'off' : 'typed';

  const stop = useCallback(() => {
    player.current!.quiet();
    happened({ is: 'hush' });
    if (line.current?.send({ type: 'hush' })) dropping.current = true;
  }, []);

  const toggleMic = useCallback(() => {
    if (!hears) return;
    audio();
    if (mic === 'off') void openMic(settings);
    else closeMic();
  }, [hears, mic, openMic, closeMic, settings]);

  const change = useCallback(
    (next: Partial<MicSettings>) => {
      const now = { ...settings, ...next };
      setSettings(now);
      for (const [name, value] of Object.entries(next)) keep(name, value);
      if (mic !== 'off' || next.device !== undefined) void openMic(now);
    },
    [settings, mic, openMic],
  );

  const toggleAloud = useCallback(() => {
    setAloud((was) => {
      keep('aloud', !was);
      return !was;
    });
  }, []);

  const send = (event: FormEvent) => {
    event.preventDefault();
    const text = words.trim();
    if (!text) return;
    audio();
    player.current!.quiet();
    happened({ is: 'hush' });
    if (line.current?.send({ type: 'text', text })) {
      dropping.current = true;
      setWords('');
    }
    else toast.error({ message: 'That was not sent', description: 'The engine is not answering. It is sent when you try again once it is back.' });
  };

  const afresh = () => {
    player.current!.quiet();
    happened({ is: 'afresh' });
    setReach('connecting');
    fails.current = 0;
    setDoing('listening');
    setHearing(false);
    line.current?.afresh();
    input.current?.focus();
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(written(talk.entries));
      toast.success({ message: 'Copied', description: 'The conversation is ready to paste.' });
    } catch {
      toast.error({ message: 'The browser would not copy it' });
    }
  };

  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === 'Escape') {
        if (keys || document.querySelector('[role="menu"], [role="dialog"]')) return;
        if (answering) {
          event.preventDefault();
          stop();
        } else if (typing(event.target)) (event.target as HTMLElement).blur();
        return;
      }
      if (typing(event.target) || event.repeat || document.querySelector('[role="menu"], [role="dialog"]')) return;
      if (event.key === '?') setKeys(true);
      else if (event.key === '/') {
        event.preventDefault();
        input.current?.focus();
      } else if (event.key === 'm' || event.key === 'M') toggleMic();
      else if (event.key === 's' || event.key === 'S') toggleAloud();
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, [answering, keys, stop, toggleMic, toggleAloud]);

  const read = useCallback(() => (player.current!.sounding ? player.current!.level() : (microphone.current?.level() ?? 0)), []);
  const summary = useMemo(() => (about ? [about.text, about.speech && `said by ${about.speech}`].filter(Boolean).join(' · ') : ''), [about]);

  const micTip = !hears && about ? 'Nothing is set to write down what is said, so turns are typed' : mic === 'on' ? 'Turn the microphone off' : mic === 'opening' ? 'Opening the microphone' : 'Turn the microphone on';

  return (
    <Frame
      title="Talk"
      summary={summary && <span data-slot="with">{summary}</span>}
      actions={
        <>
          <Tip text={aloud ? 'Answers are said aloud. Click to have them only written' : 'Answers are only written. Click to have them said aloud'} keys="S" side="bottom">
            <Button variant="ghost" size="icon-sm" aria-label="Say answers aloud" aria-pressed={aloud} data-slot="aloud" onClick={toggleAloud}>
              {aloud ? <Volume2 /> : <VolumeX className="text-muted-foreground" />}
            </Button>
          </Tip>
          <Tip text="Keys" keys="?" side="bottom">
            <Button variant="ghost" size="icon-sm" aria-label="Keys" data-slot="keys-button" onClick={() => setKeys(true)}>
              <CircleHelp />
            </Button>
          </Tip>
          <MoreMenu
            about={about}
            any={talk.entries.length > 0}
            timings={timings}
            onTimings={(shown) => {
              setTimings(shown);
              keep('timings', shown);
            }}
            onAfresh={afresh}
            onCopy={() => void copy()}
          />
        </>
      }
    >
      <Transcript
        entries={talk.entries}
        timings={timings}
        empty={
          <Empty data-slot="empty" className="border-0">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <AudioLines />
              </EmptyMedia>
              <EmptyTitle>{hears || !about ? 'Say something' : 'Type something'}</EmptyTitle>
              <EmptyDescription>
                {mic === 'on'
                  ? 'The microphone is on: speak whenever you like, or type a turn below. The answer is said back a sentence at a time, and stops when you speak over it.'
                  : hears || !about
                  ? 'Turn the microphone on and speak, or type a turn below. The answer is said back a sentence at a time, and stops when you speak over it.'
                  : 'Nothing here is set to write down what is said, so turns are typed below. Each answer is still said aloud, a sentence at a time.'}
              </EmptyDescription>
            </EmptyHeader>
            {hears && mic !== 'on' && (
              <EmptyContent>
                <Button onClick={toggleMic} disabled={mic === 'opening'} data-slot="empty-mic">
                  {mic === 'opening' ? <Spinner decorative /> : <MicIcon />}
                  Turn the microphone on
                  <Kbd className="bg-primary-foreground/15 text-primary-foreground">M</Kbd>
                </Button>
              </EmptyContent>
            )}
          </Empty>
        }
      />

      <div className="shrink-0 px-3 pb-3 sm:px-4 sm:pb-4">
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-2">
          {reach === 'lost' && (
            <Alert variant="warning" data-slot="lost">
              <Unplug />
              <AlertTitle>The engine is not answering</AlertTitle>
              <AlertDescription>
                It is tried again every few seconds. If <code className="font-mono text-xs">media talk</code> was stopped, start it again and this page carries on.
              </AlertDescription>
              <AlertAction>
                <Button size="xs" variant="outline" data-slot="retry" onClick={() => line.current?.now()}>
                  Try now
                </Button>
              </AlertAction>
            </Alert>
          )}
          {trouble && (
            <Alert variant="warning" data-slot="mic-trouble" data-kind={trouble.kind}>
              <TriangleAlert />
              <AlertTitle>{trouble.title}</AlertTitle>
              <AlertDescription>{trouble.text}</AlertDescription>
              <AlertAction>
                <Button size="xs" variant="ghost" onClick={() => setTrouble(null)}>
                  Dismiss
                </Button>
                {trouble.kind !== 'insecure' && (
                  <Button size="xs" variant="outline" data-slot="mic-again" onClick={() => void openMic(settings)}>
                    Try again
                  </Button>
                )}
              </AlertAction>
            </Alert>
          )}

          <section aria-label="Talking" data-slot="dock" className="flex flex-col gap-3 rounded-xl border bg-card p-3 shadow-sm">
            <div className="flex items-center gap-3">
              <Presence showing={showing} aloud={aloud} mic={mic === 'on'} />
              <Meter
                read={read}
                className={cn(
                  'min-w-0 flex-1 transition-colors duration-300 max-sm:hidden',
                  showing === 'speaking' ? 'text-info' : showing === 'hearing' ? 'text-primary' : showing === 'listening' ? 'text-primary/60' : 'text-muted-foreground/40',
                )}
              />
              <span className="grow sm:hidden" />
              {answering && (
                <Tip text="Stop the answer" keys="Esc">
                  <Button variant="outline" size="sm" data-slot="stop" onClick={stop}>
                    <Square className="fill-current" />
                    Stop
                  </Button>
                </Tip>
              )}
            </div>
            <form onSubmit={send} className="flex items-center gap-2">
              {(hears || !about) && (
                <ButtonGroup>
                  <Tip text={micTip} keys={hears ? 'M' : undefined}>
                    <Button
                      type="button"
                      variant={mic === 'on' ? 'default' : 'outline'}
                      aria-label="Microphone"
                      aria-pressed={mic === 'on'}
                      disabled={!hears || mic === 'opening'}
                      focusableWhenDisabled
                      data-slot="mic"
                      data-mic={mic}
                      className="max-sm:px-2.5"
                      onClick={toggleMic}
                    >
                      {mic === 'opening' ? <Spinner decorative /> : mic === 'on' ? <MicIcon /> : <MicOff />}
                      <span className="max-sm:hidden">{mic === 'on' ? 'Mic on' : 'Mic off'}</span>
                    </Button>
                  </Tip>
                  <MicMenu disabled={!hears} on={mic === 'on'} devices={devices} opened={opened} settings={settings} onChange={change} />
                </ButtonGroup>
              )}
              <Input
                ref={input}
                value={words}
                onChange={(event) => setWords(event.target.value)}
                autoComplete="off"
                enterKeyHint="send"
                placeholder={reach === 'open' ? (hears ? 'Or type a turn' : 'Type a turn') : 'Waiting for the engine'}
                aria-label="Type a turn"
                data-slot="words"
                className="min-w-0 flex-1"
              />
              <Tip text="Send" keys="Enter">
                <Button type="submit" size="icon" variant={words.trim() ? 'default' : 'secondary'} aria-label="Send" data-slot="send" disabled={!words.trim() || reach !== 'open'} focusableWhenDisabled>
                  <SendHorizontal />
                </Button>
              </Tip>
            </form>
          </section>
        </div>
      </div>

      <Keys open={keys} onOpenChange={setKeys} groups={KEYS} />
    </Frame>
  );
}
