import { Camera, Ear, Mic, ScanLine, Send, Square } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { CareBar, CareCard } from './Care';
import { CaseCard, TONE } from './CaseCard';
import { post, type Act, type State } from './lib/api';
import { sendImage } from './lib/images';
import type { Sample } from './Scanner';
import { BankLog } from './Care';
import { useVoice } from './lib/useVoice';

const SAMPLES = ['450 आए, बॉक्स नहीं बोला', 'साडेचारशे रुपये आले', '1200 आए क्या?'];

export function Drishti({ state, act, onScan }: { state: State | null; act: Act; onScan: (sample?: Sample) => void }) {
  const [text, setText] = useState('');
  const [picked, setPicked] = useState<string | null>(null);
  const voice = useVoice(act);
  const file = useRef<HTMLInputElement>(null);
  const timeline = useRef<HTMLOListElement>(null);
  const cases = state?.cases ?? [];
  const latest = cases[0];
  const current = cases.find((c) => c.id === picked) ?? latest;
  const stepCount = current?.steps.length ?? 0;
  const voiceReady = state?.ai.voice ?? false;

  useEffect(() => setPicked(null), [latest?.id]);
  useEffect(() => {
    timeline.current?.scrollTo({ top: timeline.current.scrollHeight });
  }, [current?.id, stepCount]);

  const ask = (value: string) => act(() => post('/api/ask', { text: value }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    void ask(text.trim());
    setText('');
  };

  return (
    <section aria-label="Drishti" className="panel min-w-0">
      <CareBar state={state} />
      <form onSubmit={submit} className="flex gap-2">
        <button
          type="button"
          onClick={voice.tap}
          disabled={!voiceReady || voice.handsFree}
          title={voiceReady ? 'Speak in Hindi or Marathi' : 'Voice key not configured; type instead'}
          aria-label={voice.status === 'listening' ? 'Stop recording' : 'Speak to Drishti'}
          className={`flex size-11 shrink-0 items-center justify-center rounded-full text-white disabled:opacity-30 ${voice.status === 'listening' ? 'animate-pulse bg-red-600' : 'bg-navy'}`}
        >
          {voice.status === 'listening' ? <Square className="size-4" /> : <Mic className="size-5" />}
        </button>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={300}
          aria-label="Ask Drishti"
          placeholder="बोलिए या लिखिए: “450 आए, बॉक्स चुप है”"
          className="min-w-0 flex-1 rounded-xl border border-slate-300 px-3 text-base outline-none focus:border-navy"
        />
        <button type="submit" className="btn" disabled={!text.trim()} aria-label="Send"><Send className="size-4" /></button>
        <button type="button" className="btn-quiet flex items-center gap-1.5" onClick={() => onScan()}>
          <ScanLine className="size-4" /> Scan
        </button>
        <button type="button" aria-label="Upload photo" className="btn-quiet" onClick={() => file.current?.click()}>
          <Camera className="size-4" />
        </button>
        <input
          ref={file}
          type="file"
          accept="image/*"
          aria-label="Photo of QR standee or receipt"
          className="sr-only"
          onChange={(e) => {
            const chosen = e.target.files?.[0];
            if (chosen) void act(() => sendImage(chosen));
            e.target.value = '';
          }}
        />
      </form>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          aria-pressed={voice.handsFree}
          disabled={!voiceReady}
          onClick={() => voice.setHandsFree(!voice.handsFree)}
          className={`chip flex items-center gap-1 ${voice.handsFree ? '!border-emerald-600 !bg-emerald-600 !text-white' : ''}`}
        >
          <Ear className="size-3.5" /> {voice.handsFree ? 'सुन रहा हूँ · hands-free on' : 'Hands-free'}
        </button>
        {SAMPLES.map((s) => (
          <button key={s} type="button" className="chip" onClick={() => ask(s)}>{s}</button>
        ))}
        <button type="button" className="chip" onClick={() => onScan('valid_standee')}>Sample: my standee</button>
        <button type="button" className="chip" onClick={() => onScan('fake_sticker')}>Sample: swapped sticker</button>
        {voice.heard && <span data-testid="heard" className="text-xs text-slate-500">{voice.heard}</span>}
      </div>

      <CareCard state={state} act={act} />
      <BankLog state={state} />

      {!current ? (
        <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 p-8 text-center">
          <p className="font-display text-2xl font-bold text-navy">आपके पेमेंट पर दृष्टि की नज़र है</p>
          <p className="mt-2 max-w-md text-slate-500">
            If the Soundbox stays silent, Drishti notices, fixes it and says whether to hand over the goods.
          </p>
        </div>
      ) : (
        <CaseCard c={current} lang={state!.lang} act={act} onScan={() => onScan()} />
      )}

      {current && (
        <div className="flex min-h-20 flex-1 flex-col">
          <p className="label">What Drishti did</p>
          <ol ref={timeline} data-testid="timeline" className="min-h-0 flex-1 space-y-1 overflow-y-auto pr-1">
            {current.steps.map((s) => (
              <li key={s.id} className="flex gap-3 text-sm">
                <time className="shrink-0 font-mono text-xs leading-5 text-slate-400">
                  {new Date(s.ts * 1000).toLocaleTimeString('en-GB')}
                </time>
                <span>{s.text}</span>
              </li>
            ))}
          </ol>
        </div>
      )}

      {cases.length > 1 && (
        <div className="flex shrink-0 gap-1.5 overflow-x-auto pb-1">
          {cases.map((c) => (
            <button key={c.id} type="button" onClick={() => setPicked(c.id)} className={`chip shrink-0 ${c.id === current?.id ? '!border-navy !text-navy' : ''}`}>
              <span className={`mr-1.5 inline-block size-2 rounded-full ${TONE[c.verdict].band}`} />
              {c.title}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
