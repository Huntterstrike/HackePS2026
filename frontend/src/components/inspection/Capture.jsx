import { useRef, useState } from 'react';
import { Camera, CameraResultType, CameraSource } from '@capacitor/camera';
import { NATIVE } from '../../auth0';
import { useT } from '../../i18n';
import CameraCapture from './CameraCapture';
import CaptureArt from './CaptureArt';
import VideoRecorder from './VideoRecorder';
import { NO_POSTER } from './videoPoster';

const stateLabel = { uploading: 'uploading', done: 'received', error: 'retry' };

// Botón grande de captura: abre la cámara de la app (foto guiada o grabación de vídeo),
// muestra la previsualización local y el estado de la subida.
// slot = { preview, state: 'uploading' | 'done' | 'error' } o undefined si aún no hay archivo.
// Vídeo de la banda (revisión automática): guide 'tread', `torch` enciende la linterna y `maxSeconds` lo acorta.
export default function Capture({ label, type, guide, slot, onFile, torch = false, maxSeconds, hint, fileName }) {
  const { t } = useT();
  const [camera, setCamera] = useState(false);
  const input = useRef(null);
  const state = slot?.state;

  // Plan B: sin `capture`, Android ofrece la galería además de la cámara del sistema.
  const fileInput = (
    <input ref={input} type="file" accept={type + '/*'} className="sr-only" tabIndex={-1}
      onChange={(event) => {
        const file = event.currentTarget.files[0];
        if (file) { navigator.vibrate?.(40); onFile(file); } // vibración: confirmación táctil
        event.currentTarget.value = '';
      }} />
  );
  const done = (file) => { navigator.vibrate?.(40); setCamera(false); onFile(file); };
  // «Galería»: en la APK, el selector de fotos nativo (Google Fotos, Galería…); en el navegador y para el
  // vídeo, el selector de archivos del sistema.
  async function fallback() {
    setCamera(false);
    if (!NATIVE || type !== 'image') { input.current.click(); return; }
    try {
      const photo = await Camera.getPhoto({ source: CameraSource.Photos, resultType: CameraResultType.Uri, quality: 90 });
      const blob = await (await fetch(photo.webPath)).blob();
      navigator.vibrate?.(40);
      onFile(new File([blob], 'galeria.' + photo.format, { type: blob.type || 'image/' + photo.format }));
    } catch {
      // Cancelado por el usuario: no se hace nada.
    }
  }

  return (
    <>
      <button type="button" className={'capture ' + (state ?? 'empty')} onClick={() => setCamera(true)}>
        {!slot?.preview && <CaptureArt kind={type === 'video' && !guide ? 'video' : guide} />}
        {slot?.preview && (type === 'image'
          ? <img src={slot.preview} alt="" />
          : <video src={slot.preview + '#t=0.1'} muted playsInline preload="metadata" poster={NO_POSTER} />)} {/* #t=0.1: muestra el primer fotograma */}
        <span className="capture-text">
          <strong>{label}</strong>
          <small>{state ? t(stateLabel[state]) : t(type === 'image' ? 'tap_photo' : 'tap_video')}</small>
        </span>
      </button>
      {fileInput}
      {camera && (type === 'image'
        ? <CameraCapture label={label} guide={guide} onClose={() => setCamera(false)} onPhoto={done} onFallback={fallback} />
        : <VideoRecorder label={label} guide={guide} torch={torch} maxSeconds={maxSeconds} hint={hint} fileName={fileName}
            onClose={() => setCamera(false)} onVideo={done} onFallback={fallback} />)}
    </>
  );
}
