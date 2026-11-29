import { mockRequest } from './mock';

// En el navegador la API va por el proxy de Vite (/api); en la APK no hay proxy y hace falta la URL del
// backend (VITE_API_URL, p. ej. http://10.32.141.94:8000). El HTTP nativo de Capacitor evita CORS.
const API = (import.meta.env.VITE_API_URL ?? '') + '/api/v1';
// URL absoluta de una ruta de la API, para enlaces que abre el navegador (p. ej. el PDF del informe).
export const apiUrl = (path) => API + path;

// Técnico identificado y, si hay Auth0, la función que da su access token.
let technician = null;
let getToken = null;
export function setSession(value, tokenGetter) {
  technician = value;
  getToken = tokenGetter;
}

// Centro elegido en este dispositivo; manda la cuenta de Auth0 si está vinculada a un centro (backend/app/workshops.py).
const WORKSHOP_KEY = 'workshop';
export function deviceWorkshop() {
  try { return localStorage.getItem(WORKSHOP_KEY); } catch { return null; }
}
export function setDeviceWorkshop(id) {
  try { localStorage.setItem(WORKSHOP_KEY, id); } catch {}
}

export async function request(path, options = {}) {
  const token = getToken ? await getToken() : null;
  if (import.meta.env.MODE === 'mock') return mockRequest(path, { ...options, technician, token, workshop: deviceWorkshop() });
  const { method = 'GET', body } = options;
  const multipart = body instanceof FormData;
  const headers = {};
  if (!multipart && body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = 'Bearer ' + token;
  // El identificador del técnico conserva la selección por NFC o PIN dentro de la sesión.
  if (technician) headers['X-Technician-Id'] = technician.id;
  if (deviceWorkshop()) headers['X-Workshop-Id'] = deviceWorkshop();
  const response = await fetch(API + path, {
    method,
    headers,
    body: multipart || body === undefined ? body : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error?.message ?? 'Comprueba los datos y vuelve a intentarlo.');
    error.status = response.status;
    error.code = result.error?.code;
    throw error;
  }
  return result;
}
export async function uploadWalkaround(base, file) {
  const contentType = file.type.split(';')[0] || 'video/mp4';
  const { video_id: videoId, upload_url: uploadUrl } = await request(base + '/video/upload', {
    method: 'POST', body: { content_type: contentType, size: file.size },
  });
  const uploadBody = new FormData();
  uploadBody.set('file', file);
  // Supabase permite CORS también desde el WebView de Android. La subida directa
  // evita serializar el vídeo a Base64 a través del puente de Capacitor.
  const options = { method: 'PUT', body: uploadBody };
  const response = window.CapacitorWebFetch
    ? await window.CapacitorWebFetch(uploadUrl, options)
    : await fetch(uploadUrl, options);
  if (!response.ok) throw Object.assign(new Error('Video upload failed'), { code: 'video_upload' });
  return request(base + '/video/' + encodeURIComponent(videoId) + '/complete', { method: 'POST' });
}
