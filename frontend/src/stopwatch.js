// Cronómetro de la inspección: lo que mide el reto (menos de 3 minutos del mecánico, desde que empieza por las
// ruedas hasta que confirma). Se guarda por inspección en el móvil, así que aguanta recargas y retomarla.
export const LIMIT_MS = 3 * 60 * 1000;
const key = (id) => 'timer:' + id;

export function readTimer(id) {
  try { return JSON.parse(localStorage.getItem(key(id))); } catch { return null; }
}
function save(id, timer) {
  try { localStorage.setItem(key(id), JSON.stringify(timer)); } catch {}
}
export function startTimer(id) {
  if (!readTimer(id)) save(id, { start: Date.now() });
}
export function stopTimer(id) {
  const timer = readTimer(id);
  if (timer && !timer.end) save(id, { ...timer, end: Date.now() });
}
export function elapsed(timer, now = Date.now()) {
  return timer ? (timer.end ?? now) - timer.start : 0;
}
// 161000 → «2:41»
export function formatDuration(ms) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
}
