import {
  Alert,
  AlertDescription,
  AlertTitle,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Progress,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Separator,
  Textarea,
  Toaster,
  toast,
} from '@constructive-io/ui';
import { AudioLines, Check, CircleAlert, Mic as MicIcon, Plus, Scissors, Square, Trash2, Volume2 } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { api, type Clipped, type Library, type Take } from './api';
import { type Measured, Mic, type Microphone, SILENT_DB, decode, height, measure, microphones, outline, wav } from './audio';
import { MOODS, type Mood, NAME, ownMood } from './moods';

const KINDS = [
  { id: 'own', label: 'My own voice' },
  { id: 'permission', label: 'Somebody who said yes' },
  { id: 'licensed', label: 'Licensed' },
  { id: 'synthetic', label: 'Made, not recorded' },
];
const TARGET = 30;

/** The kinds of consent the library holds only with a note saying what it rests on. */
const NOTED = new Set(['licensed', 'synthetic']);

type Consent = { by: string; kind: string; on: string; name: string; note: string };

export function App() {
  const [library, setLibrary] = useState<Library | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [persona, setPersona] = useState('');
  const [added, setAdded] = useState<Mood[]>([]);
  const [moodId, setMoodId] = useState('neutral');
  const [consent, setConsent] = useState<Consent>({ by: '', kind: '', on: '', name: '', note: '' });

  const reload = useCallback(async () => {
    try {
      setLibrary(await api.library());
      setProblem(null);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : String(error));
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  // A voice is in the library once it has a clip or a kept take.
  const personas = useMemo(
    () => [...new Set([...(library?.voices ?? []), ...(library?.takes ?? [])].map((one) => one.persona))].sort(),
    [library],
  );

  // What a persona already has: its consent, and the moods it has a clip for.
  const voices = useMemo(() => (library?.voices ?? []).filter((voice) => voice.persona === persona), [library, persona]);
  // Filled in when another voice is picked, never when the library is read again: that would wipe what was typed.
  const consentFor = useRef<string | null>(null);
  useEffect(() => {
    if (consentFor.current === persona) return;
    consentFor.current = persona;
    const known = voices.find((voice) => voice.consent?.by);
    setConsent((now) =>
      known?.consent
        ? {
            by: known.consent.by ?? '',
            kind: known.consent.kind ?? '',
            on: known.consent.on ?? '',
            name: known.name ?? now.name,
            note: known.consent.note ?? '',
          }
        : { by: '', kind: '', on: '', name: '', note: '' },
    );
  }, [persona, voices]);

  const moods = useMemo(() => {
    const listed = [...MOODS];
    const ids = new Set(listed.map((mood) => mood.id));
    const kept = (library?.takes ?? []).filter((take) => take.persona === persona).map((take) => take.emotion);
    for (const id of [...voices.map((voice) => voice.emotion ?? 'neutral'), ...kept]) {
      if (!ids.has(id)) {
        listed.push(ownMood(id));
        ids.add(id);
      }
    }
    for (const mood of added) if (!ids.has(mood.id)) listed.push(mood);
    return listed;
  }, [library, persona, voices, added]);
  const mood = moods.find((one) => one.id === moodId) ?? moods[0];
  const takes = (library?.takes ?? []).filter((take) => take.persona === persona);
  const clipped = new Set(voices.map((voice) => voice.emotion ?? 'neutral'));

  return (
    <div className="bg-muted/40 min-h-screen">
      <Toaster position="bottom-right" />
      <header className="bg-background border-b">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-6 py-4">
          <AudioLines className="text-primary size-6" />
          <div className="min-w-0">
            <h1 className="text-lg font-semibold leading-tight">Record a voice</h1>
            <p className="text-muted-foreground truncate text-xs">{library ? `${library.name ?? 'library'} · ${library.library}` : 'Constructive Media'}</p>
          </div>
        </div>
      </header>

      {problem && (
        <div className="mx-auto max-w-7xl px-6 pt-6">
          <Alert variant="destructive">
            <CircleAlert />
            <AlertTitle>The recorder cannot reach its library</AlertTitle>
            <AlertDescription>{problem}</AlertDescription>
          </Alert>
        </div>
      )}

      <main className="mx-auto grid max-w-7xl gap-6 px-6 py-6 lg:grid-cols-[22rem_1fr]">
        <aside className="flex flex-col gap-6">
          <WhoCard personas={personas} persona={persona} onPersona={setPersona} />
          {persona && <ConsentCard consent={consent} onConsent={setConsent} locked={voices.some((voice) => voice.consent?.by)} />}
          {persona && (
            <MoodList
              moods={moods}
              current={mood.id}
              onPick={setMoodId}
              clipped={clipped}
              takes={takes}
              onAdd={(made) => {
                setAdded((now) => [...now, made]);
                setMoodId(made.id);
              }}
            />
          )}
        </aside>

        <section className="min-w-0">
          {persona ? (
            <MoodPanel
              key={`${persona}/${mood.id}`}
              persona={persona}
              mood={mood}
              takes={takes.filter((take) => take.emotion === mood.id)}
              clipped={clipped.has(mood.id)}
              consent={consent}
              onChanged={reload}
            />
          ) : (
            <Welcome />
          )}
        </section>
      </main>
    </div>
  );
}

function Welcome() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>A voice, one mood at a time</CardTitle>
        <CardDescription>Pick a voice on the left, or start a new one.</CardDescription>
      </CardHeader>
      <CardContent className="text-muted-foreground flex flex-col gap-3 pb-6 text-sm">
        <p>For each mood you get words to read and how to read them. Read them in one go, about half a minute, and the recorder checks the take: its length, its level, the room, and a quiet at each end.</p>
        <p>Keep the takes you like. The one you choose is cut into the library’s clip for that mood, the 15 to 28 seconds a voice is cloned from, with the consent you give. Then hear the voice say something it has never seen.</p>
        <p>Start with <b>Neutral</b>: it is the voice every line uses unless a script asks for another.</p>
      </CardContent>
    </Card>
  );
}

