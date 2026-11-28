import { useState } from 'react';

const parts = {
  front_bumper: 'Parachoques delantero', rear_bumper: 'Parachoques trasero',
  hood: 'Capó', roof: 'Techo', trunk: 'Portón', windshield: 'Parabrisas', rear_window: 'Luneta trasera',
  front_left_fender: 'Aleta delantera izquierda', front_right_fender: 'Aleta delantera derecha',
  front_left_door: 'Puerta delantera izquierda', front_right_door: 'Puerta delantera derecha',
  rear_left_door: 'Puerta trasera izquierda', rear_right_door: 'Puerta trasera derecha',
  rear_left_quarter: 'Aleta trasera izquierda', rear_right_quarter: 'Aleta trasera derecha',
  left_mirror: 'Retrovisor izquierdo', right_mirror: 'Retrovisor derecho',
  front_left_wheel: 'Rueda delantera izquierda', front_right_wheel: 'Rueda delantera derecha',
  rear_left_wheel: 'Rueda trasera izquierda', rear_right_wheel: 'Rueda trasera derecha',
  headlight_left: 'Faro izquierdo', headlight_right: 'Faro derecho',
  taillight_left: 'Piloto trasero izquierdo', taillight_right: 'Piloto trasero derecho',
};

export default function DamageReview({ damage, busy, save, askGemini }) {
  const ai = damage.gemini_review;
  const status = damage.review_status || (damage.confirmed ? 'confirmed' : 'pending');
  const suggested = ai?.source === 'automatic' && ai.decision === 'visible' && status === 'pending' && !damage.reviewed_by;
  const initialPart = suggested && parts[ai.part] ? ai.part : damage.part;
  const [index, setIndex] = useState(0);
  const [part, setPart] = useState(parts[initialPart] ? initialPart : '');
  const [description, setDescription] = useState(suggested ? ai.description : damage.description || '');
  const [approved, setApproved] = useState(false);
  const source = (damage.evidence_views || []).filter((view) => view.url);
  const selected = source[index] || source[0];
  const disabled = busy || status !== 'pending';
  return (
    <article className="damage-review">
      <div className="damage-review-head">
        <strong>{parts[part] || 'Pieza por determinar'}</strong>
        <span>{status === 'confirmed' ? 'Confirmado' : status === 'discarded' ? 'Descartado' : 'Por revisar'}</span>
      </div>
      {selected && <>
        <figure>
          <img src={selected.url} alt="Fotograma del posible daño" loading="lazy" />
          <figcaption>{selected.timestamp_s?.toFixed(1)} s</figcaption>
        </figure>
        {source.length > 1 && <div className="damage-views">
          {source.map((view, position) => <button key={position} type="button" className="secondary"
            aria-pressed={position === index} onClick={() => { setIndex(position); setApproved(false); }}>{view.timestamp_s?.toFixed(1)} s</button>)}
        </div>}
      </>}
      {ai && <p className="hint">Gemini · {ai.description}</p>}
      {ai?.decision === 'visible' && ai.source !== 'automatic' && !disabled && <button type="button" className="secondary"
        onClick={() => { if (parts[ai.part]) setPart(ai.part); setDescription(ai.description); }}>
        Copiar en la descripción
      </button>}
      {selected && !ai && askGemini && status === 'pending' && <>
        <label className="check"><input type="checkbox" checked={approved}
          onChange={(event) => setApproved(event.target.checked)} />
          Compruebo que este fotograma se puede enviar a Gemini
        </label>
        <button type="button" className="secondary" disabled={!approved || busy}
          onClick={() => { setApproved(false); askGemini(selected.id); }}>Revisar este fotograma con Gemini</button>
      </>}
      <label>Pieza
        <select disabled={disabled} value={part} onChange={(event) => setPart(event.target.value)}>
          <option value="">Pieza por determinar</option>
          {Object.entries(parts).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <label>Descripción
        <textarea disabled={disabled} rows="2" maxLength="300" value={description}
          onChange={(event) => setDescription(event.target.value)} />
      </label>
      <div className="damage-views">
        {status === 'pending' ? <>
          <button type="button" disabled={busy || !description.trim()}
            onClick={() => save({ status: 'confirmed', part: part || null, description })}>Confirmar daño</button>
          <button type="button" className="secondary" disabled={busy}
            onClick={() => save({ status: 'discarded' })}>Descartar aviso</button>
        </> : <button type="button" className="secondary" disabled={busy}
          onClick={() => save({ status: 'pending' })}>Volver a revisar</button>}
      </div>
    </article>
  );
}
