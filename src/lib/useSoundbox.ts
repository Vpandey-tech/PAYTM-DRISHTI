import { useCallback, useEffect, useRef, useState } from 'react';
import { post, type BoxMode } from './api';
import { playChime, playSiren, type Lang } from './audio';
import { verifyCommand, type Command } from './verifier';

export type BoxScreen =
  | { kind: 'idle' }
  | { kind: 'chime'; amount: string }
  | { kind: 'siren'; vpa: string }
  | { kind: 'blocked'; reason: string };

interface Signed {
  payload: string;
  sig: string;
}

interface SyncReply {
  active: boolean;
  rekey: boolean;
  mode: BoxMode;
  now: number;
  commands: (Signed & { id: string })[];
  attack: { id: string; samples: (Signed & { name: string })[] } | null;
}

const MEMORY = 'drishti_box_memory_v2';

function remember() {
  try {
    const raw = JSON.parse(localStorage.getItem(MEMORY) ?? '{}');
    return { ids: new Set<string>(raw.ids ?? []), rrns: new Set<string>(raw.rrns ?? []) };
  } catch {
    return { ids: new Set<string>(), rrns: new Set<string>() };
  }
}

function store(command: Command) {
  const memory = remember();
  memory.ids.add(command.jti);
  if (command.rrn) memory.rrns.add(command.rrn);
  localStorage.setItem(MEMORY, JSON.stringify({ ids: [...memory.ids].slice(-500), rrns: [...memory.rrns].slice(-500) }));
}

export function formatPaise(paise: number): string {
  return `₹${(paise / 100).toLocaleString('en-IN', { minimumFractionDigits: paise % 100 ? 2 : 0 })}`;
}

const newId = () => `box-${crypto.getRandomValues(new Uint32Array(2)).join('')}`;

/** A software Soundbox: it polls for commands, trusts only what it can verify, then confirms. */
export function useSoundbox(powered: boolean, lang: Lang) {
  const [mode, setMode] = useState<BoxMode>('ok');
  const [screen, setScreen] = useState<BoxScreen>({ kind: 'idle' });
  const [active, setActive] = useState(true);
  const langRef = useRef(lang);
  const config = useRef<{ device_id: string; public_key: string } | null>(null);
  const boxId = useRef(newId());
  const claim = useRef(true);
  const suspended = useRef(false);
  const acks = useRef<{ id: string; jti: string; ok: boolean; code: string }[]>([]);
  const report = useRef<{ id: string; results: { name: string; blocked: boolean; code: string }[] } | null>(null);
  const clockSkew = useRef(0);
  langRef.current = lang;

  const clear = useCallback(() => setScreen({ kind: 'idle' }), []);

  // Like a real box, the screen goes quiet again, so an old amount is never mistaken for a new payment.
  useEffect(() => {
    if (screen.kind === 'idle') return;
    const timer = window.setTimeout(clear, screen.kind === 'siren' ? 15000 : 8000);
    return () => window.clearTimeout(timer);
  }, [screen, clear]);

  const takeOver = useCallback(() => {
    claim.current = true;
    suspended.current = false;
    setActive(true);
  }, []);

  useEffect(() => {
    if (!powered) return;
    let stopped = false;
    let timer: number;

    const check = (item: Signed) => {
      const memory = remember();
      return verifyCommand({
        payload: item.payload,
        sig: item.sig,
        publicKey: config.current!.public_key,
        deviceId: config.current!.device_id,
        now: Date.now() / 1000 + clockSkew.current,
        playedIds: memory.ids,
        announced: memory.rrns,
      });
    };

    async function cycle() {
      try {
        config.current ??= await fetch('/api/box/config').then((r) => r.json());
        if (suspended.current) return;
        const sent = acks.current;
        const reply = await post<SyncReply>('/api/box/sync', {
          box_id: boxId.current,
          public_key: config.current!.public_key,
          claim: claim.current,
          acks: sent,
          attack_results: report.current,
        });
        if (reply.rekey) {
          config.current = null; // the server's key changed: pair again on the next cycle
          return;
        }
        claim.current = false;
        setActive(reply.active);
        if (!reply.active) {
          suspended.current = true; // stay quiet until the user chooses this screen
          return;
        }
        setMode(reply.mode);
        if (reply.mode !== 'ok') {
          setScreen({ kind: 'idle' });
          return;
        }
        acks.current = acks.current.filter((a) => !sent.includes(a));
        report.current = null;
        clockSkew.current = reply.now - Date.now() / 1000;

        if (reply.attack) {
          report.current = {
            id: reply.attack.id,
            results: reply.attack.samples.map((sample) => {
              const result = check(sample);
              return { name: sample.name, blocked: result.ok === false, code: result.ok === false ? result.code : 'ACCEPTED' };
            }),
          };
        }

        for (const item of reply.commands) {
          const result = check(item);
          let jti = '';
          try {
            jti = String(JSON.parse(item.payload).jti ?? '');
          } catch {
            // an unreadable payload is reported as rejected below
          }
          if (result.ok === true) {
            const c = result.command;
            store(c);
            if (c.cmd === 'CHIME') {
              setScreen({ kind: 'chime', amount: formatPaise(c.amount_paise!) });
              playChime(c.amount_paise!, langRef.current);
            } else {
              setScreen({ kind: 'siren', vpa: c.observed_vpa ?? '' });
              playSiren(langRef.current);
            }
            acks.current.push({ id: item.id, jti, ok: true, code: '' });
          } else if (result.code === 'REPLAY' || result.code === 'ALREADY_ANNOUNCED') {
            acks.current.push({ id: item.id, jti, ok: true, code: result.code }); // already played: confirm quietly
          } else {
            setScreen({ kind: 'blocked', reason: result.code });
            acks.current.push({ id: item.id, jti, ok: false, code: result.code });
          }
        }
      } catch {
        // the next cycle retries; unsent confirmations are kept
      } finally {
        if (!stopped) timer = window.setTimeout(cycle, 600);
      }
    }

    void cycle();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [powered]);

  return { mode, screen, clear, active, takeOver };
}
