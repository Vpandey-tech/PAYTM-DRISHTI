import { useCallback, useEffect, useRef, useState } from 'react';
import type { Act, State } from './api';
import { say, type Lang } from './audio';

export type LangChoice = 'auto' | Lang;

// The Soundbox itself announces these, so Drishti stays quiet to avoid saying them twice.
// BANK_CLEARED is followed at once by the box's own "₹… प्राप्त हुए", so saying it too would repeat the amount.
const BOX_SPEAKS = new Set(['SENDING', 'ANNOUNCED', 'SIREN_SENDING', 'SIREN_ON', 'BANK_CLEARED']);

/** Live server state, plus a wrapper that shows errors from actions. */
export function useDrishti(choice: LangChoice) {
  const [state, setState] = useState<State | null>(null);
  const [offline, setOffline] = useState(false);
  const [notice, setNotice] = useState('');
  const [locked, setLocked] = useState(false);
  const refresh = useRef<() => void>(() => {});

  useEffect(() => {
    let stopped = false;
    let timer: number;
    let sequence = 0;
    async function poll() {
      window.clearTimeout(timer);
      const mine = ++sequence;
      try {
        const reply = await fetch(`/api/state?lang=${choice}`, { signal: AbortSignal.timeout(5000) });
        if (reply.status === 403 && !stopped) setLocked(true);
        if (!reply.ok) throw new Error();
        const next = (await reply.json()) as State;
        if (!stopped && mine === sequence) {
          setState(next);
          setOffline(false);
        }
      } catch {
        if (!stopped) setOffline(true);
      }
      if (!stopped && mine === sequence) timer = window.setTimeout(poll, 600);
    }
    refresh.current = () => void poll();
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [choice]);

  const act: Act = useCallback(async (job) => {
    try {
      setNotice('');
      await job();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Something went wrong');
    }
    refresh.current();
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 4500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  return { state, offline: offline && !locked, locked, notice, act };
}

/**
 * Answer out loud every time the shopkeeper asks, and whenever a verdict changes by itself.
 * Only the screen that is acting as the shop's speaker talks.
 */
export function useSpokenVerdicts(state: State | null, enabled: boolean) {
  const last = useRef({ verdict: '', asked: 0 });
  const top = state?.cases[0];
  const verdict = top ? `${top.id}:${top.code}` : '';
  const asked = Math.max(0, ...(top?.steps.filter((s) => s.code === 'ASKED').map((s) => s.id) ?? []));

  useEffect(() => {
    if (!state) return;
    if (!top) {
      last.current = { verdict: '', asked: 0 };
      return;
    }
    const questioned = asked > last.current.asked;
    const changed = verdict !== last.current.verdict;
    if (!questioned && !changed) return;
    last.current = { verdict, asked: Math.max(asked, last.current.asked) };
    if (enabled && (questioned || (changed && !BOX_SPEAKS.has(top.code)))) say(top.message, state.lang);
  }, [enabled, verdict, asked]); // eslint-disable-line react-hooks/exhaustive-deps
}

/**
 * Speak the care agent's question once when it appears, and confirm once when a complaint is sent.
 * Everything else about complaints is shown quietly, so the shopkeeper is never nagged.
 */
export function useSpokenCare(state: State | null, enabled: boolean) {
  const said = useRef(new Set<string>());
  const ask = state?.care.ask;
  const update = state?.care.update;
  useEffect(() => {
    if (!state) return;
    const fresh = (ts: number) => state.now - ts < 20; // never replay old news after a reload
    if (ask && !said.current.has(ask.id)) {
      said.current.add(ask.id);
      if (enabled && fresh(ask.ts)) say(ask.message, state.lang);
    }
    if (update?.code === 'FILED' && !said.current.has(update.id)) {
      said.current.add(update.id);
      if (enabled && fresh(update.ts)) say(update.message, state.lang);
    }
  }, [enabled, ask?.id, update?.id]); // eslint-disable-line react-hooks/exhaustive-deps
}
