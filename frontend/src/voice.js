// Guía por voz del mecánico: audios pregenerados con ElevenLabs (backend/tools/voice.py) en public/voz/<idioma>/.
// La app solo los reproduce: sin red ni créditos. Guía 'voice' (manos libres, con voz) o 'manual' (se elige al
// empezar la inspección y se recuerda en el móvil).
const LANGS = ['es', 'en']; // idiomas con audios generados; en catalán la guía va sin voz
const KEY = 'guide';

export function guideMode() {
  try { return localStorage.getItem(KEY) === 'manual' ? 'manual' : 'voice'; } catch { return 'voice'; }
}
export function setGuideMode(mode) {
  try { localStorage.setItem(KEY, mode); } catch {}
}

// 5.5 → ['n5', 'comma', 'n5']; 4 → ['n4']; se lee con una cifra decimal, como se dicta con el pie de rey.
export function numberKeys(value) {
  const tenths = Math.round(Math.min(Math.max(value, 0), 30) * 10);
  const whole = Math.floor(tenths / 10);
  return tenths % 10 ? ['n' + whole, 'comma', 'n' + (tenths % 10)] : ['n' + whole];
}

// «Cinco coma cinco, cuatro coma ocho, cuatro coma siete» (interior, centro, exterior): solo los números, que es lo
// que el mecánico acaba de dictar; con los nombres de las zonas la lectura se hacía larga.
export function depthKeys(depth) {
  return [depth.inner_mm, depth.center_mm, depth.outer_mm].flatMap(numberKeys);
}

let current = null; // lo que suena ahora: una frase nueva corta la anterior

// Reproduce las claves en orden; resuelve al terminar (o enseguida si está en silencio o sin audios del idioma).
export function say(keys, lang = 'es') {
  current?.stop();
  if (guideMode() === 'manual' || !LANGS.includes(lang) || typeof Audio === 'undefined') return Promise.resolve();
  let stopped = false;
  let audio = null;
  const done = (async () => {
    for (const key of keys) {
      if (stopped) return;
      audio = new Audio(import.meta.env.BASE_URL + 'voz/' + lang + '/' + key + '.mp3');
      await new Promise((resolve) => {
        audio.onended = resolve;
        audio.onerror = resolve; // un audio que falta no bloquea la inspección
        audio.play().catch(resolve); // sin permiso para sonar: se sigue sin voz
      });
    }
  })();
  current = { stop: () => { stopped = true; audio?.pause(); } };
  return done;
}
