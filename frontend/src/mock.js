// Mock en el navegador del contrato v2 (docs/CONTRATO.md) hasta que el backend lo implemente.
// Se activa con `npm run dev:mock`. Las inspecciones viven en memoria y se pierden al recargar.
// shortcut: imita el análisis asíncrono con setTimeout; se borra cuando el backend tenga v2.

import { wearMap } from './wear';

const codes = ['di', 'dd', 'ti', 'td'];
const depths = { di: [4.5, 4.8, 4.7], dd: [4.2, 4.5, 4.4], ti: [2.7, 3.3, 3.1], td: [2.9, 3.3, 3.2] };
const customers = {
  // threshold_mm: umbral de cambio de la ficha del cliente (una flota que cambia a 3 mm); sin ficha, 1,6 mm.
  '1234ABC': { make: 'SEAT', model: 'León', color: 'white', year: 2019, owner_email: 'cliente@example.com', owner_dni: '12345678Z',
    owner_name: 'Cliente de ejemplo', owner_phone: '600 000 000', threshold_mm: 3,
    last_visit: { odometer_km: 45200, date: '2026-05-12' }, history: [{ date: '2026-05-12', summary: 'Cambio de neumáticos delanteros' }] },
};
// Técnicos de la demo. El UID es el número de serie de la tarjeta NFC tal como lo da Web NFC.
// Los que se dan de alta (POST /technicians) se guardan en localStorage para poder volver a entrar.
const registered = (() => { try { return JSON.parse(localStorage.getItem('mock-technicians')) ?? []; } catch { return []; } })();
const technicians = [
  { id: 'tec_1', name: 'Gaizka', username: 'gaizka', employee_id: 'RV-0427', role: 'tecnico', workshop: 'RODI Lleida', workshop_id: 'lleida', nfc_uid: '04:60:50:b0:8f:61:80', pin: '1234' },
  { id: 'rec_1', name: 'Marta', username: 'marta', employee_id: 'RV-0100', role: 'recepcion', workshop: 'RODI Lleida', workshop_id: 'lleida', nfc_uid: null, pin: '5678' },
  { id: 'rec_tgn', name: 'Laura', username: 'laura', employee_id: 'RV-0200', role: 'recepcion', workshop: 'RODI Tarragona', workshop_id: 'tarragona', nfc_uid: null, pin: '6789' },
  { id: 'tec_tgn', name: 'Jordi Vidal', username: 'jordi', employee_id: 'RV-0201', role: 'tecnico', workshop: 'RODI Tarragona', workshop_id: 'tarragona', nfc_uid: null, pin: '4321' },
  { id: 'tec_tgn2', name: 'Núria Puig', username: 'nuria', employee_id: 'RV-0202', role: 'tecnico', workshop: 'RODI Tarragona', workshop_id: 'tarragona', nfc_uid: null, pin: '4322' },
  { id: 'tec_tgn3', name: 'Sergi Ferrer', username: 'sergi', employee_id: 'RV-0203', role: 'tecnico', workshop: 'RODI Tarragona', workshop_id: 'tarragona', nfc_uid: null, pin: '4323' },
  ...registered,
];
function receptionOnly() {
  const requester = technicians.find((item) => item.id === technician?.id);
  if (requester?.role !== 'recepcion' || (requester.workshop_id ?? 'lleida') !== workshop.id) fail('Las altas y las tarjetas del equipo las gestiona recepción.', 403, 'reception_only');
}
function register({ name, pin, nfc_uid }) {
  receptionOnly();
  if (!name?.trim() || !/^[0-9]{4,8}$/.test(pin ?? '')) fail('Nombre y PIN (de 4 a 8 cifras) obligatorios.');
  if (technicians.some((item) => item.pin === pin)) fail('Ese PIN ya lo usa otro técnico. Elige otro.');
  const uid = nfc_uid?.toLowerCase();
  if (uid && technicians.some((item) => item.nfc_uid === uid)) fail('Esa tarjeta ya está vinculada a otro técnico.');
  const number = String(technicians.length + 1);
  const created = {
    id: 'tec_' + number, name: name.trim(), username: name.trim().toLowerCase().split(/\s+/)[0],
    employee_id: 'RV-' + number.padStart(4, '0'), role: 'tecnico', workshop: workshop.name, workshop_id: workshop.id, nfc_uid: uid ?? null, pin,
  };
  technicians.push(created);
  registered.push(created);
  try { localStorage.setItem('mock-technicians', JSON.stringify(registered)); } catch {}
  return identify((item) => item === created);
}
// Las inspecciones se guardan en sessionStorage para que el plan B aguante una recarga de la página.
const inspections = (() => { try { return JSON.parse(sessionStorage.getItem('mock-inspections')) ?? {}; } catch { return {}; } })();
const persist = () => { try { sessionStorage.setItem('mock-inspections', JSON.stringify(inspections)); } catch {} };
let technician = null; // el que envía api.js en cada petición
// Centros: el del dispositivo llega en cada petición (como X-Workshop-Id); por defecto, Lleida.
const workshops = [{ id: 'lleida', name: 'RODI Lleida' }, { id: 'tarragona', name: 'RODI Tarragona' }];
let workshop = workshops[0];
// Los informes se guardan en localStorage porque abrir /r/{token} recarga la página.
const reports = {
  get: (token) => { try { return JSON.parse(localStorage.getItem('mock-report:' + token)); } catch { return null; } },
  set: (token, report) => { try { localStorage.setItem('mock-report:' + token, JSON.stringify(report)); } catch {} },
};
const ANALYSIS_MS = 1500;


