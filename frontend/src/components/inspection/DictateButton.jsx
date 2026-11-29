import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import { say } from '../../voice';

const SILENCE_RMS = 0.02; // por debajo, no hay voz: Gemini se inventa medidas con un audio en silencio
const CALIBRATION_MS = 300; // ruido del taller al abrir el micro: la voz tiene que destacar sobre él
const END_SILENCE_MS = 1500; // tras hablar, este silencio para la grabación sola (manos libres)
const MAX_MS = 90000; // en silencio mientras mide con el pie de rey; para al callarse tras el «ya, 3, 4, 5»

// Graba el dictado del pie de rey y entrega el audio con onAudio(file). Para solo tras 1,5 s de silencio después
// de hablar (también se puede tocar para parar). Con autoStart, dice «Avísame cuando tengas las medidas» y espera sin tocar.
// Si no se ha oído nada, avisa con onError('silence') en lugar de enviarlo.
export default function DictateButton({ busy, onAudio, onError, autoStart = false }) {
  const { t, lang } = useT();
  const recorder = useRef(null);
  const state = useRef({ mounted: true, starting: false });
  const [recording, setRecording] = useState(false);

  // Al salir del paso a mitad de grabación se suelta el micrófono sin enviar nada.
  useEffect(() => () => {
    state.current.mounted = false;
    const rec = recorder.current;
    if (rec?.state === 'recording') { rec.onstop = null; rec.stop(); }
    rec?.stream.getTracks().forEach((track) => track.stop());
    clearInterval(rec?.timer);
    if (rec && rec.meter.state !== 'closed') rec.meter.close();
  }, []);

  useEffect(() => { if (autoStart && !recorder.current) start(); }, [autoStart]);

  async function start() {
    if (state.current.starting || recorder.current?.state === 'recording') return;
    state.current.starting = true;
    try {
      await say(['speak_now'], lang); // antes de abrir el micro, para no grabar la propia voz de la app
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!state.current.mounted) { stream.getTracks().forEach((track) => track.stop()); return; } // ya se salió de la rueda
      const chunks = [];
      const rec = new MediaRecorder(stream);
      // Volumen máximo mientras graba (RMS de la señal).
      const meter = new AudioContext();
      const analyser = meter.createAnalyser();
      meter.createMediaStreamSource(stream).connect(analyser);
      const samples = new Float32Array(analyser.fftSize);
      let loudest = 0;
      let floor = 0; // ruido ambiente (lo más alto de los primeros 300 ms)
      let spoke = 0; // cuándo se oyó voz por última vez
      const began = Date.now();
      const timer = setInterval(() => {
        analyser.getFloatTimeDomainData(samples);
        const level = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
        const now = Date.now();
        if (now - began < CALIBRATION_MS) { floor = Math.max(floor, level); return; }
        loudest = Math.max(loudest, level);
        if (level > Math.max(SILENCE_RMS, floor * 2.5)) spoke = now;
        if ((spoke && now - spoke > END_SILENCE_MS) || now - began > MAX_MS) stop();
      }, 100);
      rec.meter = meter;
      rec.timer = timer;
      rec.ondataavailable = (event) => event.data.size && chunks.push(event.data);
      rec.onstop = () => {
        clearInterval(timer);
        meter.close();
        stream.getTracks().forEach((track) => track.stop());
        if (!spoke || loudest < SILENCE_RMS) { onError('silence'); return; }
        const type = rec.mimeType.split(';')[0] || 'audio/webm';
        onAudio(new File(chunks, 'pie-de-rey.' + (type.includes('mp4') ? 'm4a' : 'webm'), { type }));
      };
      rec.start();
      recorder.current = rec;
      setRecording(true);
      navigator.vibrate?.(40);
    } catch {
      onError('error'); // sin micrófono o sin permiso: queda la entrada a mano
    } finally {
      state.current.starting = false;
    }
  }

  function stop() {
    if (recorder.current?.state !== 'recording') return;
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
