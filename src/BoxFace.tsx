import { BellRing, ShieldAlert, Volume2, WifiOff } from 'lucide-react';
import type { useSoundbox } from './lib/useSoundbox';

function Face({ mode, screen }: Pick<ReturnType<typeof useSoundbox>, 'mode' | 'screen'>) {
  if (mode === 'off') {
    return (
      <>
        <WifiOff className="size-8 text-slate-600" />
        <p className="mt-2 text-slate-500">Power off</p>
      </>
    );
  }
  if (screen.kind === 'chime') {
    return (
      <>
        <BellRing className="size-7 text-emerald-400" />
        <p data-testid="box-amount" className="font-display text-5xl font-extrabold text-emerald-300">{screen.amount}</p>
        <p className="text-sm text-emerald-200">प्राप्त हुए · signature verified</p>
      </>
    );
  }
  if (screen.kind === 'siren') {
    return (
      <>
        <ShieldAlert className="size-8 text-red-400" />
        <p data-testid="box-amount" className="font-display text-4xl font-extrabold text-red-300">नकली QR</p>
        <p className="break-all text-sm text-red-200">{screen.vpa}</p>
      </>
    );
  }
  if (screen.kind === 'blocked') {
    return (
      <>
        <ShieldAlert className="size-8 text-amber-400" />
        <p className="mt-2 text-amber-300">Command refused: {screen.reason}</p>
      </>
    );
  }
  return (
    <>
      <Volume2 className="size-8 text-slate-500" />
      <p data-testid="box-amount" className="mt-2 text-slate-400">Silent</p>
    </>
  );
}

export function BoxFace({ box }: { box: ReturnType<typeof useSoundbox> }) {
  const ring =
    box.screen.kind === 'chime' ? 'ring-emerald-500' : box.screen.kind === 'siren' ? 'ring-red-500 animate-pulse' : 'ring-slate-700';
  return (
    <div data-testid="soundbox" className={`flex h-44 shrink-0 flex-col items-center justify-center rounded-2xl bg-slate-900 px-3 text-center ring-4 ${ring}`}>
      {box.active ? (
        <Face mode={box.mode} screen={box.screen} />
      ) : (
        <>
          <p className="text-sm text-slate-300">The Soundbox is now on another screen.</p>
          <button type="button" className="btn mt-3" onClick={box.takeOver}>यहाँ चलाएँ · Use this one</button>
        </>
      )}
    </div>
  );
}