function WhoCard({ personas, persona, onPersona }: { personas: string[]; persona: string; onPersona: (value: string) => void }) {
  const [making, setMaking] = useState('');
  const fresh = making && !NAME.test(making) ? 'Lower case letters and numbers, joined by hyphens: ada, ada-2' : null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Voice</CardTitle>
        <CardDescription>The name a script uses for it: <code>{'{ persona: ada }'}</code></CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 pb-6">
        {personas.length > 0 && (
          <div className="flex flex-col gap-2">
            <Label>In this library</Label>
            <Select value={personas.includes(persona) ? persona : ''} onValueChange={onPersona}>
              <SelectTrigger>
                <SelectValue placeholder="Pick a voice" />
              </SelectTrigger>
              <SelectContent>
                {personas.map((one) => (
                  <SelectItem key={one} value={one}>
                    {one}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (making && !fresh) {
              onPersona(making);
              setMaking('');
            }
          }}
        >
          <Label htmlFor="new-voice">A new voice</Label>
          <div className="flex gap-2">
            <Input id="new-voice" placeholder="ada-2" value={making} onChange={(event) => setMaking(event.target.value.toLowerCase())} />
            <Button type="submit" variant="outline" disabled={!making || !!fresh}>
              Start
            </Button>
          </div>
          {fresh && <p className="text-destructive text-xs">{fresh}</p>}
          {persona && !personas.includes(persona) && (
            <p className="text-muted-foreground text-xs">
              <b>{persona}</b> is new: it is written into the library with its first clip.
            </p>
          )}
        </form>
      </CardContent>
    </Card>
  );
}

function ConsentCard({ consent, onConsent, locked }: { consent: Consent; onConsent: (value: Consent) => void; locked: boolean }) {
  const set = (key: keyof Consent) => (value: string) => onConsent({ ...consent, [key]: value });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Whose voice</CardTitle>
        <CardDescription>
          Written beside every clip. Nobody else can say it for you{locked ? '; this is what the library already holds' : ''}.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 pb-6">
        <div className="flex flex-col gap-2">
          <Label htmlFor="by">Whose voice it is</Label>
          <Input id="by" placeholder="Their full name" value={consent.by} onChange={(event) => set('by')(event.target.value)} />
        </div>
        <div className="flex flex-col gap-2">
          <Label>By what right it is here</Label>
          <Select value={consent.kind} onValueChange={set('kind')}>
            <SelectTrigger>
              <SelectValue placeholder="Choose one" />
            </SelectTrigger>
            <SelectContent>
              {KINDS.map((kind) => (
                <SelectItem key={kind.id} value={kind.id}>
                  {kind.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="flex flex-col gap-2">
            <Label htmlFor="on">Agreed on</Label>
            <Input id="on" type="date" value={consent.on} onChange={(event) => set('on')(event.target.value)} />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="name">Shown as</Label>
            <Input id="name" placeholder="optional" value={consent.name} onChange={(event) => set('name')(event.target.value)} />
          </div>
        </div>
        {NOTED.has(consent.kind) && (
          <div className="flex flex-col gap-2">
            <Label htmlFor="note">What it rests on</Label>
            <Textarea
              id="note"
              placeholder={consent.kind === 'licensed' ? 'The licence, and where it is kept' : 'How the voice was made'}
              value={consent.note}
              onChange={(event) => set('note')(event.target.value)}
              rows={2}
            />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function MoodList({
  moods,
  current,
  onPick,
  clipped,
  takes,
  onAdd,
}: {
  moods: Mood[];
  current: string;
  onPick: (id: string) => void;
  clipped: Set<string>;
  takes: Take[];
  onAdd: (mood: Mood) => void;
}) {
  const [adding, setAdding] = useState(false);
  const [id, setId] = useState('');
  const [words, setWords] = useState('');
  const wrong = id && !NAME.test(id) ? 'Lower case, joined by hyphens: sarcastic, out-of-breath' : moods.some((mood) => mood.id === id) ? 'There is a mood by that name already' : null;
  const done = moods.filter((mood) => clipped.has(mood.id)).length;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Moods</CardTitle>
        <CardDescription>
          {done} of {moods.length} have a clip. One clip for each mood a script asks for.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-1 pb-4">
        {moods.map((mood) => {
          const count = takes.filter((take) => take.emotion === mood.id).length;
          const has = clipped.has(mood.id);
          return (
            <button
              key={mood.id}
              type="button"
              onClick={() => onPick(mood.id)}
              className={`flex items-center gap-3 rounded-md px-3 py-2 text-left transition-colors ${current === mood.id ? 'bg-accent' : 'hover:bg-accent/60'}`}
            >
              <span className={`grid size-6 shrink-0 place-items-center rounded-full border text-xs ${has ? 'border-transparent bg-green-600 text-white' : 'text-muted-foreground'}`}>
                {has ? <Check className="size-3.5" /> : null}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium">{mood.title}</span>
                <span className="text-muted-foreground block truncate text-xs">{mood.use}</span>
              </span>
              {count > 0 && (
                <Badge variant="secondary" size="sm">
                  {count} take{count === 1 ? '' : 's'}
                </Badge>
              )}
            </button>
          );
        })}
        <Separator className="my-2" />
        {adding ? (
          <form
            className="flex flex-col gap-2 px-1"
            onSubmit={(event) => {
              event.preventDefault();
              if (!id || wrong) return;
              onAdd(ownMood(id, words));
              setId('');
              setWords('');
              setAdding(false);
            }}
          >
            <Label htmlFor="mood-id">A mood of your own</Label>
            <Input id="mood-id" placeholder="sarcastic" value={id} onChange={(event) => setId(event.target.value.toLowerCase())} autoFocus />
            {wrong && <p className="text-destructive text-xs">{wrong}</p>}
            <Textarea placeholder="Words to read in it (optional: there are some if you leave this empty)" value={words} onChange={(event) => setWords(event.target.value)} rows={4} />
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={!id || !!wrong}>
                Add
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setAdding(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <Button variant="ghost" size="sm" className="justify-start" onClick={() => setAdding(true)}>
            <Plus /> Add a mood
          </Button>
        )}
      </CardContent>
    </Card>
  );
}

type Fresh = { blob: Blob; url: string; measured: Measured; shape: number[] };

function MoodPanel({
  persona,
  mood,
  takes,
  clipped,
  consent,
  onChanged,
}: {
  persona: string;
  mood: Mood;
  takes: Take[];
  clipped: boolean;
  consent: Consent;
  onChanged: () => Promise<void>;
}) {
  const [words, setWords] = useState(mood.words);
  const [editing, setEditing] = useState(false);
  const [made, setMade] = useState<Clipped | null>(null);
  const [cutting, setCutting] = useState<string | null>(null);
  const consentGiven = consent.by.trim() && consent.kind && (!NOTED.has(consent.kind) || consent.note.trim());

  async function cut(take: Take) {
    if (!consentGiven) {
      toast.warning({ message: 'Say whose voice it is first', description: 'Fill in “Whose voice” on the left, with what it rests on for a licensed or made voice: it is written beside the clip.' });
      return;
    }
    setCutting(take.file);
    try {
      const result = await api.clip({
        persona,
        emotion: mood.id,
        take: take.file,
        by: consent.by.trim(),
        kind: consent.kind,
        on: consent.on || undefined,
        name: consent.name.trim() || undefined,
        note: consent.note.trim() || undefined,
      });
      setMade(result);
      await onChanged();
      if (result.problems.length) toast.warning({ message: 'The clip was cut, with problems', description: result.problems.join(' ') });
      else toast.success({ message: `${mood.title} is in the library`, description: result.clip });
    } catch (error) {
      toast.error({ message: 'The clip could not be cut', description: error instanceof Error ? error.message : String(error) });
    } finally {
      setCutting(null);
    }
  }

  const takesCard = useRef<HTMLDivElement>(null);
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <CardTitle className="text-xl">{mood.title}</CardTitle>
            {clipped ? <Badge>In the library</Badge> : <Badge variant="outline">No clip yet</Badge>}
          </div>
          <CardDescription>{mood.use}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-5 pb-6">
          <Steps
            steps={[
              { title: 'Record', done: takes.length > 0 },
              { title: 'Keep a take', done: takes.length > 0 },
              { title: 'Make the clip', done: clipped },
              { title: 'Hear the voice', done: false },
            ]}
          />
          <Alert>
            <MicIcon />
            <AlertTitle>How to read it</AlertTitle>
            <AlertDescription>{mood.direction} Wait a second before the first word, and stay quiet for a second after the last.</AlertDescription>
          </Alert>
          {editing ? (
            <Textarea value={words} onChange={(event) => setWords(event.target.value)} rows={7} className="script-text" />
          ) : (
            <blockquote className="script-text border-primary/50 border-l-4 pl-5">{words}</blockquote>
          )}
          <div>
            <Button variant="link" size="sm" className="px-0" onClick={() => setEditing(!editing)}>
              {editing ? 'Done' : 'Read your own words instead'}
            </Button>
          </div>
          <Recorder
            persona={persona}
            mood={mood}
            onKept={async () => {
              await onChanged();
              takesCard.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }}
          />
        </CardContent>
      </Card>

      <Card ref={takesCard}>
        <CardHeader>
          <CardTitle>Takes</CardTitle>
          <CardDescription>
            Kept in the library’s <code>originals/takes/{persona}/{mood.id}/</code>, which is never committed. Choose one to become the clip.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 pb-6">
          {takes.length === 0 && <p className="text-muted-foreground text-sm">None yet. Record one above.</p>}
          {takes.map((take) => (
            <TakeRow key={take.file} take={take} cutting={cutting === take.file} busy={!!cutting} onCut={() => cut(take)} onGone={onChanged} />
          ))}
        </CardContent>
      </Card>

      {(clipped || made) && <ClipCard persona={persona} mood={mood} made={made} />}
    </div>
  );
}

function Steps({ steps }: { steps: { title: string; done: boolean }[] }) {
  const next = steps.findIndex((step) => !step.done);
  return (
    <ol className="flex flex-wrap items-center gap-2 text-sm">
      {steps.map((step, i) => (
        <li key={step.title} className="flex items-center gap-2">
          <span
            className={`grid size-6 place-items-center rounded-full text-xs font-medium ${
              step.done ? 'bg-green-600 text-white' : i === next ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground'
            }`}
          >
            {step.done ? <Check className="size-3.5" /> : i + 1}
          </span>
          <span className={i === next ? 'font-medium' : 'text-muted-foreground'}>{step.title}</span>
          {i < steps.length - 1 && <span className="bg-border mx-1 h-px w-6" />}
        </li>
      ))}
    </ol>
  );
}

/** How many of the most recent levels the live waveform shows: about six seconds at sixty a second. */
const LIVE = 360;

function Recorder({ persona, mood, onKept }: { persona: string; mood: Mood; onKept: (file: string) => Promise<void> }) {
  const [devices, setDevices] = useState<Microphone[]>([]);
  const [device, setDevice] = useState('');
  const [mic, setMic] = useState<Mic | null>(null);
  const [state, setState] = useState<'off' | 'ready' | 'counting' | 'taking'>('off');
  const [count, setCount] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [fresh, setFresh] = useState<Fresh | null>(null);
  const [keeping, setKeeping] = useState(false);
  const [kept, setKept] = useState<string | null>(null);
  const [hearing, setHearing] = useState<'unknown' | 'yes' | 'no'>('unknown');
  const [now, setNow] = useState(-120);
  const began = useRef(0);
  const live = useRef<HTMLCanvasElement>(null);
  const levels = useRef<number[]>([]);
  const loudest = useRef({ db: -120, since: 0 });
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => () => mic?.close(), [mic]);

  async function open(id?: string) {
    try {
      mic?.close();
      const opened = await Mic.open(id || undefined);
      // Gone while the browser was asking: nobody is left to close it.
      if (!mounted.current) {
        opened.close();
        return;
      }
      levels.current = [];
      loudest.current = { db: -120, since: performance.now() };
      setHearing('unknown');
      setMic(opened);
      setState('ready');
      const listed = await microphones();
      setDevices(listed);
      setDevice(id || listed.find((one) => opened.label.startsWith(one.label.replace(/ \(\d+\)$/, '')))?.id || listed[0]?.id || '');
    } catch (error) {
      toast.error({ message: 'The microphone could not be opened', description: error instanceof Error ? error.message : String(error) });
    }
  }

  // Every frame while the microphone is open: the live waveform, the level, the clock, and whether anything is heard.
  useEffect(() => {
    if (!mic) return;
    let frame = 0;
    let shown = 0;
    const draw = () => {
      const { db } = mic.level();
      const trace = levels.current;
      trace.push(db);
      if (trace.length > LIVE) trace.splice(0, trace.length - LIVE);
      paint(live.current, trace, LIVE, began.current ? 'taking' : 'idle');
      // Heard means something above silence in the last three seconds.
      const at = performance.now();
      if (db > SILENT_DB) loudest.current = { db, since: at };
      const quietFor = (at - loudest.current.since) / 1000;
      setHearing(quietFor > 3 ? 'no' : loudest.current.db > SILENT_DB ? 'yes' : 'unknown');
      if (at - shown > 100) {
        shown = at;
        setNow(db);
        if (began.current) setElapsed((at - began.current) / 1000);
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [mic]);

  async function record() {
    if (!mic) return;
    setKept(null);
    setFresh((old) => {
      if (old) URL.revokeObjectURL(old.url);
      return null;
    });
    setState('counting');
    for (const n of [3, 2, 1]) {
      setCount(n);
      await new Promise((done) => setTimeout(done, 800));
    }
    mic.start();
    began.current = performance.now();
    levels.current = [];
    setElapsed(0);
    setState('taking');
  }

  function stop() {
    if (!mic) return;
    began.current = 0;
    const samples = mic.stop();
    setState('ready');
    const blob = wav(samples, mic.rate);
    setFresh({ blob, url: URL.createObjectURL(blob), measured: measure(samples, mic.rate), shape: outline(samples, 600) });
  }

  async function keep() {
    if (!fresh) return;
    const taken = fresh;
    setKeeping(true);
    try {
      const { file } = await api.keep(persona, mood.id, taken.blob);
      URL.revokeObjectURL(taken.url);
      // Only this take is done with: one recorded since stays.
      setFresh((now) => (now === taken ? null : now));
      setKept(file);
      await onKept(file);
    } catch (error) {
      toast.error({ message: 'The take could not be kept', description: error instanceof Error ? error.message : String(error) });
    } finally {
      setKeeping(false);
    }
  }

  if (state === 'off') {
    return (
      <div className="bg-muted/50 flex flex-col items-start gap-3 rounded-lg border border-dashed p-5">
        <p className="text-sm">
          The browser asks once to use the microphone. Then you will see your voice move on a waveform before you record anything, so you know it is the right microphone.
        </p>
        <Button onClick={() => open()}>
          <MicIcon /> Turn on the microphone
        </Button>
      </div>
    );
  }

  const deaf = hearing === 'no' && state !== 'counting';
  return (
    <div className="flex flex-col gap-4 rounded-lg border p-5">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-56 flex-1">
          <Select
            value={device}
            onValueChange={(id) => {
              setDevice(id);
              void open(id);
            }}
            disabled={state !== 'ready'}
          >
            <SelectTrigger size="sm">
              <SelectValue placeholder="Microphone" />
            </SelectTrigger>
            <SelectContent>
              {devices.map((one) => (
                <SelectItem key={one.id} value={one.id}>
                  {one.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <span className={`w-20 text-right font-mono text-xs tabular-nums ${now > SILENT_DB ? 'text-foreground' : 'text-muted-foreground'}`}>
          {now <= -100 ? '—' : `${now.toFixed(0)} dB`}
        </span>
        {hearing === 'yes' ? (
          <Badge variant="secondary">
            <Check /> Hearing you
          </Badge>
        ) : deaf ? (
          <Badge variant="destructive">Hearing nothing</Badge>
        ) : (
          <Badge variant="outline">Say something</Badge>
        )}
      </div>

      <div className="relative">
        <canvas ref={live} width={1200} height={140} className="bg-muted/60 h-28 w-full rounded-md" aria-label="Your voice, as the microphone hears it now" />
        <span className="text-muted-foreground pointer-events-none absolute top-2 left-3 text-[11px] uppercase tracking-wide">
          {state === 'taking' ? 'Recording' : 'Live'}
        </span>
      </div>

      {deaf && (
        <Alert variant="destructive">
          <CircleAlert />
          <AlertTitle>This microphone is not hearing you</AlertTitle>
          <AlertDescription>
            Say a few words: the waveform should jump. If it stays flat, choose the other microphone in the list above, check it is not muted, and look at
            System Settings › Sound › Input, where the input level should move when you talk.
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center gap-4">
        {state === 'taking' ? (
          <Button variant="destructive" size="lg" onClick={stop}>
            <Square /> Stop
          </Button>
        ) : (
          <Button size="lg" onClick={record} disabled={state === 'counting' || keeping}>
            <span className="size-2.5 rounded-full bg-red-500" /> {state === 'counting' ? `Starting in ${count}` : fresh || kept ? 'Record again' : 'Record'}
          </Button>
        )}
        {state === 'taking' && (
          <div className="flex flex-1 items-center gap-3">
            <span className="w-14 font-mono text-sm tabular-nums">{elapsed.toFixed(1)} s</span>
            <Progress value={Math.min(100, (elapsed / TARGET) * 100)} className="flex-1" />
          </div>
        )}
        {state === 'ready' && !fresh && !kept && <span className="text-muted-foreground text-sm">About {TARGET} seconds. Take your time.</span>}
      </div>

      {kept && !fresh && (
        <Alert variant="success">
          <Check />
          <AlertTitle>Take saved</AlertTitle>
          <AlertDescription>
            It is in <code>{kept}</code>. Next, in <b>Takes</b> below, press <b>Make this the clip</b>: that is the step that puts the voice into the library.
          </AlertDescription>
        </Alert>
      )}

      {fresh && (
        <div className="flex flex-col gap-4">
          <div>
            <p className="text-muted-foreground mb-1 text-xs">The whole take</p>
            <Waveform shape={fresh.shape} />
          </div>
          <audio controls src={fresh.url} className="w-full" />
          <Checks measured={fresh.measured} />
          <div className="flex items-center gap-2">
            <Button onClick={keep} disabled={keeping || fresh.measured.silent}>
              <Check /> {keeping ? 'Saving…' : 'Keep this take'}
            </Button>
            <Button
              variant="ghost"
              disabled={keeping}
              onClick={() => {
                URL.revokeObjectURL(fresh.url);
                setFresh(null);
              }}
            >
              Throw it away
            </Button>
            {fresh.measured.silent && <span className="text-destructive text-sm">Nothing was heard, so there is nothing to keep.</span>}
          </div>
        </div>
      )}
    </div>
  );
}

/** Draw levels in dB as bars, newest at the right. Silence is a flat line; a voice fills the height. */
function paint(canvas: HTMLCanvasElement | null, trace: number[], slots: number, mode: 'idle' | 'taking') {
  const context = canvas?.getContext('2d');
  if (!canvas || !context) return;
  const { width, height: tall } = canvas;
  context.clearRect(0, 0, width, tall);
  const style = getComputedStyle(canvas);
  const ink = mode === 'taking' ? 'oklch(0.63 0.21 25)' : style.getPropertyValue('--primary') || '#0ea5e9';
  // The line under which nothing is heard.
  const floor = tall / 2 - (height(SILENT_DB) * tall) / 2;
  context.strokeStyle = 'rgba(127,127,127,0.25)';
  context.setLineDash([6, 6]);
  context.beginPath();
  context.moveTo(0, floor);
  context.lineTo(width, floor);
  context.moveTo(0, tall - floor);
  context.lineTo(width, tall - floor);
  context.stroke();
  context.setLineDash([]);
  const step = width / slots;
  context.fillStyle = ink;
  trace.forEach((db, i) => {
    const bar = Math.max(1.5, height(db) * (tall - 8));
    const x = width - (trace.length - i) * step;
    context.fillRect(x, (tall - bar) / 2, Math.max(1, step - 1), bar);
  });
}

function Waveform({ shape }: { shape: number[] }) {
  return (
    <svg viewBox={`0 0 ${shape.length} 100`} preserveAspectRatio="none" className="bg-muted/60 h-20 w-full rounded-md">
      <line x1={0} x2={shape.length} y1={50 - height(SILENT_DB) * 46} y2={50 - height(SILENT_DB) * 46} className="stroke-muted-foreground/30" strokeDasharray="4 4" strokeWidth={0.5} vectorEffect="non-scaling-stroke" />
      <line x1={0} x2={shape.length} y1={50 + height(SILENT_DB) * 46} y2={50 + height(SILENT_DB) * 46} className="stroke-muted-foreground/30" strokeDasharray="4 4" strokeWidth={0.5} vectorEffect="non-scaling-stroke" />
      {shape.map((db, i) => {
        const tall = Math.max(1, height(db) * 92);
        return <rect key={i} x={i} y={50 - tall / 2} width={0.7} height={tall} className="fill-primary" />;
      })}
    </svg>
  );
}

const TONE = { good: 'text-green-600', fair: 'text-amber-600', poor: 'text-destructive' } as const;

function Checks({ measured }: { measured: Measured }) {
  return (
    <ul className="grid gap-2 sm:grid-cols-2">
      {measured.checks.map((check) => (
        <li key={check.id} className="bg-muted/40 flex gap-2 rounded-md p-3">
          {check.verdict === 'good' ? <Check className={`mt-0.5 size-4 shrink-0 ${TONE.good}`} /> : <CircleAlert className={`mt-0.5 size-4 shrink-0 ${TONE[check.verdict]}`} />}
          <span className="text-sm">
            <b className="font-medium">{check.title}.</b> <span className="text-muted-foreground">{check.said}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function TakeRow({ take, cutting, busy, onCut, onGone }: { take: Take; cutting: boolean; busy: boolean; onCut: () => void; onGone: () => Promise<void> }) {
  const [measured, setMeasured] = useState<Measured | null>(null);
  const [shape, setShape] = useState<number[] | null>(null);
  const url = api.file(take.file);
  useEffect(() => {
    let live = true;
    fetch(url)
      .then((response) => response.blob())
      .then(decode)
      .then(({ samples, rate }) => {
        if (!live) return;
        setMeasured(measure(samples, rate));
        setShape(outline(samples, 400));
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [url]);
  const poor = measured?.checks.filter((check) => check.verdict !== 'good') ?? [];
  return (
    <div className="flex flex-col gap-2 rounded-md border p-3">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm font-medium">{new Date(take.at).toLocaleString()}</span>
        {measured && <span className="text-muted-foreground text-xs">{measured.speechSeconds.toFixed(0)} s of talk</span>}
        {measured &&
          (measured.silent ? (
            <Badge variant="destructive">silent: the microphone heard nothing</Badge>
          ) : poor.length ? (
            <Badge variant="outline">{poor.map((check) => check.title.toLowerCase()).join(', ')}</Badge>
          ) : (
            <Badge variant="secondary">all checks pass</Badge>
          ))}
        <span className="flex-1" />
        <Button size="sm" onClick={onCut} disabled={busy || !!measured?.silent}>
          <Scissors /> {cutting ? 'Cutting… (it listens to it too)' : 'Make this the clip'}
        </Button>
        <Button
          size="icon"
          variant="ghost"
          title="Throw this take away"
          disabled={busy}
          onClick={async () => {
            if (!confirm('Throw this take away? It cannot be brought back.')) return;
            await api.throwAway(take.file);
            await onGone();
          }}
        >
          <Trash2 />
        </Button>
      </div>
      {shape && <Waveform shape={shape} />}
      <audio controls preload="none" src={url} className="h-9 w-full" />
    </div>
  );
}

function ClipCard({ persona, mood, made }: { persona: string; mood: Mood; made: Clipped | null }) {
  const [text, setText] = useState(mood.hear);
  const [saying, setSaying] = useState(false);
  const [heard, setHeard] = useState<string | null>(null);
  const clip = api.file(`voices/${persona}/${mood.id}.flac`);

  async function hear() {
    setSaying(true);
    try {
      const blob = await api.hear(persona, mood.id, text);
      if (heard) URL.revokeObjectURL(heard);
      const url = URL.createObjectURL(blob);
      setHeard(url);
      void new Audio(url).play();
    } catch (error) {
      toast.error({ message: 'The voice could not say it', description: error instanceof Error ? error.message : String(error) });
    } finally {
      setSaying(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>The clip, and the voice made from it</CardTitle>
        <CardDescription>
          <code>voices/{persona}/{mood.id}.flac</code>
          {made?.is?.seconds ? `, ${made.is.seconds.toFixed(1)} seconds` : ''}
          {made?.cleaned ? `, cleaned (${made.cleaned.steps.join(', ')})` : ''}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 pb-6">
        <audio controls preload="none" src={clip} className="w-full" />
        {made?.heard && made.words && <p className="text-muted-foreground text-sm">Its words were written down by ear, in <code>{made.words}</code>: read them against the clip and put right anything misheard.</p>}
        {made?.notes.map((note) => (
          <p key={note} className="text-muted-foreground text-sm">
            {note}
          </p>
        ))}
        <Separator />
        <div className="flex flex-col gap-2">
          <Label htmlFor="hear">Hear it say something new</Label>
          <div className="flex gap-2">
            <Input id="hear" value={text} onChange={(event) => setText(event.target.value)} />
            <Button onClick={hear} disabled={saying || !text.trim()}>
              <Volume2 /> {saying ? 'Saying…' : 'Hear it'}
            </Button>
          </div>
          <p className="text-muted-foreground text-xs">The first time takes a while: the speech model is loaded.</p>
          {heard && <audio controls src={heard} className="w-full" />}
        </div>
      </CardContent>
    </Card>
  );
}
