import { RotateCcw, Smartphone, Volume2, VolumeX } from 'lucide-react';
import QRCode from 'qrcode';
import { useCallback, useEffect, useState } from 'react';
import { Counter, type CustomerPhone } from './Counter';
import { Drishti } from './Drishti';
import { Ops } from './Ops';
import { Phone } from './Phone';
import { Scanner, type Sample } from './Scanner';
import { post } from './lib/api';
import { silence, unlockAudio } from './lib/audio';
import { useDrishti, useSpokenCare, useSpokenVerdicts, type LangChoice } from './lib/useDrishti';
import { formatPaise, useSoundbox } from './lib/useSoundbox';

function PhonePairing({ onClose }: { onClose: (available: boolean) => void }) {
  const [link, setLink] = useState<{ url: string; image: string; selfSigned: boolean } | null | undefined>(undefined);
  useEffect(() => {
    void fetch('/api/phone')
      .then((r) => r.json())
      .then(async ({ url, self_signed }) =>
        setLink(url ? { url, selfSigned: self_signed, image: await QRCode.toDataURL(url, { width: 260, margin: 1 }) } : null))
      .catch(() => setLink(null));
  }, []);
  return (
    <div role="dialog" aria-label="Connect a phone" className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/80 p-6">
      <div className="max-w-md space-y-3 rounded-3xl bg-white p-7 text-center shadow-2xl">
        <p className="font-display text-xl font-extrabold text-navy">Use a phone as the Soundbox</p>
        {link && (
          <>
            <img src={link.image} alt="Pairing QR code" className="mx-auto" />
            <p className="break-all font-mono text-[11px] text-slate-500">{link.url}</p>
            <p className="text-sm text-slate-600">
              {link.selfSigned
                ? <>Same Wi-Fi or hotspot. Scan with the phone camera, choose <b>Advanced → Proceed</b> on the warning, then tap the button.</>
                : <>Scan with the phone camera (any network), then tap the button. Keep this code private: it opens the shop's view.</>}
            </p>
          </>
        )}
        {link === null && (
          <p className="text-sm text-slate-600">Phone access is off. Stop the server and run <code className="rounded bg-slate-100 px-1.5 py-0.5">.\start_demo.ps1 -Phone</code></p>
        )}
        <button type="button" className="btn w-full" onClick={() => onClose(link !== null)}>Done</button>
      </div>
    </div>
  );
}

function Dashboard() {
  // Where the Soundbox lives: not chosen yet, on this laptop, or on the shopkeeper's phone.
  const [speaker, setSpeaker] = useState<'unset' | 'here' | 'phone'>('unset');
  const [pairing, setPairing] = useState(false);
  const [choice, setChoice] = useState<LangChoice>('auto');
  const [voiceOn, setVoiceOn] = useState(true);
  const [scanning, setScanning] = useState<false | 'camera' | Sample>(false);
  const [customer, setCustomer] = useState<CustomerPhone | null>(null);
  const { state, offline, locked, notice, act } = useDrishti(choice);
  const box = useSoundbox(speaker === 'here', state?.lang ?? 'hi');
  useSpokenVerdicts(state, speaker === 'here' && box.active && voiceOn);
  useSpokenCare(state, speaker === 'here' && box.active && voiceOn);
  const closeScanner = useCallback(() => setScanning(false), []);

  const reset = () =>
    act(async () => {
      silence();
      box.clear();
      setCustomer(null);
      await post('/api/sim/reset');
    });

  if (locked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-100 p-6">
        <div className="max-w-md rounded-3xl bg-white p-8 text-center shadow-xl">
          <p className="font-display text-2xl font-extrabold text-navy">Paytm Drishti</p>
          <p className="mt-2 text-slate-600">Open this page with your access link: the address followed by <code className="rounded bg-slate-100 px-1">/?key=</code> and your <b>DRISHTI_ACCESS_KEY</b>.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col lg:h-screen">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-2.5">
        <div className="flex flex-wrap items-baseline gap-x-4">
          <h1 className="font-display text-xl font-extrabold text-navy">Paytm Drishti <span className="text-cyan">दृष्टि</span></h1>
          <p className="text-sm text-slate-500">साउंडबॉक्स चुप? सामान दें या रोकें, सेकंडों में।</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="hidden text-xs text-slate-400 xl:inline">{state?.merchant.name} · {state?.merchant.vpa}</span>
          <select value={choice} onChange={(e) => setChoice(e.target.value as LangChoice)} aria-label="Language" className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm">
            <option value="auto">Auto भाषा</option>
            <option value="hi">हिंदी</option>
            <option value="mr">मराठी</option>
          </select>
          <button type="button" className="btn-quiet flex items-center gap-1.5" onClick={() => setPairing(true)}>
            <Smartphone className="size-4" /> Phone
          </button>
          <button type="button" className="btn-quiet" aria-label={voiceOn ? 'Mute Drishti' : 'Unmute Drishti'} onClick={() => { if (voiceOn) silence(); setVoiceOn(!voiceOn); }}>
            {voiceOn ? <Volume2 className="size-4" /> : <VolumeX className="size-4" />}
          </button>
          <button type="button" className="btn-quiet flex items-center gap-1.5" onClick={reset}><RotateCcw className="size-4" /> Reset</button>
        </div>
      </header>

      {offline && <p role="alert" className="bg-red-600 px-5 py-1.5 text-center text-sm font-semibold text-white">Connection to Drishti lost. Do not rely on this screen.</p>}
      {notice && <p role="alert" className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-xl bg-slate-900 px-4 py-2 text-sm text-white shadow-lg">{notice}</p>}

      <main className="grid min-h-0 flex-1 gap-3 p-3 lg:grid-cols-[300px_minmax(0,1fr)_300px]">
        <Counter
          box={box}
          onPhone={speaker === 'phone'}
          state={state}
          customer={customer}
          onMode={(mode) => act(() => post('/api/sim/box', { mode }))}
          onPay={(amount_paise, kind) => act(async () => {
            await post('/api/sim/pay', { amount_paise, kind });
            setCustomer({
              amount: formatPaise(amount_paise),
              to: kind === 'fake_qr' ? 'stranger9981@ybl (the sticker)' : state?.merchant.vpa ?? '',
              status: kind === 'pending' ? 'Processing' : 'Paid ✓',
            });
          })}
          onBank={(success) => act(() => post('/api/sim/bank', { success }))}
        />
        <Drishti state={state} act={act} onScan={(sample) => setScanning(sample ?? 'camera')} />
        <Ops state={state} act={act} />
      </main>

      <footer className="pb-1.5 text-center text-[11px] text-slate-400">
        Demo with a simulated UPI ledger, bank and Soundbox. Commands are Ed25519-signed; the box holds only the public key.
      </footer>

      {scanning && <Scanner act={act} onClose={closeScanner} sample={scanning === 'camera' ? undefined : scanning} />}
      {pairing && (
        <PhonePairing
          onClose={(available) => {
            setPairing(false);
            if (!available && speaker === 'phone') setSpeaker('unset');
          }}
        />
      )}

      {speaker === 'unset' && (
        <div className="fixed inset-0 z-30 flex items-center justify-center bg-slate-900/80 p-6">
          <div className="max-w-md rounded-3xl bg-white p-8 text-center shadow-2xl">
            <p className="font-display text-2xl font-extrabold text-navy">Paytm Drishti</p>
            <p className="mt-2 text-slate-600">An AI teammate that notices a silent Soundbox, repairs it, and never announces money that has not arrived.</p>
            <button type="button" autoFocus className="btn mt-6 w-full !py-3 !text-base" onClick={() => { unlockAudio(); setSpeaker('here'); }}>
              Soundbox on this laptop
            </button>
            <button type="button" className="btn-quiet mt-2 w-full !py-3 !text-base" onClick={() => { setSpeaker('phone'); setPairing(true); }}>
              Soundbox on a phone
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function App() {
  return new URLSearchParams(window.location.search).get('view') === 'phone' ? <Phone /> : <Dashboard />;
}
