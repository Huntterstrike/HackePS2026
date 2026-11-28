import { mockRequest } from './mock';

// En el navegador la API va por el proxy de Vite (/api); en la APK no hay proxy y hace falta la URL del
// backend (VITE_API_URL, p. ej. http://10.32.141.94:8000). El HTTP nativo de Capacitor evita CORS.
const API = (import.meta.env.VITE_API_URL ?? '') + '/api/v1';

// Técnico identificado y, si hay Auth0, la función que da su access token.
let technician = null;
let getToken = null;
export function setSession(value, tokenGetter) {
  technician = value;
  getToken = tokenGetter;
}

export async function request(path, options = {}) {
  const token = getToken ? await getToken() : null;
  if (import.meta.env.MODE === 'mock') return mockRequest(path, { ...options, technician, token });
  const { method = 'GET', body } = options;
  const multipart = body instanceof FormData;
  const headers = {};
  if (!multipart && body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = 'Bearer ' + token;
  // shortcut: el técnico también viaja en una cabecera sin firmar, porque el backend aún no valida el JWT; quitarla cuando lo haga.
  if (technician) headers['X-Technician-Id'] = technician.id;
  const response = await fetch(API + path, {
    method,
    headers,
    body: multipart || body === undefined ? body : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error?.message ?? 'Comprueba los datos y vuelve a intentarlo.');
    error.status = response.status;
    throw error;
  }
  return result;
}
