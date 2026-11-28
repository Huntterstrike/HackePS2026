// Silueta de ayuda en el recuadro vacío: qué hay que fotografiar o grabar.
// kind = 'sidewall' (rueda de frente), 'tread' (banda de rodadura con su dibujo) o 'video' (vuelta al coche).
export default function CaptureArt({ kind }) {
  return (
    <svg className="capture-art" viewBox="0 0 100 100" aria-hidden="true">
      {kind === 'sidewall' && (
        <>
          <circle cx="50" cy="50" r="40" />
          <circle cx="50" cy="50" r="24" />
          <circle cx="50" cy="50" r="6" />
          {[0, 72, 144, 216, 288].map((angle) => <path key={angle} d="M50 44 V28" transform={`rotate(${angle} 50 50)`} />)}
        </>
      )}
      {kind === 'tread' && (
        <>
          <rect x="30" y="8" width="40" height="84" rx="10" />
          <path d="M50 12 V88" />
          {[20, 34, 48, 62, 76].map((y) => <path key={y} d={`M34 ${y} l10 6 M66 ${y} l-10 6`} />)}
        </>
      )}
      {kind === 'video' && (
        <>
          <rect x="38" y="26" width="24" height="48" rx="9" />
          <path d="M42 38 Q50 34 58 38 M42 64 Q50 67 58 64" />
          <path d="M80 50 A30 30 0 1 1 64 23" className="capture-art-arrow" />
          <path d="M58 16 L66 23 L57 29" className="capture-art-arrow" />
        </>
      )}
    </svg>
  );
}
