// Guía por voz del mecánico: audios pregenerados con ElevenLabs (backend/tools/voice.py) en public/voz/<idioma>/.
// La app solo los reproduce: sin red ni créditos. Se puede silenciar (se recuerda en el móvil).
const LANGS = ['es']; // idiomas con audios generados; en el resto, la guía va sin voz
const KEY = 'voice-muted';

export function voiceMuted() {
  try { return localStorage.getItem(KEY) === '1'; } catch { return false; }
}
export function setVoiceMuted(muted) {
  try { localStorage.setItem(KEY, muted ? '1' : '0'); } catch {}
}

// 5.5 → ['n5', 'comma', 'n5']; 4 → ['n4']; se lee con una cifra decimal, como se dicta con el pie de rey.
export function numberKeys(value) {
  const tenths = Math.round(Math.min(Math.max(value, 0), 30) * 10);
  const whole = Math.floor(tenths / 10);
  return tenths % 10 ? ['n' + whole, 'comma', 'n' + (tenths % 10)] : ['n' + whole];
}

// «Interior, cinco coma cinco. Centro, …» a partir de {inner_mm, center_mm, outer_mm}.
export function depthKeys(depth) {
  return [['inner', depth.inner_mm], ['center', depth.center_mm], ['outer', depth.outer_mm]]
    .flatMap(([zone, value]) => [zone, ...numberKeys(value)]);
}

let current = null; // lo que suena ahora: una frase nueva corta la anterior

// Reproduce las claves en orden; resuelve al terminar (o enseguida si está en silencio o sin audios del idioma).
export function say(keys, lang = 'es') {
  current?.stop();
  if (voiceMuted() || !LANGS.includes(lang) || typeof Audio === 'undefined') return Promise.resolve();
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
