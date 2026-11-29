import nacl from 'tweetnacl';

export interface Command {
  cmd: 'CHIME' | 'SIREN';
  device_id: string;
  jti: string;
  iat: number;
  exp: number;
  rrn?: string;
  amount_paise?: number;
  observed_vpa?: string;
}

export type RejectCode =
  | 'BAD_SIGNATURE'
  | 'MALFORMED'
  | 'WRONG_DEVICE'
  | 'EXPIRED'
  | 'REPLAY'
  | 'ALREADY_ANNOUNCED';

export type Verdict = { ok: true; command: Command } | { ok: false; code: RejectCode };

function fromHex(hex: string): Uint8Array | null {
  if (hex.length % 2 !== 0 || !/^[0-9a-f]*$/i.test(hex)) return null;
  return Uint8Array.from({ length: hex.length / 2 }, (_, i) => parseInt(hex.slice(i * 2, i * 2 + 2), 16));
}

/**
 * The Soundbox's own gatekeeper. It holds only the public key, checks the signature over the
 * exact bytes before parsing them, and never changes its memory: the caller records what it plays.
 */
export function verifyCommand(input: {
  payload: string;
  sig: string;
  publicKey: string;
  deviceId: string;
  now: number;
  playedIds: ReadonlySet<string>;
  announced: ReadonlySet<string>;
}): Verdict {
  const key = fromHex(input.publicKey);
  const sig = fromHex(input.sig);
  if (
    !key || key.length !== 32 || !sig || sig.length !== 64 ||
    !nacl.sign.detached.verify(new TextEncoder().encode(input.payload), sig, key)
  ) {
    return { ok: false, code: 'BAD_SIGNATURE' };
  }
  let c: Command;
  try {
    c = JSON.parse(input.payload) as Command;
  } catch {
    return { ok: false, code: 'MALFORMED' };
  }
  if (!c || (c.cmd !== 'CHIME' && c.cmd !== 'SIREN') || typeof c.jti !== 'string' || !c.jti) {
    return { ok: false, code: 'MALFORMED' };
  }
  if (c.device_id !== input.deviceId) return { ok: false, code: 'WRONG_DEVICE' };
  if (typeof c.exp !== 'number' || input.now > c.exp) return { ok: false, code: 'EXPIRED' };
  if (input.playedIds.has(c.jti)) return { ok: false, code: 'REPLAY' };
  if (c.cmd === 'CHIME') {
    if (!c.rrn || !Number.isInteger(c.amount_paise) || (c.amount_paise as number) <= 0) {
      return { ok: false, code: 'MALFORMED' };
    }
    if (input.announced.has(c.rrn)) return { ok: false, code: 'ALREADY_ANNOUNCED' };
  } else if (c.amount_paise !== undefined) {
    return { ok: false, code: 'MALFORMED' };
  }
  return { ok: true, command: c };
}
