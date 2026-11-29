import { useEffect, useState } from 'react';
import { useT } from '../../i18n';
import { LIMIT_MS, elapsed, formatDuration, readTimer } from '../../stopwatch';

// Contador en marcha de la inspección: verde, ámbar en el último medio minuto y rojo al pasar de 3 minutos.
export default function Stopwatch({ inspectionId }) {
  const { t } = useT();
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  const timer = readTimer(inspectionId);
  if (!timer) return null;
  const ms = elapsed(timer);
  const level = ms > LIMIT_MS ? 'over' : ms > LIMIT_MS - 30000 ? 'near' : 'ok';
  return (
    <span className={'stopwatch ' + level} role="timer" aria-label={t('stopwatch_label', { time: formatDuration(ms) })}>
      ⏱ {formatDuration(ms)}
    </span>
  );
}
