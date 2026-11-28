import { useT } from '../../i18n';

// Una inspección de hoy: matrícula, coche, hora y estado. Si ya está confirmada, enlaza a su informe.
export default function InspectionRow({ item }) {
  const { t, lang } = useT();
  const content = (
    <>
      <span className="plate-badge">{item.plate}</span>
      <span className="row-main">
        <strong>{item.make ? item.make + ' ' + item.model : t('unknown_vehicle')}</strong>
        <small>{new Date(item.created_at).toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit' })}</small>
      </span>
      <span className={'status-chip ' + item.status}>{t('status_' + item.status)}</span>
    </>
  );
  return item.report_url
    ? <a className="inspection-row" href={item.report_url} aria-label={t('view_report') + ' ' + item.plate}>{content}</a>
    : <div className="inspection-row">{content}</div>;
}