const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Revisión automática: foto del testigo de una ranura (dibujada) con las tres líneas, como devuelve
// ai/tyres/groove_photo.py: cara clara (lo que queda de dibujo), canto del testigo, cara del testigo y fondo.
// Las tres líneas van a lo largo de la ranura: borde superior (arista del taco), canto del testigo y nivel base;
// de la base al canto hay 1,6 mm y de la base al borde, la profundidad (medido en horizontal).
function groovePhoto(mm) {
  const twi = 0.47;
  const floor = 0.5;
  const surface = Math.round((twi - (mm / 1.6 - 1) * (floor - twi)) * 1000) / 1000;
  const W = 750;
  const H = 1000;
  const x = (v) => Math.round(v * W);
  const frame_url = 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
  <rect width="${W}" height="${H}" fill="#4a4b4e"/>
  <rect x="${x(surface)}" width="${x(floor) - x(surface) + 60}" height="${H}" fill="#26272a"/>
  <rect x="${x(surface)}" width="${x(twi) - x(surface)}" height="${H}" fill="#333438"/>
  <rect x="${x(twi)}" y="420" width="${x(floor) - x(twi) + 40}" height="120" fill="#6b6c70"/>
  <circle cx="${x(floor) + 10}" cy="470" r="9" fill="none" stroke="#3a3b3e" stroke-width="3"/>
  <rect x="${x(floor) + 60}" width="${W - x(floor) - 60}" height="${H}" fill="#55565a"/></svg>`);
  const curve = (x) => Array.from({ length: 12 }, (_, i) => [Math.round((x + 0.004 * Math.sin(i / 3)) * 1000) / 1000, 0.13 + i * 0.025]);
  return { depth_mm: mm, lines: { axis: 'x', surface, twi, floor, slope: 0, y_measure: 0.42, twi_y: 0.42, y: [0.13, 0.52],
    curves: { surface: curve(surface), twi: curve(twi), floor: curve(floor) } },
    band: [twi, floor + 0.05], scale: 1, sigma_mm: 0.6, confidence: 'high', warnings: [], frame_url };
}

function tread([inner_mm, center_mm, outer_mm]) {
  const min_mm = Math.min(inner_mm, center_mm, outer_mm);
  const status = min_mm < 1.6 ? 'illegal' : min_mm < 3 ? 'replace' : min_mm < 4 ? 'plan' : 'ok';
  const wear_map = wearMap(inner_mm, center_mm, outer_mm);
  return { inner_mm, center_mm, outer_mm, min_mm, status, wear_pattern: wear_map.wear_pattern, wear_map };
}

// Igual que report_summary del backend (backend/app/rules.py): recomendación por eje.
const SEVERITY = ['illegal', 'replace', 'plan', 'unknown', 'ok'];
const worst = (statuses) => statuses.reduce((a, b) => (SEVERITY.indexOf(a) <= SEVERITY.indexOf(b) ? a : b), 'ok');
function summary(tyres, damages) {
  const status = Object.fromEntries(tyres.map(({ code, depth }) => [code, depth?.status ?? 'unknown']));
  const front = worst([status.dd, status.di]), rear = worst([status.td, status.ti]);
  const axles = { delantero: front, trasero: rear };
  const change = Object.keys(axles).filter((axle) => ['illegal', 'replace'].includes(axles[axle]));
  const plan = Object.keys(axles).filter((axle) => axles[axle] === 'plan');
  let headline = change.length === 2 ? 'Cambiar los cuatro neumáticos'
    : change.length ? `Cambiar el eje ${change[0]}`
    : plan.length ? 'Planificar el cambio ' + (plan.length === 2 ? 'de los cuatro neumáticos' : `del eje ${plan[0]}`)
    : front === 'ok' && rear === 'ok' ? 'Neumáticos en buen estado' : 'Revisión de neumáticos incompleta';
  if ([front, rear].includes('illegal')) headline += ' (por debajo del mínimo legal)';
  return { worst_tyre_status: worst(Object.values(status)), damages_count: damages.length, headline };
}

// Inspecciones de ejemplo de esta mañana para que el inicio no salga vacío en la demo.
const at = (hour, minute) => new Date(new Date().setHours(hour, minute, 0, 0)).toISOString();
const examples = [
  { id: 'demo-1', plate: '4821KLM', make: 'Renault', model: 'Clio', status: 'confirmed', created_at: at(9, 12), report_url: '/r/demo-4821KLM' },
  { id: 'demo-2', plate: '7305JHB', make: 'Toyota', model: 'Corolla', status: 'ready_for_review', created_at: at(10, 47), report_url: null },
];
// Lo que da el flanco de cada rueda de ejemplo: medida, marca y DOT (la trasera izquierda, de hace 9 años y con
// grietas que el mecánico ha confirmado en la revisión).
const demoSpec = (raw_text, brand, model, week, year) => ({
  raw_text, brand, model, dot: { week, year, age_years: new Date().getFullYear() - year },
});
reports.set('demo-4821KLM', {
  plate: '4821KLM', country: 'ES', date: new Date().toISOString().slice(0, 10), odometer_km: 84512,
  order_number: 'OR-0042', centre: 'RODI Lleida',
  vehicle: { make: 'Renault', model: 'Clio', year: 2018, color: 'blue', body_type: 'hatchback' }, // carrocería: en el backend la decide Gemini con el vídeo
  tyres: [['di', [5.1, 5.4, 5.2]], ['dd', [4.9, 6.2, 5.0]], ['ti', [2.1, 3.4, 2.3]], ['td', [2.0, 3.1, 3.3]]]
    .map(([code, depth]) => ({
      code, depth: tread(depth),
      spec: code === 'ti' ? demoSpec('195/55R16 87H', 'Michelin', 'Energy Saver', 46, new Date().getFullYear() - 9)
        : demoSpec('195/55R16 87H', 'Continental', 'EcoContact 6', 12, 2023),
      sidewall_condition: code === 'ti' ? { status: 'warning', findings: [{ type: 'crack', severity: 'low' }] } : null,
    })),
  // Daños de ejemplo para el coche 3D del informe (en el backend, las capturas llegan firmadas en evidence.url).
  damages: [
    // description_generated: la frase sale de tipo, pieza y zona, así se traduce al idioma de la app (como en el backend).
    { id: 'd1', part: 'front_bumper', type: 'scratch', severity: null, location: 'lower_area', description: 'Rayada en el parachoques delantero, en la parte baja.', description_generated: true, description_type: 'scratch', description_location: 'lower_area', evidence: null },
    { id: 'd2', part: 'rear_left_door', type: 'dent', severity: null, location: 'center', description: 'Abolladura en la puerta trasera izquierda.', description_generated: true, description_type: 'dent', description_location: 'center', evidence: null },
    { id: 'd3', part: 'taillight_right', type: 'broken_part', severity: null, location: 'center', description: 'Piloto trasero derecho roto.', description_generated: true, description_type: 'broken_part', description_location: 'center', evidence: null },
  ],
  technician: { name: 'Gaizka' },
});
const demo = reports.get('demo-4821KLM');
// Preferencia de cambio del cliente (una flota que cambia a 5 mm): el front traduce el aviso con estos datos.
reports.set('demo-4821KLM', { ...demo, summary: { ...summary(demo.tyres, demo.damages),
  customer_threshold: { threshold_mm: 5, tyres: ['dd', 'ti', 'td'],
    message: 'Según tu preferencia de cambio a 5 mm, conviene cambiar: delantera derecha, trasera izquierda y trasera derecha.' } } });

function refreshStatus(inspection) {
  const done = inspection.tyres.every((tyre) => tyre.analysis_status === 'done')
    && inspection.video?.analysis_status === 'done';
  if (done && inspection.status === 'draft') inspection.status = 'ready_for_review';
}

// Simula que el backend termina de analizar un rato después de recibir el archivo: se apunta cuándo
// estará listo y `settle` lo resuelve en la siguiente consulta (sin temporizadores, aguanta recargas).
function analyse(target) {
  target.analysis_status = 'analysing';
  target.ready_at = Date.now() + ANALYSIS_MS;
}

function settle(inspection) {
  const due = (target) => target?.analysis_status === 'analysing' && target.ready_at <= Date.now();
  for (const tyre of inspection.tyres.filter(due)) {
    // Los mm ya no salen de la foto: los mide el pie de rey. El DOT lo lee la IA (aviso dot_from_ai); en la
    // trasera derecha esa cara no tiene fecha (dot_not_found) y en la delantera derecha la foto sale borrosa.
    const withDot = tyre.code !== 'td';
    tyre.spec = withDot
      ? { raw_text: '205/55 R16 91V DOT 3423', dot: { week: 34, year: 2023, age_years: 3.3 } }
      : { raw_text: '205/55 R16 91V', dot: null };
    tyre.analyses = (tyre.analyses ?? 0) + 1; // al repetir las fotos ya no sale borrosa
    tyre.warnings = [withDot ? 'dot_from_ai' : 'dot_not_found',
      ...(tyre.code === 'dd' && tyre.analyses === 1 ? ['low_quality_image'] : [])];
    // La IA marca algo en el flanco de la trasera izquierda: el mecánico lo confirma o descarta en la revisión.
    tyre.sidewall_condition = tyre.code === 'ti'
      ? { status: 'warning', findings: [{ type: 'crack', severity: 'low', description: 'Cuarteado leve en el flanco' }] }
      : { status: 'ok', findings: [] };
    tyre.analysis_status = 'done';
  }
  if (due(inspection.video)) {
    inspection.damages = [{
      id: 'dmg_example', part: 'front_bumper', type: 'scratch', severity: 'low',
      description: 'Rayadura en el parachoques delantero', confidence: 0.81, confirmed: false,
    }];
    inspection.video.analysis_status = 'done';
  }
  refreshStatus(inspection);
}

function fail(message, status, code) {
  throw Object.assign(new Error(message), { status, code });
}

const routes = [
  ['POST', /^\/inspections$/, (_, { plate, country = 'ES', owner_dni, owner_email, owner_name, owner_phone, make, model, color, year,
    odometer_km, threshold_mm, assigned_to, review_mode = 'semi_manual' }) => {
    // Matrícula nueva: se da de alta con los datos del formulario (el DNI no se devuelve nunca).
    // Lo vacío no borra nada; la preferencia de cambio sí se guarda aunque venga a null (= mínimo legal).
    const given = Object.fromEntries(Object.entries({ make, model, color, year, owner_dni, owner_email, owner_name, owner_phone })
      .filter(([, value]) => value != null));
    if (threshold_mm !== undefined) given.threshold_mm = threshold_mm;
    if (!customers[plate] && make) customers[plate] = { model: null, ...given };
    else if (customers[plate]) Object.assign(customers[plate], given); // ficha comprobada: se guarda lo cambiado
    const customer = customers[plate] ?? {};
    if (odometer_km != null && customers[plate]) customers[plate].last_visit = { odometer_km, date: new Date().toISOString().slice(0, 10) };
    inspections[plate] = {
      id: crypto.randomUUID(),
      status: 'draft',
      created_at: new Date().toISOString(),
      vehicle: { plate, country, make: customer.make ?? null, model: customer.model ?? null, color: customer.color ?? null, year: customer.year ?? null },
      history: customer.history ?? [],
      threshold_mm: customer.threshold_mm ?? 1.6,
      review_mode, // 'semi_manual' (foto de la banda + pie de rey) o 'automatic' (vídeo de la banda con la linterna)
      odometer_km: odometer_km ?? null,
      tyres: codes.map((code) => ({
        code, photos: { sidewall: null, tread: null }, analysis_status: 'pending', spec: null, depth: null, evidence: [],
        sidewall_condition: null, sidewall_review: null, warnings: [],
      })),
      video: null,
      damages: [],
      report: null,
      // Recepción la asigna a un mecánico: la inspección es suya y se apunta quién la registró.
      technician: (() => { const who = assigned_to ? technicians.find((item) => item.id === assigned_to) : technician;
        if (assigned_to && (who?.workshop_id ?? 'lleida') !== workshop.id) fail('Ese mecánico es de otro centro.');
        return who && { id: who.id, name: who.name }; })(),
      workshop_id: workshop.id,
      received_by: assigned_to && technician ? { id: technician.id, name: technician.name } : null,
    };
    return inspections[plate];
  }],
  ['GET', /^\/vehicles\/([^/]+)\/inspection$/, (inspection) => inspection],
  ['POST', /^\/vehicles\/([^/]+)\/tyres\/(dd|di|td|ti)\/(sidewall|tread)$/, (inspection, _, code, view) => {
    const tyre = inspection.tyres.find((item) => item.code === code);
    const photo = { id: crypto.randomUUID(), url: null };
    tyre.photos[view] = photo;
    if (tyre.photos.sidewall && tyre.photos.tread) analyse(tyre);
    return { photo_id: photo.id };
  }],
  // Transcripción simulada del dictado: devuelve las medidas de ejemplo de esa rueda.
  ['POST', /^\/vehicles\/([^/]+)\/tyres\/(dd|di|td|ti)\/caliper$/, async (_, __, code) => {
    await wait(1200);
    const [inner_mm, center_mm, outer_mm] = depths[code];
    return { inner_mm, center_mm, outer_mm, transcript: `interior ${inner_mm}, centro ${center_mm}, exterior ${outer_mm}` };
  }],
  // Revisión automática: la foto del testigo de una ranura da sus mm (aquí, los de ejemplo de esa zona con un
  // poco de error). La primera ranura hace de foto de la banda.
  ['POST', /^\/vehicles\/([^/]+)\/tyres\/(dd|di|td|ti)\/groove-photo$/, async (inspection, data, code) => {
    await wait(700);
    const groove = Number(data.get('groove'));
    const tyre = inspection.tyres.find((item) => item.code === code);
    if (groove === 1) {
      tyre.photos.tread = { id: crypto.randomUUID(), url: null };
      if (tyre.photos.sidewall) analyse(tyre);
    }
    const [inner, center, outer] = depths[code];
    const mm = Math.round(([inner, center, center, outer][groove - 1] + [0.2, -0.1, 0.1, -0.2][groove - 1]) * 10) / 10;
    // La ranura 2 sale poco segura (pocos px entre la base y el canto): el prior de la rueda la acerca a las otras.
    const doubtful = groove === 2 ? { depth_mm: Math.round((mm + 1.8) * 10) / 10, sigma_mm: 1.9, confidence: 'low' } : {};
    return { groove, ...groovePhoto(mm), ...doubtful, frame_path: `${inspection.plate}/${inspection.id}/${code}/groove-${groove}-mock.jpg` };
  }],
  ['POST', /^\/vehicles\/([^/]+)\/tyres\/(dd|di|td|ti)\/evidence$/, (inspection, data, code) => {
    const tyre = inspection.tyres.find((item) => item.code === code);
    const zone = data.get('zone');
    const photo = { zone, photo_id: crypto.randomUUID() };
    tyre.evidence = [...(tyre.evidence ?? []).filter((item) => item.zone !== zone), photo];
    return { photo_id: photo.photo_id };
  }],
  ['POST', /^\/vehicles\/([^/]+)\/video$/, (inspection) => {
    inspection.video = { id: crypto.randomUUID(), analysis_status: 'pending' };
    analyse(inspection.video);
    return { video_id: inspection.video.id };
  }],
  ['PATCH', /^\/vehicles\/([^/]+)\/tyres\/(dd|di|td|ti)$/, (inspection, { depth, source = 'manual', grooves }, code) => {
    const tyre = inspection.tyres.find((item) => item.code === code);
    // Fotos de las ranuras: método, confianza (media si el técnico movió alguna línea) y las ranuras.
    const estimate = source === 'photo_auto'
      ? { method: 'twi_photo', confidence_label: grooves?.some((g) => g.adjusted) ? 'medium' : 'high', grooves }
      : source === 'video_auto' ? tyre.depth?.estimate : undefined; // «Siguiente» sin tocar los mm del vídeo
    tyre.depth = { ...tread([depth.inner_mm, depth.center_mm, depth.outer_mm]), source, ...(estimate && { estimate }) };
    return tyre;
  }],
  // El mecánico confirma (sale en el informe) o descarta lo que la IA vio en el flanco.
  ['PATCH', /^\/vehicles\/([^/]+)\/tyres\/(dd|di|td|ti)\/spec$/, (inspection, { size, dot }, code) => {
    const tyre = inspection.tyres.find((item) => item.code === code);
    const week = Number(dot?.slice(0, 2));
    if (dot && !(/^\d{4}$/.test(dot) && week >= 1 && week <= 53)) fail('DOT no válido: semana (01-53) y año, p. ej. 3423.', 422, 'invalid_dot');
    tyre.spec = { ...tyre.spec, source: 'manual', ...(size && { raw_text: size }),
      ...(dot && { dot: { week, year: 2000 + Number(dot.slice(2)), age_years: new Date().getFullYear() - 2000 - Number(dot.slice(2)) } }) };
    const drop = [...(size ? ['size_not_read'] : []), ...(dot ? ['dot_not_found', 'dot_from_ai'] : [])];
    tyre.warnings = (tyre.warnings ?? []).filter((warning) => !drop.includes(warning));
    return tyre;
  }],
  ['PATCH', /^\/vehicles\/([^/]+)\/tyres\/(dd|di|td|ti)\/sidewall$/, (inspection, { confirmed }, code) => {
    const tyre = inspection.tyres.find((item) => item.code === code);
    tyre.sidewall_review = confirmed ? 'confirmed' : 'dismissed';
    return tyre;
  }],
  ['PATCH', /^\/vehicles\/([^/]+)\/damages\/([^/]+)$/, (inspection, { status, confirmed, part, description, description_generated, description_type, description_location }, id) => {
    const damage = inspection.damages.find((item) => item.id === id) ?? fail('Daño no encontrado.');
    damage.review_status = status ?? (confirmed ? 'confirmed' : 'pending');
    damage.confirmed = damage.review_status === 'confirmed';
    if (part !== undefined) damage.part = part;
    if (description !== undefined) Object.assign(damage, { description, description_generated, description_type, description_location });
    return damage;
  }],
  ['POST', /^\/vehicles\/([^/]+)\/confirm$/, (inspection) => {
    if (inspection.status !== 'confirmed') {
      if (inspection.status !== 'ready_for_review') fail('La inspección aún no está lista.');
      const token = crypto.randomUUID();
      reports.set(token, {
        plate: inspection.vehicle.plate, country: inspection.vehicle.country ?? 'ES', date: new Date().toISOString().slice(0, 10),
        odometer_km: inspection.odometer_km ?? null, centre: workshop.name,
        vehicle: { make: inspection.vehicle.make, model: inspection.vehicle.model, color: inspection.vehicle.color, body_type: 'hatchback' },
        // Como el backend (report_tyre): el flanco solo si el mecánico lo ha confirmado.
        tyres: inspection.tyres.map(({ code, depth, spec, sidewall_condition, sidewall_review }) => ({
          code, depth, spec: spec ?? null, sidewall_condition: sidewall_review === 'confirmed' ? sidewall_condition : null,
        })),
        damages: inspection.damages.filter((damage) => damage.confirmed),
        summary: summary(inspection.tyres, inspection.damages.filter((damage) => damage.confirmed)),
        technician: inspection.technician,
      });
      inspection.status = 'confirmed';
      inspection.report = { public_url: '/r/' + token, pdf_url: null };
    }
    return inspection.report;
  }],
];

function identify(match) {
  const found = technicians.find(match) ?? fail('Tarjeta o PIN no reconocidos.');
  if ((found.workshop_id ?? 'lleida') !== workshop.id) fail(`Este técnico es de ${found.workshop}, no de ${workshop.name}.`, 403, 'other_workshop');
  // `centre` y no `workshop`: con ese nombre tapaba el centro elegido de arriba y el login fallaba siempre.
  const { id, name, username, employee_id, role, workshop: centre } = found;
  return { technician: { id, name, username, employee_id, role, workshop: centre } };
}

export async function mockRequest(path, { method = 'GET', body, technician: current, workshop: chosen } = {}) {
  await wait(300);
  technician = current;
  workshop = workshops.find((item) => item.id === chosen) ?? workshops[0];
  if (method === 'GET' && path === '/workshops') return workshops;
  if (method === 'GET' && path === '/workshops/current') return { ...workshop, source: chosen ? 'device' : 'default' };
  const emailRoute = path.match(/^\/inspections\/([^/]+)\/email$/);
  if (emailRoute) {
    const inspection = Object.values(inspections).find((item) => item.id === emailRoute[1] && item.status === 'confirmed');
    if (!inspection) fail('No se encontró el informe de esta inspección.', 404);
    if (method === 'POST') inspection.delivery = { status: 'sent', channel: 'email' };
    return { ...inspection.report, delivery: inspection.delivery };
  }
  if (path === '/auth/nfc') {
    // La cuenta de Auth0 es la del taller: la tarjeta se busca entre los técnicos, como en el backend.
    return identify((item) => item.nfc_uid === body.uid.toLowerCase());
  }
  if (path === '/auth/pin') return identify((item) => item.pin === body.pin);
  const vehicle = method === 'GET' && path.match(/^\/vehicles\/([^/]+)$/);
  if (vehicle) {
    const plate = decodeURIComponent(vehicle[1]);
    const customer = customers[plate] ?? fail('Matrícula no encontrada.', 404);
    const dni = customer.owner_dni ?? '';
    return { plate, make: customer.make, model: customer.model ?? null, color: customer.color ?? null, year: customer.year ?? null,
      owner_email: customer.owner_email ?? null, owner_name: customer.owner_name ?? null, owner_phone: customer.owner_phone ?? null,
      threshold_mm: customer.threshold_mm ?? null, last_visit: customer.last_visit ?? null,
      owner_dni_hint: dni ? '•'.repeat(Math.max(dni.length - 4, 0)) + dni.slice(-4) : null };
  }
  if (method === 'POST' && path === '/technicians') return register(body);
  if (method === 'GET' && path === '/technicians/staff') {
    receptionOnly();
    return technicians.filter((item) => (item.workshop_id ?? 'lleida') === workshop.id)
      .map(({ id, name, role, nfc_uid }) => ({ id, name, role, has_card: !!nfc_uid }));
  }
  const pinReset = method === 'PUT' && path.match(/^\/technicians\/([^/]+)\/pin$/);
  if (pinReset) {
    receptionOnly();
    const target = technicians.find((item) => item.id === pinReset[1] && (item.workshop_id ?? 'lleida') === workshop.id)
      ?? fail('Ese técnico no es de este centro.', 404, 'technician_not_found');
    if (!/^[0-9]{4,8}$/.test(body.pin ?? '')) fail('PIN de 4 a 8 cifras.');
    if (technicians.some((item) => item.pin === body.pin && item.id !== target.id)) fail('Ese PIN ya lo usa otro técnico. Elige otro.', 409, 'pin_taken');
    target.pin = body.pin; // shortcut: en memoria, como las tarjetas
    return { id: target.id, name: target.name };
  }
  const card = method === 'PUT' && path.match(/^\/technicians\/([^/]+)\/card$/);
  if (card) {
    receptionOnly();
    const target = technicians.find((item) => item.id === card[1] && (item.workshop_id ?? 'lleida') === workshop.id)
      ?? fail('Ese técnico no es de este centro.', 404, 'technician_not_found');
    const uid = body.nfc_uid.toLowerCase();
    if (technicians.some((item) => item.nfc_uid === uid && item.id !== target.id)) fail('Esa tarjeta ya está vinculada a otro técnico.', 409, 'card_taken');
    target.nfc_uid = uid; // shortcut: en memoria, se pierde al recargar (las altas sí van a localStorage)
    return { id: target.id, name: target.name, role: target.role, has_card: true };
  }
  if (method === 'GET' && path === '/technicians') {
    // Carga de hoy de cada mecánico, como el backend: en curso / hechos, y el más libre recomendado.
    const list = technicians.filter((item) => item.role === 'tecnico' && (item.workshop_id ?? 'lleida') === workshop.id).map(({ id, name }) => {
      const mine = Object.values(inspections).filter((item) => item.technician?.id === id);
      return { id, name, busy: mine.filter((item) => item.status !== 'confirmed').length, done: mine.filter((item) => item.status === 'confirmed').length };
    });
    const best = [...list].sort((a, b) => a.busy - b.busy || a.done - b.done)[0];
    return list.map((item) => ({ ...item, recommended: item === best }));
  }
  if (method === 'GET' && path === '/inspections') {
    // Solo las del técnico que pregunta (recepción ve todas); las de ejemplo son de Gaizka.
    const everyone = technicians.find((item) => item.id === technician?.id)?.role === 'recepcion';
    const created = Object.values(inspections).filter((item) => (item.workshop_id ?? 'lleida') === workshop.id
      && (everyone || item.technician?.id === technician?.id)).map((item) => ({
      id: item.id, plate: item.vehicle.plate, country: item.vehicle.country, make: item.vehicle.make, model: item.vehicle.model,
      status: item.status, created_at: item.created_at, report_url: item.report?.public_url ?? null,
      technician: item.technician, received: Boolean(item.received_by),
    }));
    return [...created.reverse(), ...(workshop.id === 'lleida' && (technician?.id === 'tec_1' || everyone) ? examples : [])];
  }
  const report = path.match(/^\/reports\/([^/]+)$/);
  if (report) {
    return reports.get(decodeURIComponent(report[1])) ?? fail('Informe no encontrado.');
  }
  for (const [verb, pattern, handler] of routes) {
    const match = path.match(pattern);
    if (verb !== method || !match) continue;
    if (verb === 'POST' && match[0] === '/inspections') {
      const created = handler(null, body);
      persist();
      return structuredClone(created);
    }
    const inspection = inspections[decodeURIComponent(match[1])] ?? fail('No hay inspección abierta para esa matrícula.');
    settle(inspection);
    const result = await handler(inspection, body, match[2], match[3]);
    settle(inspection);
    persist();
    return structuredClone(result);
  }
  fail('Ruta no implementada en el mock: ' + method + ' ' + path);
}
