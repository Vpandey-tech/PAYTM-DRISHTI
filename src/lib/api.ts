export type VerdictKind = 'GIVE' | 'WAIT' | 'HOLD' | 'CHECK' | 'HUMAN' | 'ASK' | 'INFO';
export type BoxMode = 'ok' | 'stale' | 'off';
export type Act = (job: () => Promise<unknown>) => Promise<void>;

export interface Case {
  id: string;
  state: string;
  verdict: VerdictKind;
  code: string;
  title: string;
  message: string;
  message_en: string;
  steps: { id: number; ts: number; code: string; text: string }[];
  data: {
    rrn?: string;
    scan_id?: string;
    can_confirm?: boolean;
    can_report?: boolean;
    suggest_scan?: boolean;
    options?: { last4: string; payer: string; time: string }[];
  };
}

export interface Evidence {
  problem: string;
  title: string;
  count: number;
  first: string | null;
  last: string | null;
  incidents: { ts: number; text: string }[];
  cause: string;
  action: string;
  pattern: string | null;
  impact: string | null;
  device: string;
  merchant: string;
  ref?: string;
  consent?: string;
  note?: string | null;
}

export interface Ticket {
  id: string;
  type: 'FRAUD' | 'TECHNICIAN' | 'BANK' | 'COMPLAINT';
  status: 'OPEN' | 'DONE';
  created_ts: number;
  data: { amt?: string; payer?: string; vpa?: string; proof?: string; device?: string; batch?: string } & Partial<Evidence>;
}

export interface Care {
  watch: { problem: string; label: string; count: number; threshold: number; state: string; ref: string | null; verify_left: number | null }[];
  ask: { id: string; ts: number; problem: string; count: number; evidence: Evidence; title: string; message: string; message_en: string } | null;
  update: { id: string; code: string; ts: number; ref: string; problem: string; title: string; message: string; message_en: string } | null;
}

export interface State {
  now: number;
  care: Care;
  box_seen: number | null;
  bank_log: { rrn: string; amt: string; state: string; batch: string | null; days: number; code: string; since: number; checked: number }[];
  merchant: { name: string; vpa: string; device: string };
  lang: 'hi' | 'mr';
  box_online: boolean;
  box_mode: BoxMode;
  box_id: string | null;
  attack: { id: string; results: { name: string; blocked: boolean; code: string }[] | null } | null;
  cases: Case[];
  tickets: Ticket[];
  stats: { announced: number; false: number; watching: number; audit_ok: boolean };
  ai: { voice: boolean; vision: boolean };
}

export async function post<T = unknown>(path: string, body: unknown = {}): Promise<T> {
  const reply = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(30000),
  });
  if (!reply.ok) {
    const detail = await reply.json().then((j) => j.detail).catch(() => null);
    throw new Error(typeof detail === 'string' ? detail : `Request failed (${reply.status})`);
  }
  return reply.json() as Promise<T>;
}
