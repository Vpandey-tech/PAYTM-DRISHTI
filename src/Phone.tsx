import { Ear, Mic, ScanLine, Square, Volume2, VolumeX } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { BoxFace } from './BoxFace';
import { BankLog, CareBar, CareCard } from './Care';
import { CaseCard } from './CaseCard';
import { Scanner } from './Scanner';
import { silence, unlockAudio } from './lib/audio';
import { useDrishti, useSpokenCare, useSpokenVerdicts, type LangChoice } from './lib/useDrishti';
import { useSoundbox } from './lib/useSoundbox';
import { useVoice } from './lib/useVoice';

/** The shopkeeper's phone: it is the Soundbox, the microphone and the camera. */
export function Phone() {
  const [powered, setPowered] = useState(false);
  const [choice, setChoice] = useState<LangChoice>('auto');
  const [voiceOn, setVoiceOn] = useState(true);
  const [scanning, setScanning] = useState(false);
  const { state, offline, locked, notice, act } = useDrishti(choice);
  const box = useSoundbox(powered, state?.lang ?? 'hi');
  const voice = useVoice(act);
  const opened = useRef('');
  const current = state?.cases[0];
  useSpokenVerdicts(state, powered && box.active && voiceOn);
  useSpokenCare(state, powered && box.active && voiceOn);
  const closeScanner = useCallback(() => setScanning(false), []);

  // No payment arrived: open the camera by itself so the standee is checked on the very first silent sale.
  useEffect(() => {
    if (powered && current?.code === 'NOT_FOUND' && opened.current !== current.id) {
      opened.current = current.id;
      setScanning(true);
    }
  }, [powered, current?.id, current?.code]);

  if (locked) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-navy p-8 text-center text-lg text-white">
        लैपटॉप पर दिख रहा क्यू आर कोड फिर से स्कैन करें।
      </div>
    );
  }

  if (!powered) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-5 bg-navy p-8 text-center text-white">
        <p className="font-display text-4xl font-extrabold">दृष्टि</p>
        <p className="text-lg">साउंडबॉक्स चुप हो तो दृष्टि खुद जाँचता है और ठीक करता है।</p>
        <button type="button" className="w-full max-w-xs rounded-2xl bg-white py-4 text-xl font-bold text-navy" onClick={() => { unlockAudio(); setPowered(true); }}>
          साउंडबॉक्स चालू करें
        </button>
      </div>
    );
  }

  return (
    <div className="mx-auto flex h-dvh max-w-lg flex-col gap-3 bg-white p-3">
      <header className="flex items-center justify-between gap-2">
        <h1 className="font-display text-lg font-extrabold text-navy">Paytm <span className="text-cyan">दृष्टि</span></h1>
        <div className="flex gap-2">
          <select value={choice} onChange={(e) => setChoice(e.target.value as LangChoice)} aria-label="Language" className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-sm">
            <option value="auto">Auto भाषा</option>
            <option value="hi">हिंदी</option>
            <option value="mr">मराठी</option>
          </select>
          <button type="button" className="btn-quiet" aria-label={voiceOn ? 'Mute Drishti' : 'Unmute Drishti'} onClick={() => { if (voiceOn) silence(); setVoiceOn(!voiceOn); }}>
            {voiceOn ? <Volume2 className="size-4" /> : <VolumeX className="size-4" />}
          </button>
        </div>
      </header>
      {offline && <p role="alert" className="rounded-lg bg-red-600 px-3 py-1.5 text-center text-sm font-semibold text-white">कनेक्शन टूट गया है। इस स्क्रीन पर भरोसा न करें।</p>}
      <BoxFace box={box} />
      <CareBar state={state} compact />
      <main className="min-h-0 flex-1 space-y-2 overflow-y-auto">
        <CareCard state={state} act={act} />
        <BankLog state={state} />
        {current ? (
          <CaseCard c={current} lang={state!.lang} act={act} onScan={() => setScanning(true)} />
        ) : (
          <p className="p-6 text-center text-lg text-slate-500">पेमेंट पर नज़र है। साउंडबॉक्स चुप रहे तो पूछिए।</p>
        )}
      </main>
      {(voice.heard || notice) && <p data-testid="heard" className="text-center text-sm text-slate-500">{notice || voice.heard}</p>}
      <footer className="grid grid-cols-3 items-center gap-2 pb-2">
        <button
          type="button"
          aria-pressed={voice.handsFree}
          disabled={!state?.ai.voice}
          onClick={() => voice.setHandsFree(!voice.handsFree)}
          className={`flex flex-col items-center rounded-2xl border py-2 text-xs font-semibold disabled:opacity-40 ${voice.handsFree ? 'border-emerald-600 bg-emerald-600 text-white' : 'border-slate-300'}`}
        >
          <Ear className="size-6" /> {voice.handsFree ? 'सुन रहा हूँ' : 'हमेशा सुनें'}
        </button>
        <button
          type="button"
          onClick={voice.tap}
          disabled={!state?.ai.voice || voice.handsFree}
          aria-label={voice.status === 'listening' ? 'Stop recording' : 'Speak to Drishti'}
          className={`mx-auto flex size-20 items-center justify-center rounded-full text-white shadow-lg disabled:opacity-40 ${voice.status === 'listening' ? 'animate-pulse bg-red-600' : 'bg-navy'}`}
        >
          {voice.status === 'listening' ? <Square className="size-7" /> : <Mic className="size-9" />}
        </button>
        <button type="button" onClick={() => setScanning(true)} className="flex flex-col items-center rounded-2xl border border-slate-300 py-2 text-xs font-semibold">
          <ScanLine className="size-6" /> QR जाँचें
        </button>
      </footer>
      {scanning && <Scanner act={act} onClose={closeScanner} />}
    </div>
  );
}
