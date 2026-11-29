import { useEffect, useRef, useState } from 'react';
import { Capacitor, registerPlugin } from '@capacitor/core';
import { useT } from '../../i18n';

// En la APK, plugin nativo propio (android/.../NfcReaderPlugin.java); en el navegador, Web NFC
// (solo Chrome para Android, con HTTPS y tras pulsar un botón).
const NATIVE = Capacitor.isNativePlatform();
const NfcReader = registerPlugin('NfcReader');

// Lee el número de serie de la tarjeta NFC del técnico. unsupported: texto si el navegador no lee NFC.
export default function NfcTap({ onUid, busy, unsupported = 'nfc_unsupported' }) {
  const { t } = useT();
  const supported = NATIVE || 'NDEFReader' in window;
  const [state, setState] = useState(supported ? 'idle' : 'unsupported');
  const controller = useRef(null);

  useEffect(() => () => {
    controller.current?.abort();
    if (NATIVE) NfcReader.stop();
  }, []);

  function read(serialNumber) {
    navigator.vibrate?.([30, 60, 30]); // doble vibración: tarjeta leída
    setState('idle');
    onUid(serialNumber);
  }

  async function scan() {
    setState('scanning');
    if (NATIVE) {
      try {
        read((await NfcReader.scan()).serialNumber);
      } catch {
        setState('error'); // NFC apagado o sin lector
      }
      return;
    }
    controller.current?.abort();
    controller.current = new AbortController();
    try {
      const reader = new NDEFReader();
      reader.onreading = ({ serialNumber }) => {
        controller.current.abort();
        read(serialNumber);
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
      <p role="status">{t(state === 'unsupported' ? unsupported : 'nfc_' + state)}</p>
      {state !== 'unsupported' && (
        <button type="button" disabled={busy || state === 'scanning'} onClick={scan}>{t('nfc_button')}</button>
      )}
    </div>
  );
}
