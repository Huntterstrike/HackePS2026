// PIN aleatorio para el alta de un técnico: 6 cifras con crypto.getRandomValues (nunca Math.random), sin los
// que se adivinan (todas iguales o seguidas, p. ej. 111111, 123456, 654321).
export function guessable(pin) {
  const steps = new Set([...pin].slice(1).map((digit, index) => Number(digit) - Number(pin[index])));
  return steps.size === 1 && [0, 1, -1].includes([...steps][0]);
}

export function randomPin(length = 6) {
  const digits = new Uint32Array(length);
  for (;;) {
    crypto.getRandomValues(digits);
    // 4294967296 % 10 = 6: se descartan los valores altos para que todas las cifras salgan igual de probables.
    if (digits.some((value) => value >= 4294967290)) continue;
    const pin = Array.from(digits, (value) => value % 10).join('');
    if (!guessable(pin)) return pin;
  }
}
