// Print / export service: PDF download, native print dialog, share to
// Bluetooth/Wi-Fi printers via the OS print sheet.
import * as Print from 'expo-print';
import * as Sharing from 'expo-sharing';
import { Platform } from 'react-native';
import { API_BASE, api } from './api';

async function fetchPdfBlob(url, params) {
  const res = await api.get(url, { params, responseType: 'arraybuffer' });
  return res.data; // ArrayBuffer of PDF bytes
}

function arrayBufferToBase64(buffer) {
  let binary = '';
  const bytes = new Uint8Array(buffer);
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

/**
 * Fetch a report PDF from the backend and open it in the native print dialog
 * (supports AirPrint on iOS and Wi-Fi/Bluetooth printers via Android's
 * Print Service framework — including most portable thermal printers).
 */
export async function printReport(kind, params) {
  const blob = await fetchPdfBlob(`/api/reports/${kind}`, params);
  const base64 = arrayBufferToBase64(blob);
  const { uri } = await Print.printToFileAsync({ base64 });
  if (Platform.OS === 'ios') {
    await Print.printAsync({ uri });           // iOS system print dialog
  } else {
    // Android: launch the system print dialog through expo-print
    await Print.printAsync({ html: null, uri });
  }
  return uri;
}

/** Download / save-as: lets the user store the PDF or Excel file locally or send it to another app. */
export async function downloadReport(kind, params, ext = 'pdf') {
  const url = `/api/reports/${kind}`;
  const blob = ext === 'pdf'
    ? await fetchPdfBlob(url, { ...params, fmt: 'pdf' })
    : await fetchPdfBlob(url, { ...params, fmt: 'xlsx' });
  const base64 = arrayBufferToBase64(blob);
  const fileName = `lottery_${kind}_${Date.now()}.${ext}`;
  const path = `${await Print.printToFileAsync({ base64 }).then((r) => r.uri.replace(/\/[^/]+$/, ''))}/${fileName}`;
  const FileSystem = require('expo-file-system');
  await FileSystem.writeAsStringAsync(path, base64, { encoding: FileSystem.EncodingType.Base64 });
  if (await Sharing.isAvailableAsync()) {
    await Sharing.shareAsync(path, {
      mimeType: ext === 'pdf' ? 'application/pdf'
        : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      dialogTitle: `Save ${fileName}`,
    });
  }
  return path;
}

export const reportApiUrl = (kind, params) => {
  const qs = Object.entries(params).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&');
  return `${API_BASE}/api/reports/${kind}?${qs}`;
};
