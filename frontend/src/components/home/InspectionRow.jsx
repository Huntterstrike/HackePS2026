import { useT } from '../../i18n';
import PlateBadge from '../common/PlateBadge';

// Una inspección de hoy: matrícula, coche, hora y estado. Confirmada, abre su informe; si no, la retoma.
export default function InspectionRow({ item, onResume }) {
  const { t, lang } = useT();
  const content = (
    <>
      <PlateBadge plate={item.plate} country={item.country} />
      <span className="row-main">
        <strong>{item.make ? [item.make, item.model].filter(Boolean).join(' ') : t('unknown_vehicle')}</strong>
        <small>{new Date(item.created_at).toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit' })}</small>
      </span>
      <span className={'status-chip ' + item.status}>{t('status_' + item.status)}</span>
    </>
  );
  // Completada: abre su informe interactivo (coche 3D, daños, desgaste). Si no, retoma la inspección donde se dejó.
  return item.report_url
    ? <a className="inspection-row" href={item.report_url} aria-label={t('view_report') + ' ' + item.plate}>{content}</a>
    : <button type="button" className="inspection-row" onClick={onResume} aria-label={t('resume_inspection') + ' ' + item.plate}>{content}</button>;
}
