import { useEffect, useState, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import { Auth0Provider, useAuth0 } from '@auth0/auth0-react';
import { setSession } from './api';
import { App as NativeApp } from '@capacitor/app';
import { NATIVE, listenForCallback, redirectUri } from './auth0';
import { LangContext, initialLang } from './i18n';
import Shell from './components/common/Shell';
import Home from './pages/Home';
import Inspection, { forgetInspection, savedInspection } from './pages/Inspection';
import Login from './pages/Login';
import Report from './pages/Report';
import './styles/theme.css';
import './styles/base.css';
import './styles/components.css';

// Auth0 se activa solo si el .env de la raíz tiene sus variables (ver .env.example).
const { VITE_AUTH0_DOMAIN: domain, VITE_AUTH0_CLIENT_ID: clientId, VITE_AUTH0_AUDIENCE: audience } = import.meta.env;
// Auth0 exige HTTPS (o localhost): sin origen seguro la app arranca solo con NFC/PIN en vez de quedarse en blanco.
const AUTH0 = Boolean(domain && clientId) && window.isSecureContext;

function save(key, value) {
  try { localStorage.setItem(key, value); } catch {}
}

// El técnico dura lo que la pestaña: al cerrarla hay que volver a pasar la tarjeta.
function loadTechnician() {
  // Las sesiones guardadas antes de añadir `since` no tienen los datos de la tarjeta: se vuelve a pedir el login.
  try {
    const technician = JSON.parse(sessionStorage.getItem('technician'));
    return technician?.since ? technician : null;
  } catch {
    return null;
  }
}

// Raíz: idioma, tema, sesión (Auth0 + tarjeta NFC) y elección de página según la URL.
function App() {
  // AUTH0 es constante durante toda la ejecución, así que el hook se llama siempre o nunca.
  const auth = AUTH0 ? useAuth0() : null;
  const [lang, setLang] = useState(initialLang);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme); // lo fija index.html antes de pintar
  const [technician, setTech] = useState(loadTechnician);
  const [inspecting, setInspecting] = useState(() => Boolean(savedInspection())); // retoma tras recargar
  useEffect(() => { document.documentElement.lang = lang; save('lang', lang); }, [lang]);
  useEffect(() => { document.documentElement.dataset.theme = theme; save('theme', theme); }, [theme]);
  useEffect(() => {
    try { sessionStorage.setItem('technician', JSON.stringify(technician)); } catch {}
  }, [technician]);
  // En la APK, el login vuelve por un enlace es.rodi.vision://… (ver auth0.js).
  useEffect(() => (auth ? listenForCallback(auth) : undefined), []);
  // En la APK, el botón atrás de Android: dentro de una inspección vuelve al inicio; si no, a la página anterior
  // (p. ej. del informe a la lista) y, sin historial, sale de la app.
  const onBack = useRef(null);
  useEffect(() => {
    if (!NATIVE) return undefined;
    const listener = NativeApp.addListener('backButton', ({ canGoBack }) => (
      onBack.current ? onBack.current() : canGoBack ? history.back() : NativeApp.exitApp()));
    return () => listener.then((handle) => handle.remove());
  }, []);
  // En el render, para que la primera petición ya lleve la sesión.
  setSession(technician, auth?.isAuthenticated ? () => auth.getAccessTokenSilently() : null);

  // La foto sale del perfil de Auth0 (ID token). Si el nombre es el email (usuarios con contraseña),
  // se muestra el nombre de usuario; sin Auth0, la tarjeta pone las iniciales.
  function login(tech) {
    const username = tech.username ?? auth?.user?.nickname;
    const name = !tech.name || tech.name.includes('@') ? username.charAt(0).toUpperCase() + username.slice(1) : tech.name;
    setTech({ ...tech, name, username, picture: auth?.user?.picture, since: new Date().toISOString() });
  }

  // Recepción: registra la entrada y la asigna a un mecánico; no hace la revisión.
  const reception = technician?.role === 'recepcion';
  const [notice, setNotice] = useState('');
  function assigned(message) {
    setNotice(message);
    setInspecting(false);
    forgetInspection();
  }

  // Sale de la inspección sin perderla: sigue en el backend y se retoma desde la lista de hoy.
  function goHome() {
    setInspecting(false);
    forgetInspection();
    if (window.location.pathname !== '/') window.location.assign('/');
  }

  // «Salir»: solo quita a la persona; la sesión de Auth0 es la del taller (la cierra el jefe desde el login).
  function logout() {
    setTech(null);
    setInspecting(false);
    forgetInspection();
  }

  // El informe es público: el cliente lo abre sin iniciar sesión.
  const reportPath = window.location.pathname.match(/^\/r\/([\w-]+)\/?$/);
  const signedIn = technician && (!auth || auth.isAuthenticated);
  let page;
  if (reportPath) page = <Report token={reportPath[1]} home={Boolean(signedIn)} />;
  else if (auth?.isLoading) page = <p className="intro" role="status">…</p>;
  else if (!signedIn) page = <Login auth={auth} onLogin={login} />;
  else if (!inspecting) page = <Home technician={technician} reception={reception} notice={notice}
    onStart={() => { setNotice(''); setInspecting(true); }} />;
  else page = <Inspection reception={reception} onAssigned={assigned} />;
  onBack.current = signedIn && inspecting && !reportPath ? goHome : null;

  return (
    <LangContext.Provider value={lang}>
      <Shell lang={lang} setLang={setLang} theme={theme} setTheme={setTheme}
        technician={reportPath || !signedIn ? null : technician} logout={logout}
        onHome={signedIn && (inspecting || reportPath) ? goHome : null}>
        {page}
      </Shell>
    </LangContext.Provider>
  );
}

const app = AUTH0 ? (
  <Auth0Provider domain={domain} clientId={clientId} cacheLocation="localstorage"
    authorizationParams={{ redirect_uri: redirectUri, audience }}>
    <App />
  </Auth0Provider>
) : <App />;
// shortcut: token en localStorage para no depender de cookies de terceros en el móvil; con dominio propio, refresh tokens.

createRoot(document.getElementById('root')).render(app);
