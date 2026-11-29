import { useCallback, useEffect, useRef, useState } from 'react';
import { post, type Act } from './api';
import { isSpeaking, unlockAudio } from './audio';

export type VoiceStatus = 'idle' | 'listening' | 'thinking';

const dataUrl = (blob: Blob) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('Could not read the recording'));
    reader.readAsDataURL(blob);
  });

/** Every browser records a different format; 16 kHz mono WAV is understood everywhere. */
async function toWav(recording: Blob): Promise<Blob> {
  const decoder = new AudioContext();
  try {
    const audio = await decoder.decodeAudioData(await recording.arrayBuffer());
    const offline = new OfflineAudioContext(1, Math.max(1, Math.ceil(audio.duration * 16000)), 16000);
    const source = offline.createBufferSource();
    source.buffer = audio;
    source.connect(offline.destination);
    source.start();
    const samples = (await offline.startRendering()).getChannelData(0);
    const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
    const text = (at: number, value: string) => [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
    text(0, 'RIFF');
    view.setUint32(4, 36 + samples.length * 2, true);
    text(8, 'WAVEfmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, 16000, true);
    view.setUint32(28, 32000, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    text(36, 'data');
    view.setUint32(40, samples.length * 2, true);
    samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 0x7fff, true));
    return new Blob([view.buffer], { type: 'audio/wav' });
  } finally {
    void decoder.close();
  }
}

/** Record one sentence: it ends by itself after a pause. Returns null if nobody spoke. */
async function recordSentence(
  stream: MediaStream,
  context: AudioContext,
  control: { stop: boolean },
  patienceMs: number,
): Promise<{ blob: Blob; heardSpeaker: boolean } | null> {
  const source = context.createMediaStreamSource(stream);
  const analyser = context.createAnalyser();
  analyser.fftSize = 1024;
  source.connect(analyser);
  const recorder = new MediaRecorder(stream);
  const chunks: Blob[] = [];
  recorder.ondataavailable = (e) => chunks.push(e.data);
  recorder.start();

  const wave = new Float32Array(analyser.fftSize);
  const started = performance.now();
  let lastLoud = started;
  let loudRun = 0;
  let spoke = false;
  let heardSpeaker = false;
  let floor = 0.008;
  await new Promise<void>((done) => {
    const timer = window.setInterval(() => {
      analyser.getFloatTimeDomainData(wave);
      const level = Math.sqrt(wave.reduce((sum, v) => sum + v * v, 0) / wave.length);
      const now = performance.now();
      heardSpeaker ||= isSpeaking();
      if (level > Math.max(0.018, floor * 3)) {
        loudRun += 1;
        lastLoud = now;
        spoke ||= loudRun >= 2;
      } else {
        loudRun = 0;
        floor = floor * 0.95 + level * 0.05; // follows the background noise of the shop
      }
      if (control.stop || (spoke && now - lastLoud > 1100) || now - started > 15000 || (!spoke && now - started > patienceMs)) {
        window.clearInterval(timer);
        done();
      }
    }, 80);
  });
  await new Promise((resolve) => {
    recorder.onstop = resolve;
    recorder.stop();
  });
  source.disconnect();
  if (!spoke && !control.stop) return null;
  return { blob: new Blob(chunks, { type: recorder.mimeType }), heardSpeaker };
}

/** Tap to speak once, or switch on hands-free to keep listening to the counter. */
export function useVoice(act: Act) {
  const [status, setStatus] = useState<VoiceStatus>('idle');
  const [heard, setHeard] = useState('');
  const [handsFree, setHandsFree] = useState(false);
  const control = useRef({ stop: false });
  const context = useRef<AudioContext | null>(null);

  const microphone = useCallback(async () => {
    context.current ??= new AudioContext();
    await context.current.resume();
    return navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  }, []);

  const send = useCallback(
    (recording: Blob, continuous: boolean) =>
      act(async () => {
        const wav = await toWav(recording);
        const result = await post<{ transcript: string | null; ignored: boolean }>('/api/voice', {
          audio_base64: await dataUrl(wav),
          mime: 'audio/wav',
          hands_free: continuous,
        });
        if (result.transcript && !result.ignored) setHeard(`सुना: “${result.transcript}”`);
        else if (!continuous) setHeard('सुनाई नहीं दिया। दोबारा बोलिए।');
      }),
    [act],
  );

  const tap = useCallback(async () => {
    unlockAudio();
    if (status === 'listening') {
      control.current.stop = true;
      return;
    }
    if (status !== 'idle' || handsFree) return;
    let stream: MediaStream | null = null;
    try {
      stream = await microphone();
      control.current = { stop: false };
      setStatus('listening');
      setHeard('बोलिए…');
      const result = await recordSentence(stream, context.current!, control.current, 7000);
      setStatus('thinking');
      if (result) await send(result.blob, false);
      else setHeard('कुछ सुनाई नहीं दिया।');
    } catch {
      setHeard('Microphone is not available. Please type instead.');
    } finally {
      stream?.getTracks().forEach((t) => t.stop());
      setStatus('idle');
    }
  }, [status, handsFree, microphone, send]);

  useEffect(() => {
    if (!handsFree) return;
    const mine = { stop: false };
    let alive = true;
    let stream: MediaStream | null = null;
    void (async () => {
      try {
        stream = await microphone();
        while (alive) {
          if (isSpeaking()) {
            await new Promise((r) => setTimeout(r, 200));
            continue;
          }
          setStatus('listening');
          const result = await recordSentence(stream, context.current!, mine, 8000);
          // Anything recorded while the speaker was talking is thrown away, so it never answers itself.
          if (alive && result && !result.heardSpeaker && !mine.stop) {
            setStatus('thinking');
            await send(result.blob, true);
          }
        }
      } catch {
        setHeard('Microphone is not available.');
        setHandsFree(false);
      } finally {
        stream?.getTracks().forEach((t) => t.stop());
        setStatus('idle');
      }
    })();
    return () => {
      alive = false;
      mine.stop = true;
    };
  }, [handsFree, microphone, send]);

  return { status, heard, handsFree, setHandsFree, tap };
}
