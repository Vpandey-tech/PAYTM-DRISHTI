import { CheckCircle2, ShieldAlert, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { post, type Act } from './lib/api';
import { findQr, sendImage } from './lib/images';

export type Sample = 'valid_standee' | 'fake_sticker';

interface ScanResult {
  case: string;
  scan_id?: string;
  vpa: string | null;
  name: string | null;
  mine: string;
  match: boolean | null;
  reported: boolean;
}

/**
 * The QR check. It reads the standee (live camera, a photo, or a demo sample), then shows exactly which
 * account the QR pays. A QR that pays someone else is reported to Paytm at once; the alarm needs a yes.
 */
export function Scanner({ act, onClose, sample }: { act: Act; onClose: () => void; sample?: Sample }) {
  const video = useRef<HTMLVideoElement>(null);
  const [problem, setProblem] = useState('');
  const [result, setResult] = useState<ScanResult | null>(null);
  const [alarm, setAlarm] = useState(false);

  useEffect(() => {
    let alive = true;
    let timer: number;
    let stream: MediaStream | null = null;
    const check = (qr: string) => act(async () => { if (alive) setResult(await post<ScanResult>('/api/scan', { qr })); });
    void (async () => {
      if (sample) {
        // Demo sample: read the printed sticker image exactly as the camera would.
        const bitmap = await createImageBitmap(await fetch(`/samples/${sample}.png`).then((r) => r.blob()));
        await check(findQr(bitmap, bitmap.width, bitmap.height, 1600) ?? '');
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
        if (!alive) return stream.getTracks().forEach((t) => t.stop());
        video.current!.srcObject = stream;
        await video.current!.play();
        timer = window.setInterval(() => {
          const v = video.current;
          if (!alive || !v || !v.videoWidth) return;
          const qr = findQr(v, v.videoWidth, v.videoHeight, 800);
          if (!qr) return;
          window.clearInterval(timer);
          stream?.getTracks().forEach((t) => t.stop());
          void check(qr);
        }, 250);
      } catch {
        setProblem('कैमरा उपलब्ध नहीं है। फोटो चुनिए।');
      }
    })();
    return () => {
      alive = false;
      window.clearInterval(timer);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [act, sample]);

  const soundAlarm = () =>
    act(async () => {
      await post('/api/scan/confirm', { scan_id: result?.scan_id });
      setAlarm(true);
    });

  return (
    <div role="dialog" aria-label="QR scanner" className="fixed inset-0 z-40 flex flex-col items-center justify-center gap-4 bg-slate-950/95 p-4">
      <button type="button" aria-label="Close scanner" className="absolute right-4 top-4 rounded-full bg-white/10 p-2 text-white" onClick={onClose}>
        <X className="size-6" />
      </button>

      {result ? (
        <div data-testid="scan-result" className="w-full max-w-md space-y-3 rounded-3xl bg-white p-6">
          {result.match === null && <p className="text-lg font-bold text-slate-800">QR पढ़ा नहीं गया · Not a UPI payment QR</p>}
          {result.match === true && (
            <p className="flex items-center gap-2 text-xl font-extrabold text-emerald-700"><CheckCircle2 className="size-7" /> यह QR आपका है</p>
          )}
          {result.match === false && (
            <p className="flex items-center gap-2 text-xl font-extrabold text-red-700"><ShieldAlert className="size-7" /> यह QR आपका नहीं है</p>
          )}
          {result.vpa && (
            <dl className="space-y-1 rounded-xl bg-slate-50 p-3 text-sm">
              <div className="flex justify-between gap-3"><dt className="text-slate-500">This QR pays</dt><dd data-testid="scan-vpa" className={`break-all font-mono font-bold ${result.match ? 'text-emerald-700' : 'text-red-700'}`}>{result.vpa}</dd></div>
              {result.name && <div className="flex justify-between gap-3"><dt className="text-slate-500">Name printed on it</dt><dd className="text-right">{result.name}</dd></div>}
              <div className="flex justify-between gap-3"><dt className="text-slate-500">Your account</dt><dd className="break-all font-mono">{result.mine}</dd></div>
            </dl>
          )}
          {result.reported && (
            <p className="text-sm text-slate-600">Reported to the Paytm team to verify. Stop using this QR.</p>
          )}
          <div className="grid gap-2">
            {result.reported && !alarm && (
              <button type="button" className="btn !bg-red-600 !py-3" onClick={soundAlarm}>हाँ, नकली है · अलार्म बजाओ</button>
            )}
            {alarm && <p className="text-center font-semibold text-red-700">अलार्म भेजा गया · Alarm sent to the box</p>}
            <button type="button" className="btn-quiet !py-3" onClick={onClose}>बंद करें · Close</button>
          </div>
        </div>
      ) : (
        <>
          <p className="text-center text-lg font-semibold text-white">{sample ? 'QR पढ़ रहा हूँ…' : 'अपना QR स्टैंडी कैमरे के सामने रखें'}</p>
          {sample ? (
            <img src={`/samples/${sample}.png`} alt="QR being checked" className="aspect-square w-full max-w-xs rounded-3xl border-4 border-cyan bg-white object-contain p-2" />
          ) : problem ? (
            <p className="text-amber-300">{problem}</p>
          ) : (
            <video ref={video} muted playsInline className="aspect-square w-full max-w-md rounded-3xl border-4 border-cyan object-cover" />
          )}
          {!sample && (
            <label className="btn-quiet cursor-pointer">
              फोटो चुनें · Choose a photo
              <input
                type="file"
                accept="image/*"
                className="sr-only"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void act(async () => { const r = (await sendImage(file)) as ScanResult; if (r && 'vpa' in r) setResult(r); else onClose(); });
                }}
              />
            </label>
          )}
        </>
      )}
    </div>
  );
}
