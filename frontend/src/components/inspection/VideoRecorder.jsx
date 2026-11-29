import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import TyreLoader from '../common/TyreLoader';
import { NO_POSTER } from './videoPoster';

const MAX_SECONDS = 60; // el contrato admite vídeos de hasta 60 s
const TYPES = ['video/mp4', 'video/webm;codecs=vp8', 'video/webm'];

// Graba la vuelta 360° dentro de la app (getUserMedia + MediaRecorder). Abrir la cámara del sistema
// hace que Chrome en Android descarte la página y se pierda la inspección; aquí la página sigue viva.
// Vídeo de la banda (revisión automática): `torch` enciende la linterna (Chrome en Android), más resolución,
// la guía de la banda y como mucho `maxSeconds`.
export default function VideoRecorder({ label, onVideo, onClose, onFallback, maxSeconds = MAX_SECONDS, torch = false,
  guide = null, hint, fileName = 'vuelta360' }) {
  const { t } = useT();
  const video = useRef(null);
  const recorder = useRef(null);
  const [ready, setReady] = useState(false);
  const [seconds, setSeconds] = useState(null); // null = sin grabar
  const [light, setLight] = useState(null); // linterna: null = no se ha pedido, true encendida, false no disponible
  const [error, setError] = useState(!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder);
  // Vídeo de la banda: se graba con el móvil en horizontal; en vertical se pide girarlo (solo antes de grabar).
  const landscapeOnly = guide === 'tread';
  const [portrait, setPortrait] = useState(() => landscapeOnly && window.matchMedia?.('(orientation: portrait)').matches);
  useEffect(() => {
    if (!landscapeOnly || !window.matchMedia) return undefined;
    const query = window.matchMedia('(orientation: portrait)');
    const onChange = () => setPortrait(query.matches);
    query.addEventListener?.('change', onChange);
    return () => query.removeEventListener?.('change', onChange);
  }, [landscapeOnly]);

  useEffect(() => {
    if (error) return;
    let stream;
    let closed = false;
    const size = torch ? { width: { ideal: 1920 }, height: { ideal: 1080 } } : { width: { ideal: 1280 }, height: { ideal: 720 } };
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: 'environment', ...size }, audio: false })
      .then((value) => {
        stream = value;
        if (closed) { stream.getTracks().forEach((track) => track.stop()); return; }
        video.current.srcObject = stream;
        if (!torch) return;
        const [track] = stream.getVideoTracks();
        if (!track?.getCapabilities?.().torch) { setLight(false); return; }
        track.applyConstraints({ advanced: [{ torch: true }] }).then(() => setLight(true), () => setLight(false));
      })
      .catch(() => setError(true));
    const onKey = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => {
      closed = true;
      if (recorder.current?.state === 'recording') { recorder.current.onstop = null; recorder.current.stop(); }
      stream?.getTracks().forEach((track) => track.stop());
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  // Contador; al llegar al máximo se para solo.
  useEffect(() => {
    if (seconds === null) return;
    if (seconds >= maxSeconds) { recorder.current.stop(); return; }
    const timer = setTimeout(() => setSeconds(seconds + 1), 1000);
    return () => clearTimeout(timer);
  }, [seconds]);

  function start() {
    const type = TYPES.find((value) => MediaRecorder.isTypeSupported(value)) ?? '';
    const chunks = [];
    const rec = new MediaRecorder(video.current.srcObject, {
      videoBitsPerSecond: 4_000_000,
      ...(type ? { mimeType: type } : {}),
    });
    rec.ondataavailable = (event) => event.data.size && chunks.push(event.data);
    rec.onstop = () => {
      const mime = rec.mimeType.split(';')[0] || 'video/webm';
      onVideo(new File(chunks, fileName + '.' + (mime === 'video/mp4' ? 'mp4' : 'webm'), { type: mime }));
    };
    rec.start(1000);
    recorder.current = rec;
    navigator.vibrate?.(40);
    setSeconds(0);
  }

  const recording = seconds !== null;
  const clock = recording && `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

  return (
    <div className="camera" role="dialog" aria-modal="true" aria-label={label}>
      {error ? (
        <div className="camera-error" role="alert">
          <p>{t('camera_error')}</p>
          <button onClick={onFallback}>{t('camera_pick_video')}</button>
        </div>
      ) : (
        <>
          {/* Hasta que llega la primera imagen se ve la rueda girando, no el reproductor vacío. */}
          {!ready && <div className="camera-loading"><TyreLoader label={t('camera_opening')} /></div>}
          <video ref={video} autoPlay muted playsInline poster={NO_POSTER} className={ready ? '' : 'hidden'}
            onPlaying={() => setReady(true)} />
          {/* Vídeo de la banda: la banda entera, de borde a borde (de su ancho sale la escala en mm). */}
          {ready && guide && <div className={'camera-guide ' + (guide === 'tread' ? 'tread-video' : guide)} aria-hidden="true" />}
          {ready && portrait && !recording && (
            <div className="camera-turn" role="status">
              <svg viewBox="0 0 100 100" aria-hidden="true"><rect x="34" y="14" width="32" height="72" rx="7" /><path d="M46 76 H54" /></svg>
              <span>{t('record_turn_landscape')}</span>
            </div>
          )}
          <div className="record-hint">
            {recording
              ? <span className="rec" role="timer"><span className="rec-dot" aria-hidden="true" />{clock}</span>
              : <span>{light === false ? t('torch_unavailable') : hint ?? t('record_hint')}</span>}
          </div>
        </>
      )}
      <div className="camera-bar">
        <button className="secondary" onClick={onClose}>{t('camera_cancel')}</button>
        {!error && (
          <button className={'shutter record' + (recording ? ' recording' : '')} disabled={!ready}
            aria-label={t(recording ? 'record_stop' : 'record_start')}
            onClick={() => (recording ? recorder.current.stop() : start())} />
        )}
        {!error && <button className="secondary" disabled={recording} onClick={onFallback}>{t('camera_gallery')}</button>}
      </div>
    </div>
  );
}
