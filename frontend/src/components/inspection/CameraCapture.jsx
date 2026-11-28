import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import TyreLoader from '../common/TyreLoader';
import { NO_POSTER } from './videoPoster';

// Cámara trasera a pantalla completa con una guía para encuadrar la rueda:
// guide = 'sidewall' (círculo: el flanco, la rueda entera), 'tread' (franja vertical: la banda de rodadura)
// o null (sin guía, p. ej. la foto del pie de rey).
// getUserMedia necesita HTTPS (o localhost); si falla, se ofrece elegir la foto con el selector del sistema.
export default function CameraCapture({ label, guide = 'sidewall', onPhoto, onClose, onFallback }) {
  const { t } = useT();
  const video = useRef(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(!navigator.mediaDevices?.getUserMedia);

  useEffect(() => {
    if (error) return;
    let stream;
    let closed = false;
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false })
      .then((value) => {
        stream = value;
        if (closed) stream.getTracks().forEach((track) => track.stop());
        else video.current.srcObject = stream;
      })
      .catch(() => setError(true)); // permiso denegado, sin cámara o sin HTTPS
    const onKey = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => {
      closed = true;
      stream?.getTracks().forEach((track) => track.stop());
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  // Se envía el fotograma completo; la guía solo ayuda a encuadrar.
  function shoot() {
    const { videoWidth, videoHeight } = video.current;
    const canvas = document.createElement('canvas');
    canvas.width = videoWidth;
    canvas.height = videoHeight;
    canvas.getContext('2d').drawImage(video.current, 0, 0);
    canvas.toBlob((blob) => onPhoto(new File([blob], 'rueda.jpg', { type: 'image/jpeg' })), 'image/jpeg', 0.9);
  }

  return (
    <div className="camera" role="dialog" aria-modal="true" aria-label={label}>
      {error ? (
        <div className="camera-error" role="alert">
          <p>{t('camera_error')}</p>
          <button onClick={onFallback}>{t('camera_pick')}</button>
        </div>
      ) : (
        <>
          {/* Hasta que llega la primera imagen se ve la rueda girando, no el reproductor vacío. */}
          {!ready && <div className="camera-loading"><TyreLoader label={t('camera_opening')} /></div>}
          <video ref={video} autoPlay muted playsInline poster={NO_POSTER} className={ready ? '' : 'hidden'}
            onPlaying={() => setReady(true)} />
          {ready && guide && <div className={'camera-guide ' + guide} aria-hidden="true"><span>{t('camera_hint_' + guide)}</span></div>}
        </>
      )}
      <div className="camera-bar">
        <button className="secondary" onClick={onClose}>{t('camera_cancel')}</button>
        {!error && <button className="shutter" aria-label={t('camera_shoot')} disabled={!ready} onClick={shoot} />}
        {!error && <button className="secondary" onClick={onFallback}>{t('camera_gallery')}</button>}
      </div>
    </div>
  );
}
