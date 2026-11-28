import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';

// Lee el número de serie de la tarjeta NFC del técnico con Web NFC.
// Solo existe en Chrome para Android, con HTTPS y tras pulsar un botón.
export default function NfcTap({ onUid, busy }) {
  const { t } = useT();
  const supported = 'NDEFReader' in window;
  const [state, setState] = useState(supported ? 'idle' : 'unsupported');
  const controller = useRef(null);

  useEffect(() => () => controller.current?.abort(), []);

  async function scan() {
    controller.current?.abort();
    controller.current = new AbortController();
    setState('scanning');
    try {
      const reader = new NDEFReader();
      reader.onreading = ({ serialNumber }) => {
        controller.current.abort();
        navigator.vibrate?.([30, 60, 30]); // doble vibración: tarjeta leída
        setState('idle');
        onUid(serialNumber);
      };
      reader.onreadingerror = () => setState('error');
      await reader.scan({ signal: controller.current.signal });
    } catch {
      setState('error'); // permiso denegado o NFC apagado
    }
  }

  return (
    <div className={'nfc ' + state}>
      <div className="nfc-icon" aria-hidden="true">))</div>
      <p role="status">{t('nfc_' + state)}</p>
      {state !== 'unsupported' && (
        <button type="button" disabled={busy || state === 'scanning'} onClick={scan}>{t('nfc_button')}</button>
      )}
    </div>
  );
}
