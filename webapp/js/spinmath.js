// Wheel geometry (pure functions, no DOM). Angles are in degrees, measured clockwise from the top, where the pointer is.
export const polar = (cx, cy, r, deg) => { const a = ((deg - 90) * Math.PI) / 180; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; };

export function segmentPath(cx, cy, r, i, n) {
  const a0 = (i * 360) / n, a1 = ((i + 1) * 360) / n;
  const [x0, y0] = polar(cx, cy, r, a0), [x1, y1] = polar(cx, cy, r, a1);
  return `M${cx} ${cy} L${x0.toFixed(2)} ${y0.toFixed(2)} A${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1.toFixed(2)} ${y1.toFixed(2)} Z`;
}

// New total rotation that stops segment `idx` under the pointer (the server already chose idx; this only animates it).
// jitter in [-1, 1] moves the stop point inside the segment so it does not always stop on the exact middle.
export function landing(current, idx, n, jitter = 0, turns = 6) {
  const seg = 360 / n, mid = (idx + 0.5) * seg + Math.max(-1, Math.min(1, jitter)) * seg * 0.35;
  const desired = (((360 - mid) % 360) + 360) % 360, cur = ((current % 360) + 360) % 360;
  return current + ((desired - cur + 360) % 360) + 360 * turns;
}

export const segmentAtTop = (rotation, n) => Math.floor(((((360 - rotation) % 360) + 360) % 360) / (360 / n)) % n;

const esc = (v) => String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const trunc = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

// Wheel drawing: any number of segments; names, icons and colours come from the database (all text is escaped).
export function wheelSVG(prizes) {
  const n = Math.max(prizes.length, 1), R = 188, fs = n > 16 ? 15 : n > 10 ? 19 : 25, ts = n > 16 ? 8 : n > 10 ? 10 : 12.5, max = n > 16 ? 8 : n > 10 ? 10 : 13;
  let s = `<svg viewBox="0 0 400 400" xmlns="http://www.w3.org/2000/svg"><circle cx="200" cy="200" r="198" fill="#1a0f3d" stroke="#ffd76a" stroke-width="4"/>`;
  prizes.forEach((p, i) => {
    const mid = ((i + 0.5) * 360) / n, dim = p.sold_out ? ' opacity=".42"' : "";
    s += `<g${dim}><path d="${segmentPath(200, 200, R, i, n)}" fill="${esc(p.color)}" stroke="rgba(255,255,255,.4)" stroke-width="1.5"/>` +
      `<g transform="rotate(${mid} 200 200)"><text x="200" y="${200 - R * 0.82}" text-anchor="middle" font-size="${fs}">${esc(p.icon)}</text>` +
      `<text x="200" y="${200 - R * 0.63}" text-anchor="middle" font-size="${ts}" font-weight="700" fill="#fff" stroke="rgba(0,0,0,.45)" stroke-width="2.6" paint-order="stroke">${esc(trunc(p.name, max))}</text></g></g>`;
  });
  for (let i = 0; i < n; i++) s += `<circle cx="${(200 + 192 * Math.sin((i * 2 * Math.PI) / n)).toFixed(1)}" cy="${(200 - 192 * Math.cos((i * 2 * Math.PI) / n)).toFixed(1)}" r="3.2" fill="#ffd76a"/>`;
  return s + `<circle cx="200" cy="200" r="44" fill="#12082e" stroke="#ffd76a" stroke-width="3"/></svg>`;
}

