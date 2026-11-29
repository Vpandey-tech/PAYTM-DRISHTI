// Drives the real server and a real browser through every demo scenario.
// Usage: npm run build && npm run test:e2e   (set E2E_RUNS=10 to repeat)
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { chromium } from 'playwright';

const port = 20000 + Math.floor(Math.random() * 20000); // never collide with an open tab
const base = `http://127.0.0.1:${port}`;
const runs = Number(process.env.E2E_RUNS || 1);
const data = fs.mkdtempSync(path.join(os.tmpdir(), 'drishti-e2e-'));
const shots = path.resolve('screenshots');
fs.mkdirSync(shots, { recursive: true });

const server = spawn(process.platform === 'win32' ? 'py' : 'python3', ['-m', 'backend'], {
  env: {
    ...process.env, DRISHTI_PORT: String(port), DRISHTI_DATA_DIR: data, DRISHTI_BANK_TIMEOUT: '90', DRISHTI_OFFLINE_GRACE: '25',
    GEMINI_API_KEY: '', SARVAM_API_KEY: '', PYTHONDONTWRITEBYTECODE: '1',
  },
  stdio: ['ignore', 'inherit', 'inherit'],
});

let browser;
let page;
try {
  for (let i = 0; ; i++) {
    try { if ((await fetch(`${base}/api/state`)).ok) break; } catch { /* starting */ }
    assert.ok(i < 60, 'server did not start');
    await new Promise((r) => setTimeout(r, 250));
  }
  browser = await chromium.launch();
  page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  // Everything the shop hears must be Hindi or Marathi.
  const spoken = [];
  page.on('request', (r) => r.url().endsWith('/api/tts') && spoken.push(r.postDataJSON()));
  page.on('console', (m) => m.type() === 'error' && !m.text().includes('409') && errors.push(m.text()));
  await page.goto(base);
  await page.getByRole('button', { name: 'Soundbox on this laptop' }).click();

  const click = (name) => page.getByRole('button', { name }).first().click();
  const verdict = (code, timeout = 20000) => page.locator(`[data-testid=verdict][data-code="${code}"]`).waitFor({ timeout });
  const amount = (text) => page.locator('[data-testid=box-amount]', { hasText: text }).waitFor({ timeout: 20000 });
  const shot = (name) => page.screenshot({ path: path.join(shots, `${name}.png`) });
  const ask = async (text) => {
    await page.getByLabel('Ask Drishti').fill(text);
    await page.getByLabel('Send').click();
  };
  const state = async () => (await fetch(`${base}/api/state`)).json();

  for (let run = 1; run <= runs; run++) {
    const started = Date.now();
    await click('Reset');
    await page.waitForTimeout(900);
    await shot('0-idle');

    // 1. Stuck box: noticed, repaired and confirmed with nobody asking
    await click('Stuck');
    await click(/payment succeeds/);
    await verdict('ANNOUNCED');
    await amount('₹450');
    await page.getByTestId('timeline').getByText('Box reconnected after the reset').waitFor();
    await shot('1-self-healed');

    // 2. A customer claims a payment that was already announced
    await ask('450 aaya, box chup hai');
    await verdict('ALREADY');

    // 3. Fake QR: nothing arrives, the shopkeeper scans the sticker, confirms, siren
    await click(/to a fake QR sticker/);
    await page.getByTestId('customer-phone').getByText('stranger9981@ybl', { exact: false }).waitFor();
    await click('Sample: swapped sticker');
    const scanner = page.getByRole('dialog', { name: 'QR scanner' });
    await scanner.getByTestId('scan-vpa').getByText('stranger9981@ybl').waitFor();
    await scanner.getByText('Reported to the Paytm team', { exact: false }).waitFor();
    await page.getByTestId('ticket-FRAUD').waitFor();  // reported before any alarm
    await verdict('QR_MISMATCH');
    await shot('3-fake-qr-found');
    await scanner.getByRole('button', { name: 'हाँ, नकली है · अलार्म बजाओ' }).click();
    await scanner.getByRole('button', { name: 'बंद करें · Close' }).click();
    await verdict('SIREN_ON');
    await amount('नकली QR');
    await page.getByTestId('ticket-FRAUD').waitFor();
    await shot('4-siren');
    await click('Sample: my standee');
    await verdict('QR_OK');
    await page.getByRole('dialog', { name: 'QR scanner' }).getByText('यह QR आपका है').waitFor();
    await page.getByRole('dialog', { name: 'QR scanner' }).getByRole('button', { name: 'बंद करें · Close' }).click();

    // 4. Bank pending, then success without anyone asking
    await click(/stuck at bank/);
    await verdict('PENDING');
    await shot('2-bank-pending');
    await click('Bank succeeds');
    await verdict('ANNOUNCED');
    await amount('₹1,200');

    // 5. Dead box goes to a human, and recovers when power returns
    await click('Powered off');
    await page.waitForTimeout(3500);
    await click(/payment succeeds/);
    await verdict('BOX_OFF', 20000);  // money is safe; the shopkeeper checks the plug first
    await verdict('BOX_DEAD', 40000);
    await page.getByTestId('ticket-TECHNICIAN').first().waitFor();
    await shot('5-technician');
    await click('Working');
    await verdict('ANNOUNCED');

    // 6. Two identical amounts: Drishti asks, the shopkeeper answers
    await click(/payment succeeds/);
    await page.waitForTimeout(1500);
    await ask('450 aaye');
    await verdict('WHICH_ONE');
    await page.locator('[data-testid=verdict] button.font-mono').first().click();
    await page.locator('[data-testid=verdict]:not([data-code="WHICH_ONE"])').waitFor();

    // 7. The reply language follows the shopkeeper, and the old unannounced payment is never "new"
    await ask('777 रुपये आले, बॉक्स बोलला नाही');
    await verdict('STALE');
    await page.getByTestId('spoken').getByText('नवीन पेमेंट आले नाही', { exact: false }).waitFor();
    await shot('6-marathi');
    await ask('777 रुपये आए हैं');
    await page.getByTestId('spoken').getByText('नया पेमेंट नहीं आया', { exact: false }).waitFor();

    // 8. Hostile commands are all refused
    await page.waitForTimeout(800);
    await click('Try to cheat the Soundbox');
    await page.getByTestId('attacks').getByText('Last real payment replayed').waitFor();
    assert.equal(await page.getByTestId('attacks').getByText('ACCEPTED').count(), 0);
    assert.equal(await page.getByTestId('attacks').getByText('Blocked').count(), 5);
    await shot('7-attacks-blocked');

    // 9. Third silent box this week: Drishti asks once, sends nothing without a yes, then checks Paytm's fix
    const before = spoken.length;
    await click('Stuck');
    await click(/payment succeeds/);
    await page.getByTestId('care-ask').waitFor({ timeout: 40000 });
    assert.equal((await state()).tickets.filter((t) => t.type === 'COMPLAINT').length, 0, 'sent without consent');
    await page.waitForTimeout(3000);
    const questions = spoken.slice(before).filter((s) => s.text.includes('शिकायत भेज दूँ'));
    assert.equal(questions.length, 1, 'the question must be spoken exactly once');
    await shot('8-care-question');
    await page.getByTestId('care-ask').getByRole('button', { name: /Send/ }).click();
    await page.getByTestId('ticket-COMPLAINT').getByText('Likely cause', { exact: false }).waitFor();
    await page.locator('[data-testid=care-update][data-code="FILED"]').waitFor();
    await shot('9-complaint-filed');
    await page.getByTestId('ticket-COMPLAINT').getByRole('button', { name: 'Mark fixed' }).click();
    await page.locator('[data-testid=care-update][data-code="VERIFYING"]').waitFor();
    await page.getByTestId('care-bar').getByText('checking fix', { exact: false }).waitFor();

    const end = await state();
    assert.equal(end.stats.false, 0);
    assert.equal(end.stats.audit_ok, true);
    assert.equal(end.stats.announced, 5, 'each settled payment announced exactly once');
    console.log(`run ${run}/${runs} passed in ${((Date.now() - started) / 1000).toFixed(1)}s`);
  }

  // The phone takes over as the Soundbox; the laptop must neither steal it back nor play the payment too
  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const phone = await mobile.newPage();
  phone.on('pageerror', (e) => errors.push(String(e)));
  phone.on('request', (r) => r.url().endsWith('/api/tts') && spoken.push(r.postDataJSON()));
  await click('Reset');
  await phone.goto(`${base}/?view=phone`);
  await phone.getByRole('button', { name: 'साउंडबॉक्स चालू करें' }).click();
  await page.getByText('The Soundbox is now on another screen.').waitFor({ timeout: 8000 });
  await click('Stuck');
  await click(/payment succeeds/);
  await phone.locator('[data-testid=box-amount]', { hasText: '₹450' }).waitFor({ timeout: 20000 });
  await phone.locator('[data-testid=verdict][data-code="ANNOUNCED"]').waitFor({ timeout: 20000 });
  assert.equal(await page.locator('[data-testid=box-amount]').count(), 0, 'laptop box must stay quiet');
  await phone.screenshot({ path: path.join(shots, 'phone-announced.png') });
  await page.getByRole('button', { name: 'Phone', exact: true }).click();
  await page.getByRole('button', { name: 'Done' }).click();
  await click('Try to cheat the Soundbox');
  await page.getByTestId('attacks').getByText('Last real payment replayed').waitFor({ timeout: 15000 });
  assert.equal(await page.getByTestId('attacks').getByText('ACCEPTED').count(), 0);
  const overflowPhone = await phone.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  assert.ok(overflowPhone <= 0, 'phone view scrolls sideways');
  await mobile.close();

  assert.ok(spoken.length > 5, 'verdicts were spoken');
  for (const line of spoken) {
    assert.ok(['hi', 'mr'].includes(line.lang), `spoken in ${line.lang}`);
    assert.ok(!/[A-Za-z@*₹]/.test(line.text), `not pure Hindi or Marathi: ${line.text}`);
  }

  // Layout: no sideways scrolling at laptop, projector and phone widths
  for (const size of [{ width: 1920, height: 1080 }, { width: 1280, height: 720 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(size);
    await page.waitForTimeout(400);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(overflow <= 0, `horizontal overflow at ${size.width}px: ${overflow}`);
    await shot(`size-${size.width}`);
  }
  assert.deepEqual(errors, []);
  console.log('E2E PASSED');
} catch (error) {
  // Leave enough evidence to explain a failure.
  await page?.screenshot({ path: path.join(shots, 'failure.png') }).catch(() => {});
  const last = await fetch(`${base}/api/state`).then((r) => r.json()).catch(() => null);
  console.log('BOX SCREEN:', await page?.getByTestId('soundbox').innerText().catch(() => '?'));
  console.log('CASES:', JSON.stringify(last?.cases.slice(0, 3).map((c) => ({ code: c.code, amt: c.data.amt, steps: c.steps.map((x) => `${x.code === "REJECTED" ? x.text : x.code}@${x.ts.toFixed(1)}`) }))));
  throw error;
} finally {
  await browser?.close();
  server.kill();
}
