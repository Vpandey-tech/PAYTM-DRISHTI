import { Smartphone } from 'lucide-react';
import { BoxFace } from './BoxFace';
import type { BoxMode, State } from './lib/api';
import { formatPaise, type useSoundbox } from './lib/useSoundbox';

const MODES: { id: BoxMode; label: string }[] = [
  { id: 'ok', label: 'Working' },
  { id: 'stale', label: 'Stuck' },
  { id: 'off', label: 'Powered off' },
];

const STUCK = [120000, 85000, 230000, 64000];

export interface CustomerPhone {
  amount: string;
  to: string;
  status: string;
}

export function Counter({
  box,
  onPhone,
  state,
  customer,
  onMode,
  onPay,
  onBank,
}: {
  box: ReturnType<typeof useSoundbox>;
  onPhone: boolean;
  state: State | null;
  customer: CustomerPhone | null;
  onMode: (mode: BoxMode) => void;
  onPay: (amountPaise: number, kind: string) => void;
  onBank: (success: boolean) => void;
}) {
  // Each stuck payment has a different amount, so several stuck at once can be told apart.
  const stuck = STUCK[(state?.bank_log.length ?? 0) % STUCK.length];
  return (
    <section aria-label="Shop counter" className="panel">
      <h2 className="panel-title">Shop counter</h2>

      {onPhone ? (
        <div data-testid="soundbox" className="flex h-44 shrink-0 flex-col items-center justify-center rounded-2xl bg-slate-900 px-3 text-center ring-4 ring-slate-700">
          <Smartphone className={`size-8 ${state?.box_online ? 'text-emerald-400' : 'text-slate-500'}`} />
          <p className="mt-2 text-sm text-slate-200">
            {state?.box_online ? 'Soundbox is live on the phone' : 'Waiting for the phone Soundbox'}
          </p>
        </div>
      ) : (
        <BoxFace box={box} />
      )}

      <div>
        <p className="label">Soundbox condition (simulate)</p>
        <div className="grid grid-cols-3 gap-1 rounded-xl bg-slate-100 p-1">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              aria-pressed={state?.box_mode === m.id}
              onClick={() => onMode(m.id)}
              className={`rounded-lg px-1 py-1.5 text-xs font-semibold ${state?.box_mode === m.id ? 'bg-white text-navy shadow-sm' : 'text-slate-500'}`}
            >
              {m.label}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-1.5">
        <p className="label">Customer pays (simulate)</p>
        <button type="button" className="sim" onClick={() => onPay(45000, 'success')}><b>₹450</b> payment succeeds</button>
        <button type="button" className="sim" onClick={() => onPay(stuck, 'pending')}><b>{formatPaise(stuck)}</b> stuck at bank</button>
        <button type="button" className="sim" onClick={() => onPay(45000, 'fake_qr')}><b>₹450</b> to a fake QR sticker</button>
      </div>

      {customer && (
        <div data-testid="customer-phone" className="rounded-xl border border-slate-200 bg-slate-50 p-3">
          <p className="label">Customer's phone shows</p>
          <p className="font-display text-xl font-bold">{customer.amount} <span className="text-sm font-semibold text-slate-600">{customer.status}</span></p>
          <p className="break-all text-xs text-slate-500">to {customer.to}</p>
        </div>
      )}

      {(state?.stats.watching ?? 0) > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
          <p className="label !text-amber-700">Bank decides (simulate)</p>
          <div className="grid grid-cols-2 gap-2">
            <button type="button" className="btn" onClick={() => onBank(true)}>Bank succeeds</button>
            <button type="button" className="btn-quiet" onClick={() => onBank(false)}>Bank fails</button>
          </div>
        </div>
      )}
    </section>
  );
}
