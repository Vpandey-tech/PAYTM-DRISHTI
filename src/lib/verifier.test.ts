import assert from 'node:assert/strict';
import test from 'node:test';
import nacl from 'tweetnacl';
import { verifyCommand } from './verifier';

const keys = nacl.sign.keyPair();
const hex = (b: Uint8Array) => Buffer.from(b).toString('hex');
const base = { cmd: 'CHIME', device_id: 'SB_1', jti: 'j1', iat: 100, exp: 160, rrn: '123456789012', amount_paise: 45000 };

function check(body: object | string, over: Partial<Parameters<typeof verifyCommand>[0]> = {}, signer = keys) {
  const payload = typeof body === 'string' ? body : JSON.stringify(body);
  return verifyCommand({
    payload,
    sig: hex(nacl.sign.detached(new TextEncoder().encode(payload), signer.secretKey)),
    publicKey: hex(keys.publicKey),
    deviceId: 'SB_1',
    now: 120,
    playedIds: new Set(),
    announced: new Set(),
    ...over,
  });
}
const code = (v: ReturnType<typeof verifyCommand>) => (v.ok ? 'OK' : v.code);

test('accepts a genuine command', () => assert.equal(code(check(base)), 'OK'));
test('rejects a foreign signature', () => assert.equal(code(check(base, {}, nacl.sign.keyPair())), 'BAD_SIGNATURE'));
test('rejects edited bytes', () => {
  const good = JSON.stringify(base);
  const sig = hex(nacl.sign.detached(new TextEncoder().encode(good), keys.secretKey));
  assert.equal(code(check(good.replace('45000', '4500000'), { sig })), 'BAD_SIGNATURE');
});
test('rejects junk signatures', () => {
  for (const sig of ['', 'zz', 'ab']) assert.equal(code(check(base, { sig })), 'BAD_SIGNATURE');
});
test('rejects another device', () => assert.equal(code(check({ ...base, device_id: 'SB_2' })), 'WRONG_DEVICE'));
test('rejects an expired command', () => assert.equal(code(check(base, { now: 161 })), 'EXPIRED'));
test('rejects a replay', () => assert.equal(code(check(base, { playedIds: new Set(['j1']) })), 'REPLAY'));
test('never announces one payment twice', () =>
  assert.equal(code(check({ ...base, jti: 'j2' }, { announced: new Set([base.rrn]) })), 'ALREADY_ANNOUNCED'));
test('rejects bad amounts', () => {
  for (const amount_paise of [0, -1, 4.5, '45000', undefined]) {
    assert.equal(code(check({ ...base, amount_paise })), 'MALFORMED');
  }
});
test('a siren cannot carry money and unknown commands fail', () => {
  assert.equal(code(check({ ...base, cmd: 'SIREN' })), 'MALFORMED');
  assert.equal(code(check({ ...base, cmd: 'REFUND' })), 'MALFORMED');
  assert.equal(code(check('not json')), 'MALFORMED');
});
