import { useEffect, useState } from 'react';
import { request, setDeviceWorkshop } from '../../api';
import { useT } from '../../i18n';

// Centro de este dispositivo. Si la cuenta de Auth0 del dispositivo está vinculada a un centro, solo se muestra;
// si no, se elige aquí (se recuerda en el dispositivo). Las tarjetas y PINs solo valen en su centro.
export default function WorkshopPicker() {
  const { t } = useT();
  const [state, setState] = useState(null);
  function load() {
    Promise.all([request('/workshops/current'), request('/workshops')])
      .then(([current, list]) => setState({ current, list }), () => setState(null));
  }
  useEffect(load, []);
  if (!state) return null;
  const { current, list } = state;
  return (
    <div className="workshop-picker">
      <span>{t('workshop_label')}</span>
      {current.source === 'account' ? <strong>{current.name}</strong> : (
        <select aria-label={t('workshop_label')} value={current.id}
          onChange={(event) => { setDeviceWorkshop(event.target.value); load(); }}>
          {list.map((workshop) => <option key={workshop.id} value={workshop.id}>{workshop.name}</option>)}
        </select>
      )}
    </div>
  );
}
