import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Auth0Provider, useAuth0 } from '@auth0/auth0-react';
import { Capacitor } from '@capacitor/core';
import { setSession } from './api';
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
// shortcut: en la APK, Auth0 queda desactivado hasta adaptar el login al navegador del sistema (deep link).
const AUTH0 = Boolean(domain && clientId) && window.isSecureContext && !Capacitor.isNativePlatform();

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
  // En el render, para que la primera petición ya lleve la sesión.
  setSession(technician, auth?.isAuthenticated ? () => auth.getAccessTokenSilently() : null);

  // La foto sale del perfil de Auth0 (ID token). Si el nombre es el email (usuarios con contraseña),
  // se muestra el nombre de usuario; sin Auth0, la tarjeta pone las iniciales.
  function login(tech) {
    const username = tech.username ?? auth?.user?.nickname;
    const name = !tech.name || tech.name.includes('@') ? username.charAt(0).toUpperCase() + username.slice(1) : tech.name;
    setTech({ ...tech, name, username, picture: auth?.user?.picture, since: new Date().toISOString() });
  }

  function logout() {
    setTech(null);
    setInspecting(false);
    forgetInspection();
    auth?.logout({ logoutParams: { returnTo: window.location.origin } });
  }

  // El informe es público: el cliente lo abre sin iniciar sesión.
  const reportPath = window.location.pathname.match(/^\/r\/([\w-]+)\/?$/);
  const signedIn = technician && (!auth || auth.isAuthenticated);
  let page;
  if (reportPath) page = <Report token={reportPath[1]} />;
  else if (auth?.isLoading) page = <p className="intro" role="status">…</p>;
  else if (!signedIn) page = <Login auth={auth} onLogin={login} />;
  else if (!inspecting) page = <Home technician={technician} onStart={() => setInspecting(true)} />;
  else page = <Inspection />;

  return (
    <LangContext.Provider value={lang}>
      <Shell lang={lang} setLang={setLang} theme={theme} setTheme={setTheme}
        technician={reportPath || !signedIn ? null : technician} logout={logout}>
        {page}
      </Shell>
    </LangContext.Provider>
  );
}

const app = AUTH0 ? (
  <Auth0Provider domain={domain} clientId={clientId} cacheLocation="localstorage"
    authorizationParams={{ redirect_uri: window.location.origin, audience }}>
    <App />
  </Auth0Provider>
) : <App />;
// shortcut: token en localStorage para no depender de cookies de terceros en el móvil; con dominio propio, refresh tokens.

createRoot(document.getElementById('root')).render(app);
