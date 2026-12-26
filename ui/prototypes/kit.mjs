export const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
export const time = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
export const key = (c) => `oklch(${c?.endsWith('B') ? 0.82 : 0.74} 0.13 ${(parseInt(c) * 30 + 140) % 360})`
export const art = (d, t, size) => (t.has_artwork ? `<img src="${d.base}/api/tracks/${t.id}/artwork?size=${size}" alt="">` : '<i class="noart"></i>')
export const kbps = (t) => (t.is_lossless ? `${t.bit_depth ?? 16}-bit` : t.bitrate_kbps)
export const genre = (t) => (Array.isArray(t.genre_names) ? t.genre_names[0] : (t.genre_names ?? t.genre_tag ?? '').split(/[,;]/)[0])
export const added = (i) => ['Today', 'Yesterday', '21 Dec', '18 Dec', '18 Dec', '9 Dec', '30 Nov', '12 Nov'][i % 8]

/** Three-band waveform as bars. */
export function wave({ n, d }, w, h, { bar = 2, gap = 1, colors = ['#3f7bff', '#ff9a3d', '#fff4dc'], played = 0, dim = 0.35, half = false } = {}) {
  const bars = Math.floor(w / (bar + gap))
  const paths = [['', '', ''], ['', '', '']]
  for (let i = 0; i < bars; i++) {
    const from = Math.floor((i * n) / bars), to = Math.max(from + 1, Math.floor(((i + 1) * n) / bars))
    const at = (band) => { let m = 0; for (let k = from; k < to; k++) m = Math.max(m, d[band * n + k]); return m / 255 }
    const levels = [at(1), at(2) * 0.8, at(3) * 0.6]
    levels.forEach((v, b) => {
      const y = Math.max(half ? 1 : 0.5, (v * h) / (half ? 1 : 2))
      paths[i / bars < played ? 0 : 1][b] += half ? `M${i * (bar + gap)} ${h - y}h${bar}v${y}h-${bar}z` : `M${i * (bar + gap)} ${h / 2 - y}h${bar}v${2 * y}h-${bar}z`
    })
  }
  const g = (p, o) => `<g opacity="${o}">${p.map((x, i) => `<path d="${x}" fill="${colors[i]}"/>`).join('')}</g>`
  return `<svg class="wave" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" preserveAspectRatio="none">${g(paths[0], 1)}${g(paths[1], played ? dim : 1)}</svg>`
}

const I = {
  library: '<path d="m16 6 4 14M12 6v14M8 8v12M4 4v16"/>', overview: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  playlists: '<path d="M21 15V6M12 12H3M16 6H3M12 18H3"/><circle cx="18.5" cy="15.5" r="2.5"/>', genres: '<circle cx="12" cy="12" r="3"/><circle cx="5" cy="6" r="2"/><circle cx="19" cy="7" r="2"/><circle cx="17" cy="19" r="2"/><path d="m7 7 3 3M17 8l-3 2M16 17l-2-3"/>',
  copies: '<rect x="8" y="8" width="14" height="14" rx="2"/><path d="M4 16a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2"/>', issues: '<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3M12 9v4M12 17h.01"/>',
  review: '<path d="m3 17 2 2 4-4M3 7l2 2 4-4M13 6h8M13 12h8M13 18h8"/>', history: '<path d="M3 12a9 9 0 1 0 9-9 9.700 9.700 0 0 0-6.700 2.700L3 8M3 3v5h5M12 7v5l4 2"/>', settings: '<path d="M20 7h-9M14 17H5"/><circle cx="17" cy="17" r="3"/><circle cx="7" cy="7" r="3"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.300-4.300"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>', down: '<path d="m6 9 6 6 6-6"/>', check: '<path d="M20 6 9 17l-5-5"/>', more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
  play: '<path d="M7 4v16l13-8z" fill="currentColor"/>', pause: '<path d="M7 4h3v16H7zM14 4h3v16h-3z" fill="currentColor"/>', prev: '<path d="M19 20 9 12l10-8zM5 19V5" fill="currentColor"/>', next: '<path d="m5 4 10 8-10 8zM19 5v14" fill="currentColor"/>', vol: '<path d="M11 5 6 9H2v6h4l5 4zM15.500 8.500a5 5 0 0 1 0 7"/>', plus: '<path d="M12 5v14M5 12h14"/>', columns: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18M15 3v18"/>', edit: '<path d="M21.200 6.800a2.800 2.800 0 0 0-4-4L3.800 16.200 2 22l5.800-1.800z"/>', folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-8l-2-3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z"/>',
}
export const icon = (n, size = 16) => `<svg class="ic" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.800" stroke-linecap="round" stroke-linejoin="round">${I[n]}</svg>`
export const energy = (t, color = 'currentColor') => { const v = Math.round((t.energy ?? 0) * 5); return `<span class="en" title="Energy">${[1, 2, 3, 4, 5].map((i) => `<i style="height:${3 + i * 2}px;background:${color};opacity:${i <= Math.max(1, v) ? 1 : 0.2}"></i>`).join('')}</span>` }
export const base = `*{box-sizing:border-box;margin:0;min-width:0}html,body{height:100%;overflow:hidden}body{-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums}button,input{font:inherit;color:inherit;background:none;border:0}img{display:block;object-fit:cover}.ic,.wave{display:block;flex:none}.el{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.en{display:inline-flex;align-items:flex-end;gap:2px;height:13px}.en i{width:3px;border-radius:1px}`
export const head = (title, fonts, css) => `<!doctype html><html lang="en"><meta charset="utf-8"><title>${title}</title><link rel="stylesheet" href="https://fonts.googleapis.com/css2?${fonts}&display=block"><style>${base}${css}</style>`
/** Fake spectrum: how far up the sound goes. */
export const spectrum = (w, h, color) => { let p = `M0 ${h}`; for (let x = 0; x <= w; x += 3) { const f = x / w; p += `L${x} ${(h * (0.12 + 0.55 * f ** 1.300 + 0.05 * Math.sin(x * 0.9) + (f > 0.93 ? (f - 0.93) * 6 : 0))).toFixed(1)}` } return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block"><path d="${p}L${w} ${h}z" fill="${color}"/></svg>` }
