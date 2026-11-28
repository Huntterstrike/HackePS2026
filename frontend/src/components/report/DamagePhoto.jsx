import { useState } from 'react';

const ASPECT = 4 / 3; // ventana del recorte
const ZOOM = 3;       // la ventana mide ~3 veces el daño
const RING = 1.45;    // el óvalo, un poco más grande que el daño (círculo si el daño es más o menos cuadrado)

// Captura del daño recortada alrededor de él (las del vídeo son verticales y el daño queda pequeño) con un
// óvalo que lo rodea. bbox = [x, y, ancho, alto] en 0–1 sobre la foto entera. Sin bbox, la foto tal cual.
export default function DamagePhoto({ url, bbox, alt }) {
  const [size, setSize] = useState(null); // tamaño real de la foto, para recortar sin deformar
  let crop = null;
  if (size && bbox) {
    const [W, H] = size;
    const [bx, by, bw, bh] = [bbox[0] * W, bbox[1] * H, bbox[2] * W, bbox[3] * H];
    let cw = Math.max(bw * ZOOM, bh * ZOOM * ASPECT, W * 0.4);
    let ch = cw / ASPECT;
    if (ch > H) { ch = H; cw = ch * ASPECT; }
    if (cw > W) { cw = W; ch = cw / ASPECT; }
    const cx = bx + bw / 2;
    const cy = by + bh / 2;
    const ox = Math.min(Math.max(cx - cw / 2, 0), W - cw);
    const oy = Math.min(Math.max(cy - ch / 2, 0), H - ch);
    // Óvalo ajustado a la forma del daño, pero nunca más del doble de ancho que de alto (ni al revés).
    let ringW = bw * RING;
    let ringH = bh * RING;
    ringH = Math.max(ringH, ringW / 2);
    ringW = Math.max(ringW, ringH / 2);
    crop = {
      image: { width: (W / cw) * 100 + '%', left: (-ox / cw) * 100 + '%', top: (-oy / ch) * 100 + '%' },
      ring: { left: ((cx - ox) / cw) * 100 + '%', top: ((cy - oy) / ch) * 100 + '%', width: (ringW / cw) * 100 + '%', height: (ringH / ch) * 100 + '%' },
    };
  }
  return (
    <div className={'damage-photo' + (crop ? ' cropped' : '')}>
      <img src={url} alt={alt} style={crop?.image}
        onLoad={(event) => setSize([event.currentTarget.naturalWidth, event.currentTarget.naturalHeight])} />
      {crop && <span className="damage-ring" style={crop.ring} />}
    </div>
  );
}
