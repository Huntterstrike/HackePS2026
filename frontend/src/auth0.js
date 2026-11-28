import { App } from '@capacitor/app';
import { Browser } from '@capacitor/browser';
import { Capacitor } from '@capacitor/core';

// Auth0 en el navegador: redirección normal. En la APK, el login se abre en el navegador del sistema
// y vuelve a la app por el enlace es.rodi.vision://… (intent-filter en AndroidManifest.xml).
export const NATIVE = Capacitor.isNativePlatform();
const domain = import.meta.env.VITE_AUTH0_DOMAIN;
const CALLBACK = `es.rodi.vision://${domain}/capacitor/es.rodi.vision/callback`;

export const redirectUri = NATIVE ? CALLBACK : window.location.origin;
const browser = NATIVE ? { openUrl: (url) => Browser.open({ url, windowName: '_self' }) } : {};

export const login = (auth) => auth.loginWithRedirect(browser);
// Abre Auth0 directamente en el formulario de registro (la conexión tiene que admitir altas).
export const signup = (auth) => auth.loginWithRedirect({ ...browser, authorizationParams: { screen_hint: 'signup' } });
export const logout = (auth) => auth.logout({ logoutParams: { returnTo: redirectUri }, ...browser });

// En la APK, recoge la vuelta del login/logout y cierra el navegador del sistema.
export function listenForCallback(auth) {
  if (!NATIVE) return () => {};
  const listener = App.addListener('appUrlOpen', async ({ url }) => {
    if (!url.startsWith(CALLBACK)) return;
    if (url.includes('state=') && (url.includes('code=') || url.includes('error='))) await auth.handleRedirectCallback(url);
    await Browser.close();
  });
  return () => listener.then((handle) => handle.remove());
}
