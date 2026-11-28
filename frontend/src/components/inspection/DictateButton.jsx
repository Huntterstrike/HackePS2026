import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';

const SILENCE_RMS = 0.02; // por debajo, no hay voz: Gemini se inventa medidas con un audio en silencio

// Graba el dictado del pie de rey (toca para empezar, toca para parar) y entrega el audio con onAudio(file).
// Si no se ha oído nada, avisa con onError('silence') en lugar de enviarlo.
export default function DictateButton({ busy, onAudio, onError }) {
  const { t } = useT();
  const recorder = useRef(null);
  const [recording, setRecording] = useState(false);

  // Al salir del paso a mitad de grabación se suelta el micrófono sin enviar nada.
  useEffect(() => () => {
    const rec = recorder.current;
    if (rec?.state === 'recording') { rec.onstop = null; rec.stop(); }
    rec?.stream.getTracks().forEach((track) => track.stop());
    clearInterval(rec?.timer);
    if (rec && rec.meter.state !== 'closed') rec.meter.close();
  }, []);

  async function start() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      const rec = new MediaRecorder(stream);
      // Volumen máximo mientras graba (RMS de la señal).
      const meter = new AudioContext();
      const analyser = meter.createAnalyser();
      meter.createMediaStreamSource(stream).connect(analyser);
      const samples = new Float32Array(analyser.fftSize);
      let loudest = 0;
      const timer = setInterval(() => {
        analyser.getFloatTimeDomainData(samples);
        loudest = Math.max(loudest, Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length));
      }, 100);
      rec.meter = meter;
      rec.timer = timer;
      rec.ondataavailable = (event) => event.data.size && chunks.push(event.data);
      rec.onstop = () => {
        clearInterval(timer);
        meter.close();
        stream.getTracks().forEach((track) => track.stop());
        if (loudest < SILENCE_RMS) { onError('silence'); return; }
        const type = rec.mimeType.split(';')[0] || 'audio/webm';
        onAudio(new File(chunks, 'pie-de-rey.' + (type.includes('mp4') ? 'm4a' : 'webm'), { type }));
      };
      rec.start();
      recorder.current = rec;
      setRecording(true);
      navigator.vibrate?.(40);
    } catch {
      onError('error'); // sin micrófono o sin permiso: queda la entrada a mano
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
