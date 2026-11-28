// Mapa de calor del desgaste como anchor_wear_map de ai/tyres/tread_ai.py: 4 × 6, columnas de interior a exterior,
// 0 = nuevo (8 mm) y 1 = mínimo legal (1,6 mm). Para el mock y para informes anteriores al mapa de Eric.
const wear = (mm) => Math.min(Math.max((8 - mm) / (8 - 1.6), 0), 1);
export function wearPattern(inner, center, outer) {
  const d = 0.8;
  if (Math.max(inner, center, outer) - Math.min(inner, center, outer) < d) return 'uniform';
  if (center <= Math.min(inner, outer) - d) return 'center';
  if (Math.max(inner, outer) <= center - d) return 'both_edges';
  if (inner <= outer - d) return 'inner_edge';
  if (outer <= inner - d) return 'outer_edge';
  return 'patchy';
}
export function wearMap(inner, center, outer) {
  const row = Array.from({ length: 6 }, (_, col) => {
    const t = col / 5;
    return Math.round(wear(t <= 0.5 ? inner + (center - inner) * t * 2 : center + (outer - center) * (t - 0.5) * 2) * 100) / 100;
  });
  return { rows: 4, cols: 6, values: Array.from({ length: 4 }, () => [...row]), source: 'caliper', tyre_bbox: [0, 0, 1, 1],
    wear_pattern: wearPattern(inner, center, outer), warnings: [] };
}

