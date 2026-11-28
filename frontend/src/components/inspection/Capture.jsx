import { useRef, useState } from 'react';
import { useT } from '../../i18n';
import CameraCapture from './CameraCapture';

const stateLabel = { uploading: 'uploading', done: 'received', error: 'retry' };

// Botón grande de captura: muestra la previsualización local y el estado de la subida.
// Las fotos se hacen con la cámara guiada de la app; el vídeo, con la cámara del sistema.
// slot = { preview, state: 'uploading' | 'done' | 'error' } o undefined si aún no hay archivo.
export default function Capture({ label, type, guide, slot, onFile }) {
  const { t } = useT();
  const [camera, setCamera] = useState(false);
  const input = useRef(null);
  const state = slot?.state;
  const className = 'capture ' + (state ?? 'empty');

  const content = (
    <>
      {slot?.preview && (type === 'image'
        ? <img src={slot.preview} alt="" />
        : <video src={slot.preview} muted playsInline />)}
      <span className="capture-text">
        <strong>{label}</strong>
        <small>{state ? t(stateLabel[state]) : t(type === 'image' ? 'tap_photo' : 'tap_video')}</small>
      </span>
    </>
  );
  // Sin `capture` en las fotos: Android ofrece galería o cámara del sistema como plan B.
  const fileInput = (
    <input ref={input} type="file" accept={type + '/*'} capture={type === 'video' ? 'environment' : undefined}
      className="sr-only" tabIndex={type === 'video' ? undefined : -1}
      onChange={(event) => {
        const file = event.currentTarget.files[0];
        if (file) { navigator.vibrate?.(40); onFile(file); } // vibración: confirmación táctil
        event.currentTarget.value = '';
      }} />
  );

  if (type === 'video') return <label className={className}>{content}{fileInput}</label>;

  return (
    <>
      <button type="button" className={className} onClick={() => setCamera(true)}>{content}</button>
      {fileInput}
      {camera && (
        <CameraCapture label={label} guide={guide}
          onClose={() => setCamera(false)}
          onPhoto={(file) => { navigator.vibrate?.(40); setCamera(false); onFile(file); }}
          onFallback={() => { setCamera(false); input.current.click(); }} />
      )}
    </>
  );
}
