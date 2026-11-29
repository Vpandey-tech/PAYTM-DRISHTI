import { post, type Act, type Case, type VerdictKind } from './lib/api';
import type { Lang } from './lib/audio';

export const TONE: Record<VerdictKind, { box: string; band: string }> = {
  GIVE: { box: 'border-emerald-300 bg-emerald-50', band: 'bg-emerald-600' },
  WAIT: { box: 'border-amber-300 bg-amber-50', band: 'bg-amber-500' },
  HOLD: { box: 'border-red-300 bg-red-50', band: 'bg-red-600' },
  CHECK: { box: 'border-orange-300 bg-orange-50', band: 'bg-orange-600' },
  HUMAN: { box: 'border-violet-300 bg-violet-50', band: 'bg-violet-600' },
  ASK: { box: 'border-sky-300 bg-sky-50', band: 'bg-sky-600' },
  INFO: { box: 'border-emerald-300 bg-emerald-50', band: 'bg-emerald-600' },
};

type Label = Record<Lang | 'en', string>;
const LABELS: Record<VerdictKind | 'BOX_DEAD' | 'BOX_OFF' | 'BANK' | 'BATCH' | 'TECH' | 'QR', Label> = {
  GIVE: { hi: 'सामान दीजिए', mr: 'माल द्या', en: 'GIVE THE GOODS' },
  WAIT: { hi: 'रुकिए', mr: 'थांबा', en: 'WAIT' },
  HOLD: { hi: 'पेमेंट नहीं आया', mr: 'पेमेंट आले नाही', en: 'DO NOT GIVE' },
  CHECK: { hi: 'ग्राहक जाँचिए', mr: 'ग्राहक तपासा', en: 'CHECK CUSTOMER' },
  HUMAN: { hi: 'मदद आ रही है', mr: 'मदत येत आहे', en: 'HUMAN NEEDED' },
  ASK: { hi: 'एक सवाल', mr: 'एक प्रश्न', en: 'ONE QUESTION' },
  INFO: { hi: 'सब ठीक', mr: 'सर्व ठीक', en: 'ALL GOOD' },
  BOX_DEAD: { hi: 'सामान दीजिए · बॉक्स खराब', mr: 'माल द्या · बॉक्स बंद', en: 'GIVE · BOX NEEDS HELP' },
  QR: { hi: 'यह QR बंद करें', mr: 'हा QR बंद करा', en: 'STOP THIS QR' },
  BOX_OFF: { hi: 'सामान दीजिए · बॉक्स बंद', mr: 'माल द्या · बॉक्स बंद', en: 'GIVE · BOX IS OFF' },
  BANK: { hi: 'अपने बैंक से बात करें', mr: 'तुमच्या बँकेशी बोला', en: 'TALK TO YOUR BANK' },
  BATCH: { hi: 'बैंक रिपोर्ट भेजी', mr: 'बँक रिपोर्ट पाठवली', en: 'BANK REPORT SENT' },
  TECH: { hi: 'तकनीशियन आ रहा है', mr: 'तंत्रज्ञ येत आहे', en: 'TECHNICIAN ON THE WAY' },
};

function labelFor(c: Case): Label {
  if (c.code === 'BOX_DEAD') return LABELS.BOX_DEAD;
  if (c.code === 'BOX_OFF') return LABELS.BOX_OFF;
  if (c.code === 'BANK_STUCK') return LABELS.BANK;
  if (c.code === 'BANK_BATCH') return LABELS.BATCH;
  if (c.code === 'TECH_SENT') return LABELS.TECH;
  if (c.code === 'QR_MISMATCH' || c.code.startsWith('SIREN')) return LABELS.QR;
  return LABELS[c.verdict];
}

export function CaseCard({ c, lang, act, onScan }: { c: Case; lang: Lang; act: Act; onScan: () => void }) {
  const label = labelFor(c);
  return (
    <div data-testid="verdict" data-verdict={c.verdict} data-code={c.code} className={`shrink-0 overflow-hidden rounded-2xl border ${TONE[c.verdict].box}`}>
      <p role="status" className={`flex flex-wrap items-baseline justify-between gap-x-3 px-5 py-2 font-display font-extrabold text-white ${TONE[c.verdict].band}`}>
        <span className="text-2xl">{label[lang]}</span>
        <span className="text-xs tracking-wide opacity-80">{label.en}</span>
      </p>
      <div className="space-y-1.5 px-5 py-3">
        <p data-testid="spoken" className="text-xl font-semibold leading-snug">{c.message}</p>
        <p className="text-sm text-slate-500">{c.message_en}</p>
        <div className="flex flex-wrap gap-2 pt-1">
          {c.data.options?.map((o) => (
            <button key={o.last4} type="button" className="btn-quiet option font-mono" onClick={() => act(() => post('/api/ask', { text: o.last4 }))}>
              …{o.last4} · {o.payer} · {o.time}
            </button>
          ))}
          {c.data.can_confirm && c.state === 'CONFIRM' && (
            <button type="button" className="btn !bg-red-600" onClick={() => act(() => post('/api/scan/confirm', { scan_id: c.data.scan_id }))}>
              हाँ, नकली है · अलार्म बजाओ
            </button>
          )}
          {c.data.suggest_scan && (
            <button type="button" className="btn" onClick={onScan}>QR स्टैंडी जाँचें · Check my QR</button>
          )}
          {c.data.can_report && (
            <button type="button" className="btn-quiet" onClick={() => act(() => post('/api/speaker-report', { rrn: c.data.rrn }))}>
              वही ग्राहक है, आवाज़ नहीं सुनी
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
