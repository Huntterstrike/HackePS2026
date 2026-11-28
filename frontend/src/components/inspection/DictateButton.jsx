import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';

// Graba el dictado del pie de rey (toca para empezar, toca para parar) y entrega el audio con onAudio(file).
export default function DictateButton({ busy, onAudio, onError }) {
  const { t } = useT();
  const recorder = useRef(null);
  const [recording, setRecording] = useState(false);

  // Al salir del paso a mitad de grabación se suelta el micrófono sin enviar nada.
  useEffect(() => () => {
    const rec = recorder.current;
    if (rec?.state === 'recording') { rec.onstop = null; rec.stop(); }
    rec?.stream.getTracks().forEach((track) => track.stop());
  }, []);

  async function start() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      const rec = new MediaRecorder(stream);
      rec.ondataavailable = (event) => event.data.size && chunks.push(event.data);
      rec.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        const type = rec.mimeType.split(';')[0] || 'audio/webm';
        onAudio(new File(chunks, 'pie-de-rey.' + (type.includes('mp4') ? 'm4a' : 'webm'), { type }));
      };
      rec.start();
      recorder.current = rec;
      setRecording(true);
      navigator.vibrate?.(40);
    } catch {
      onError(); // sin micrófono o sin permiso: queda la entrada a mano
    }
  }

  function stop() {
    recorder.current.stop();
    setRecording(false);
  }

  return (
    <button type="button" className={'dictate' + (recording ? ' recording' : '')} disabled={busy && !recording}
      onClick={recording ? stop : start} aria-pressed={recording}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg>
      {recording ? t('dictate_stop') : t('dictate')}
    </button>
  );
}
