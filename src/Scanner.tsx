import { X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { post, type Act } from './lib/api';
import { findQr, sendImage } from './lib/images';

/** Live camera: point at the standee and the QR is checked by itself, with no shutter button. */
export function Scanner({ act, onClose }: { act: Act; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    let alive = true;
    let timer: number;
    let stream: MediaStream | null = null;
    void (async () => {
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
          alive = false;
          window.clearInterval(timer);
          void act(() => post('/api/scan', { qr })).then(onClose);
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
  }, [act, onClose]);

  return (
    <div role="dialog" aria-label="QR scanner" className="fixed inset-0 z-40 flex flex-col items-center justify-center gap-4 bg-slate-950/95 p-4">
      <button type="button" aria-label="Close scanner" className="absolute right-4 top-4 rounded-full bg-white/10 p-2 text-white" onClick={onClose}>
        <X className="size-6" />
      </button>
      <p className="text-center text-lg font-semibold text-white">अपना QR स्टैंडी कैमरे के सामने रखें</p>
      {problem ? (
        <p className="text-amber-300">{problem}</p>
      ) : (
        <video ref={video} muted playsInline className="aspect-square w-full max-w-md rounded-3xl border-4 border-cyan object-cover" />
      )}
      <label className="btn-quiet cursor-pointer">
        फोटो चुनें · Choose a photo
        <input
          type="file"
          accept="image/*"
          className="sr-only"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void act(() => sendImage(file)).then(onClose);
          }}
        />
      </label>
    </div>
  );
}
