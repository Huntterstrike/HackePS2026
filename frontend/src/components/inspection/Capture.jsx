import { useT } from '../../i18n';

const stateLabel = { uploading: 'uploading', done: 'received', error: 'retry' };

// Botón grande de captura: abre la cámara y muestra la previsualización local y el estado de la subida.
// slot = { preview, state: 'uploading' | 'done' | 'error' } o undefined si aún no hay archivo.
export default function Capture({ label, type, slot, onFile }) {
  const { t } = useT();
  const state = slot?.state;
  return (
    <label className={'capture ' + (state ?? 'empty')}>
      {slot?.preview && (type === 'image'
        ? <img src={slot.preview} alt="" />
        : <video src={slot.preview} muted playsInline />)}
      <span className="capture-text">
        <strong>{label}</strong>
        <small>{state ? t(stateLabel[state]) : t(type === 'image' ? 'tap_photo' : 'tap_video')}</small>
      </span>
      <input type="file" accept={type + '/*'} capture="environment" className="sr-only"
        onChange={(event) => {
          const file = event.currentTarget.files[0];
          if (file) onFile(file);
          event.currentTarget.value = '';
        }} />
    </label>
  );
}
