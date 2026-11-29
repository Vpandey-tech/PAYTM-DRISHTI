/** The shop hears only Hindi or Marathi. There is deliberately no English voice anywhere. */
export type Lang = 'hi' | 'mr';

let context: AudioContext | null = null;
let quietAt = 0;
let working = false;
let stopCurrent: (() => void) | null = null;
// Payment announcements and alarms always go before Drishti's own sentences.
const urgent: (() => Promise<void>)[] = [];
const talk: (() => Promise<void>)[] = [];

export function unlockAudio(): void {
  context ??= new AudioContext();
  void context.resume().catch(() => {});
  if ('speechSynthesis' in window) speechSynthesis.getVoices();
}

/** True while the speaker is talking (and briefly after), so the microphone does not hear itself. */
export const isSpeaking = (): boolean => working || Date.now() < quietAt;

function tones(notes: number[], gap: number, type: OscillatorType): Promise<void> {
  if (!context) return Promise.resolve();
  const start = context.currentTime;
  notes.forEach((frequency, i) => {
    const osc = context!.createOscillator();
    const gain = context!.createGain();
    const at = start + i * gap;
    osc.type = type;
    osc.frequency.value = frequency;
    gain.gain.setValueAtTime(0.001, at);
    gain.gain.exponentialRampToValueAtTime(0.3, at + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.001, at + gap + 0.15);
    osc.connect(gain).connect(context!.destination);
    osc.start(at);
    osc.stop(at + gap + 0.16);
  });
  return new Promise((done) => setTimeout(done, (notes.length * gap + 0.2) * 1000));
}

/** Offline backup. It speaks only if the device has a Hindi or Marathi voice; otherwise it stays silent. */
function browserVoice(text: string, lang: Lang): Promise<void> {
  if (!('speechSynthesis' in window)) return Promise.resolve();
  const voices = speechSynthesis.getVoices();
  const chosen =
    voices.find((v) => v.lang.toLowerCase().startsWith(lang)) ?? voices.find((v) => v.lang.toLowerCase().startsWith('hi'));
  if (!chosen) return Promise.resolve();
  return new Promise((done) => {
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.voice = chosen;
    utterance.lang = chosen.lang;
    const timer = setTimeout(done, 9000);
    utterance.onend = utterance.onerror = () => {
      clearTimeout(timer);
      done();
    };
    stopCurrent = () => speechSynthesis.cancel();
    speechSynthesis.speak(utterance);
  });
}

async function voice(text: string, lang: Lang, interrupted: () => boolean = () => false): Promise<void> {
  try {
    const reply = await fetch('/api/tts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, lang }),
      signal: AbortSignal.timeout(9000),
    });
    if (reply.status === 200 && context) {
      const buffer = await context.decodeAudioData(await reply.arrayBuffer());
      if (interrupted()) return;
      await new Promise<void>((done) => {
        const source = context!.createBufferSource();
        source.buffer = buffer;
        source.connect(context!.destination);
        source.onended = () => done();
        stopCurrent = () => source.stop();
        source.start();
        setTimeout(done, buffer.duration * 1000 + 500);
      });
      return;
    }
  } catch {
    // fall back to a voice built into the device
  }
  if (!interrupted()) await browserVoice(text, lang);
}

/** Sounds play one at a time so nothing talks over anything else. */
async function run(): Promise<void> {
  if (working) return;
  working = true;
  while (urgent.length || talk.length) {
    announcing = urgent.length > 0;
    const job = (announcing ? urgent : talk).shift()!;
    await job().catch(() => {});
    stopCurrent = null;
  }
  announcing = false;
  working = false;
  quietAt = Date.now() + 500;
}

let interruptions = 0;
let announcing = false;

function cutOffTalk(): void {
  interruptions += 1;
  talk.length = 0;
  stopCurrent?.();
}

export function silence(): void {
  urgent.length = 0;
  cutOffTalk();
}

/** Worded like a payment speaker: the amount and nothing else. */
export function announcement(paise: number, lang: Lang): string {
  const rupees = Math.floor(paise / 100);
  const rest = paise % 100;
  const money = `${rupees} रुपये${rest ? ` ${rest} पैसे` : ''}`;
  return lang === 'mr' ? `पेटीएम वर ${money} प्राप्त झाले` : `पेटीएम पर ${money} प्राप्त हुए`;
}

const WARNING: Record<Lang, string> = {
  hi: 'सावधान! नकली क्यू आर।',
  mr: 'सावधान! बनावट क्यू आर.',
};

function alert(sound: () => Promise<void>, words: string, lang: Lang): void {
  if (!announcing) cutOffTalk(); // interrupt Drishti, never another announcement
  urgent.push(sound, () => voice(words, lang));
  void run();
}

export function playChime(paise: number, lang: Lang): void {
  alert(() => tones([523, 659, 784, 1047], 0.09, 'sine'), announcement(paise, lang), lang);
}

export function playSiren(lang: Lang): void {
  alert(() => tones([880, 620, 880, 620, 880, 620], 0.18, 'sawtooth'), WARNING[lang], lang);
}

export function say(text: string, lang: Lang): void {
  if (announcing) talk.length = 0;
  else cutOffTalk(); // a newer answer replaces an older one
  const mine = interruptions;
  talk.push(() => voice(text, lang, () => mine !== interruptions));
  void run();
}
