import { post, type Act, type State, type Ticket } from './lib/api';

function Complaint({ t }: { t: Ticket }) {
  const d = t.data;
  return (
    <div className="mt-1 space-y-1 text-xs text-slate-700">
      <p className="font-semibold">{d.title} · {d.count}× ({d.first} → {d.last})</p>
      {d.note && <p className="font-semibold text-red-700">{d.note}</p>}
      <p><b>Likely cause:</b> {d.cause}</p>
      <p><b>Asked of Paytm:</b> {d.action}</p>
      {d.pattern && <p><b>Pattern:</b> {d.pattern}</p>}
      {d.impact && <p><b>Affected:</b> {d.impact}</p>}
      <details>
        <summary className="cursor-pointer font-semibold text-violet-800">Evidence ({d.incidents?.length})</summary>
        <ul className="mt-1 space-y-0.5">
          {d.incidents?.map((i) => (
            <li key={i.ts}><span className="font-mono text-slate-400">{new Date(i.ts * 1000).toLocaleTimeString('en-GB')}</span> {i.text}</li>
          ))}
        </ul>
      </details>
      <p className="text-slate-500">{d.merchant} · {d.device} · {d.consent}</p>
    </div>
  );
}

const NAMES: Record<Ticket['type'], string> = {
  FRAUD: 'Fraud alert',
  TECHNICIAN: 'Technician visit',
  BANK: 'Bank delay (bank side)',
  COMPLAINT: 'Complaint from the shopkeeper',
};

const BUTTON: Record<Ticket['type'], string> = {
  FRAUD: 'Take over',
  TECHNICIAN: 'Dispatch technician',
  BANK: 'Take over',
  COMPLAINT: 'Mark fixed',
};

export function Ops({ state, act }: { state: State | null; act: Act }) {
  const tickets = state?.tickets ?? [];
  const stats = state?.stats ?? { announced: 0, false: 0, audit_ok: true };
  const attack = state?.attack;
  const resolve = (id: string) => act(() => post(`/api/tickets/${id}`, { action: 'done' }));
  return (
    <section aria-label="Paytm team" className="panel">
      <h2 className="panel-title">Paytm team</h2>

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto">
        {tickets.length === 0 && <p className="text-sm text-slate-500">Nothing needs a human right now.</p>}
        {tickets.map((t) => (
          <article key={t.id} data-testid={`ticket-${t.type}`} className={`rounded-xl border p-3 ${t.status === 'OPEN' ? 'border-violet-300 bg-violet-50' : 'border-slate-200 opacity-60'}`}>
            <div className="flex items-center justify-between text-sm font-bold">
              <span>{t.type === 'BANK' && t.data.batch ? `Bank report · ${t.data.batch}` : NAMES[t.type]}{t.data.ref ? ` · ${t.data.ref}` : ''}</span>
              <span className="font-mono text-[11px] text-slate-500">{t.status}</span>
            </div>
            {t.type === 'COMPLAINT' ? (
              <Complaint t={t} />
            ) : (
              <p className="mt-0.5 break-all text-xs text-slate-600">
                {[t.data.amt, t.data.payer, t.data.vpa, t.data.proof, t.data.device].filter(Boolean).join(' · ')}
              </p>
            )}
            {t.status === 'OPEN' && (
              <button type="button" className="btn mt-2 w-full" onClick={() => resolve(t.id)}>
                {BUTTON[t.type]}
              </button>
            )}
          </article>
        ))}
      </div>

      <div className="space-y-2 border-t border-slate-200 pt-3">
        <div className="grid grid-cols-2 gap-2 text-center">
          <div className="rounded-xl bg-slate-100 p-2">
            <p className="font-display text-2xl font-extrabold">{stats.announced}</p>
            <p className="text-xs text-slate-500">confirmed announcements</p>
          </div>
          <div className={`rounded-xl p-2 ${stats.false ? 'bg-red-100' : 'bg-emerald-50'}`}>
            <p data-testid="false-count" className="font-display text-2xl font-extrabold">{stats.false}</p>
            <p className="text-xs text-slate-500">without settled money</p>
          </div>
        </div>
        <button type="button" className="btn-quiet w-full" onClick={() => act(() => post('/api/sim/attack'))}>
          Try to cheat the Soundbox
        </button>
        {attack && !attack.results && <p className="text-center text-xs text-slate-500">Waiting for a working Soundbox…</p>}
        {attack?.results && (
          <ul data-testid="attacks" className="space-y-1">
            {attack.results.map((a) => (
              <li key={a.name} className="flex items-center justify-between gap-2 text-xs">
                <span>{a.name}</span>
                <b className={a.blocked ? 'text-emerald-700' : 'text-red-600'}>{a.blocked ? 'Blocked' : 'ACCEPTED'}</b>
              </li>
            ))}
          </ul>
        )}
        <p className="text-center text-[11px] text-slate-400">Audit log {stats.audit_ok ? 'intact' : 'ALTERED'} · hash-chained</p>
      </div>
    </section>
  );
}
