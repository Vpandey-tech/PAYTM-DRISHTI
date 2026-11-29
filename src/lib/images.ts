import jsQR from 'jsqr';
import { post } from './api';

export function findQr(source: CanvasImageSource, width: number, height: number, limit: number): string | null {
  const scale = Math.min(1, limit / Math.max(width, height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!;
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
  return jsQR(pixels.data, pixels.width, pixels.height)?.data ?? null;
}

async function load(blob: Blob) {
  return createImageBitmap(blob).catch(() => {
    throw new Error('That file is not a readable image');
  });
}

const dataUrl = (blob: Blob) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('Could not read the file'));
    reader.readAsDataURL(blob);
  });

/** Large camera photos are shrunk before they are sent to be read. */
async function shrink(bitmap: ImageBitmap): Promise<Blob> {
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext('2d')!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('Could not process the photo'))), 'image/jpeg', 0.9),
  );
}

/** A photo with a QR code is checked as a standee; anything else is treated as a customer receipt. */
export async function sendImage(blob: Blob) {
  const bitmap = await load(blob);
  for (const limit of [1600, 800, 480]) {
    const qr = findQr(bitmap, bitmap.width, bitmap.height, limit);
    if (qr) return post('/api/scan', { qr });
  }
  return post('/api/receipt', { image_base64: await dataUrl(await shrink(bitmap)), mime: 'image/jpeg' });
}

export async function scanSample(name: 'valid_standee' | 'fake_sticker') {
  const bitmap = await load(await fetch(`/samples/${name}.png`).then((r) => r.blob()));
  return post('/api/scan', { qr: findQr(bitmap, bitmap.width, bitmap.height, 1600) ?? '' });
}
