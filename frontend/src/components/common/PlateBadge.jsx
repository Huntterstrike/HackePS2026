import { DEFAULT_COUNTRY, EU_SIGNS } from '../../countries';

// Matrícula en pequeño, con la franja azul de la UE y el distintivo del país (E si no se sabe).
export default function PlateBadge({ plate, country }) {
  return (
    <span className="plate-badge" data-country={country ?? DEFAULT_COUNTRY}>
      <span className="plate-badge-eu">{EU_SIGNS[country] ?? EU_SIGNS[DEFAULT_COUNTRY]}</span>
      <span className="plate-badge-number">{plate}</span>
    </span>
  );
}
