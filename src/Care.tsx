import { Activity, ShieldCheck } from 'lucide-react';
import { post, type Act, type State } from './lib/api';

const SHORT: Record<string, string> = { SOUNDBOX: 'Soundbox', BANK: 'Bank delays', QR: 'Money missing' };

/** One line that says what the agent is doing right now, plus this week's problem counts. Updated in place. */
export function CareBar({ state, compact = false }: { state: State | null; compact?: boolean }) {
  if (!state) return null;
  const top = state.cases[0];
  const verifying = state.care.watch.find((w) => w.state === 'VERIFYING');
  const activity =
    top && ['SENT', 'REPAIRING', 'RESENT'].includes(top.state) ? 'Fixing the Soundbox and checking it spoke'
    : state.stats.watching > 0 ? 'Watching the bank for a pending payment'
    : state.care.ask ? 'Waiting for your answer'
    : verifying ? `Checking Paytm's fix holds (${Math.ceil((verifying.verify_left ?? 0) / 60)} min left)`
    : 'Watching payments and Soundbox health';
  const heartbeat = state.box_seen == null ? 'no box yet' : state.box_online ? `box heartbeat ${Math.round(state.box_seen)}s ago` : 'box offline';

  return (
    <div data-testid="care-bar" className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-slate-50 px-3 py-1.5 text-xs text-slate-600">
      <span className="flex items-center gap-1.5 font-semibold text-navy">
        <Activity className="size-3.5 animate-pulse text-cyan" /> {activity}
      </span>
      {!compact && <span className="text-slate-400">{heartbeat}</span>}
      <span className="ml-auto flex gap-1.5">
        {state.care.watch.map((w) => (
          <span
            key={w.problem}
            title={`${w.label}: ${w.count} this week; asks after ${w.threshold}`}
            className={`rounded-full px-2 py-0.5 font-semibold ${
              w.state === 'FILED' ? 'bg-violet-100 text-violet-800'
              : w.state === 'VERIFYING' ? 'bg-sky-100 text-sky-800'
              : w.count >= w.threshold ? 'bg-amber-100 text-amber-800'
              : 'bg-white text-slate-500 ring-1 ring-slate-200'}`}
          >
            {SHORT[w.problem]} {w.state === 'FILED' ? '· complaint sent' : w.state === 'VERIFYING' ? '· checking fix' : `${w.count}/${w.threshold}`}
          </span>
        ))}
      </span>
    </div>
  );
}

const BANK_STATE: Record<string, string> = {
  PENDING: 'pending', BANK_OVERDUE: 'late · Paytm team told', BANK_STUCK: 'stuck · talk to your bank',
  BANK_CLEARED: 'cleared', FAILED: 'failed',
};

/** Payments Drishti is watching at the bank, with how many daily checks it has made. */
export function BankLog({ state }: { state: State | null }) {
  const rows = state?.bank_log.filter((r) => r.state !== 'DONE' || state.now - r.checked < 300) ?? [];
  if (!rows.length) return null;
  return (
    <div data-testid="bank-log" className="shrink-0 rounded-xl border border-amber-200 bg-amber-50/60 px-3 py-2 text-xs">
      <p className="mb-1 font-bold uppercase tracking-wide text-amber-800">Bank watch</p>
      <ul className="space-y-0.5">
        {rows.map((r) => (
          <li key={r.rrn + r.since} className="flex flex-wrap justify-between gap-x-3">
            <span><b>{r.amt}</b> <span className="font-mono text-slate-500">…{r.rrn}</span></span>
            <span className="text-slate-600">
              {r.batch && r.state !== 'DONE' ? `in bank report ${r.batch}` : BANK_STATE[r.code] ?? r.code.toLowerCase()}
              {r.days > 0 && ` · ${r.days} daily check${r.days > 1 ? 's' : ''}`}
              {' · '}{new Date(r.checked * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The agent's question (send a complaint?) or its latest news about a complaint. */
export function CareCard({ state, act }: { state: State | null; act: Act }) {
  const ask = state?.care.ask;
  if (ask) {
    const answer = (send: boolean) => act(() => post(`/api/care/${ask.id}`, { send }));
    return (
      <div data-testid="care-ask" className="shrink-0 rounded-2xl border border-violet-300 bg-violet-50 px-4 py-3">
        <p className="text-xs font-bold uppercase tracking-wide text-violet-700">{ask.title}</p>
        <p className="mt-0.5 text-base font-bold leading-snug text-navy">{ask.message}</p>
        <p className="text-sm text-slate-600">{ask.message_en}</p>
        <details className="mt-2 text-xs text-slate-600">
          <summary className="cursor-pointer font-semibold text-violet-800">What Paytm will receive</summary>
          <ul className="mt-1 space-y-0.5">
            {ask.evidence.incidents.map((i) => (
              <li key={i.ts}><span className="font-mono text-slate-400">{new Date(i.ts * 1000).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}</span> {i.text}</li>
            ))}
          </ul>
          <p className="mt-1"><b>Likely cause:</b> {ask.evidence.cause}</p>
          {ask.evidence.pattern && <p><b>Pattern:</b> {ask.evidence.pattern}</p>}
        </details>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <button type="button" className="btn !bg-violet-700" onClick={() => answer(true)}>हाँ, भेजो · Send</button>
          <button type="button" className="btn-quiet" onClick={() => answer(false)}>बाद में · Later</button>
        </div>
      </div>
    );
  }
  const update = state?.care.update;
  if (!update || !state || state.now - update.ts > 600) return null;
  return (
    <div data-testid="care-update" data-code={update.code} className="flex shrink-0 items-start gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2">
      <ShieldCheck className="mt-0.5 size-4 shrink-0 text-violet-700" />
      <p className="text-sm"><b>{update.title}.</b> <span className="text-slate-600">{update.message_en}</span></p>
    </div>
  );
}
