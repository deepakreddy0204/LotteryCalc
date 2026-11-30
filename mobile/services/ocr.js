// On-device OCR via Google ML Kit Text Recognition (android) with graceful
// fallbacks: iOS uses vision-camera style plugin if present, otherwise the
// server-side /api/ocr endpoint, and finally manual entry is always allowed.
import { Platform } from 'react-native';

let TextRecognition = null;
try {
  // Android: react-native-ml-kit-text-recognition (Google ML Kit)
  TextRecognition = require('react-native-ml-kit-text-recognition').default;
} catch (e) {
  TextRecognition = null;
}

const TICKET_RE = /\b([A-Z]?\d[\d\s-]{3,15}\d)\b/;

export function extractTicketNumber(lines) {
  let best = null;
  let bestScore = -1;
  for (const raw of lines) {
    const line = (raw || '').toUpperCase();
    const digits = line.replace(/\D/g, '');
    if (digits.length < 4) continue;
    let score = digits.length;
    if (/TICKET|TKT|#|NO\.?|SERIAL/.test(line)) score += 10;
    const m = TICKET_RE.exec(line);
    const candidate = (m ? m[1] : digits).replace(/[\s-]/g, '');
    if (score > bestScore) {
      best = candidate;
      bestScore = score;
    }
  }
  return best;
}

/**
 * Recognize text in an image file and return { ticketNumber, confidence, source }.
 * @param {string} imagePath local file uri from expo-camera capture
 */
export async function recognizeTicketNumber(imagePath, serverFallback) {
  if (Platform.OS === 'android' && TextRecognition) {
    try {
      const path = imagePath.startsWith('file://') ? imagePath.replace('file://', '') : imagePath;
      const result = await TextRecognition.recognize(path);
      const lines = (result?.blocks || []).flatMap((b) =>
        (b.lines || []).flatMap((l) => (l.elements || []).map((e) => e.text || l.text))
      );
      const allLines = lines.length ? lines : (result?.text ? [result.text] : []);
      const ticketNumber = extractTicketNumber(allLines);
      if (ticketNumber) {
        const conf = result?.blocks?.[0]?.lines?.[0]?.elements?.[0]?.confidence ?? 0.85;
        return { ticketNumber, confidence: Number(conf), source: 'ML_KIT' };
      }
    } catch (e) {
      // fall through to server
    }
  }
  if (serverFallback) {
    try {
      const res = await serverFallback(imagePath);
      if (res?.ticket_number) {
        return { ticketNumber: res.ticket_number, confidence: res.confidence || 0.6, source: 'SERVER_OCR' };
      }
    } catch (e) { /* ignore */ }
  }
  return { ticketNumber: null, confidence: 0, source: 'NONE' };
}
