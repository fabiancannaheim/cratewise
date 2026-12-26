// C "Index": the filters are instruments that stay on screen (tempo, key wheel, genres). Navigation moves to the top.
import { art, energy, esc, genre, head, icon, kbps, key, spectrum, time, wave } from './kit.mjs'
const css = `
:root{--bg:#0d1524;--ink:#eaf0fa;--mid:#9fb0ca;--low:#7a8ba8;--line:#1f2b42;--up:#152038;--acc:#ff6a45}
body{background:var(--bg);color:var(--ink);font:14px/1.250 Geist,sans-serif;display:grid;grid-template:56px 1fr 72px/264px 1fr 348px}
header{grid-column:1/4;display:flex;align-items:center;gap:26px;padding:0 24px;border-bottom:1px solid var(--line);color:var(--mid)}header b{font-size:18px;font-weight:650;color:var(--ink);letter-spacing:-.02em;width:214px}header a.on{color:var(--ink);font-weight:600;box-shadow:0 20px 0 -18px var(--acc);height:56px;line-height:56px;box-shadow:inset 0 -2px var(--acc)}header em{font-style:normal;color:var(--low);margin-left:5px;font-size:13px}
.fil{padding:16px 20px 0 24px;border-right:1px solid var(--line);overflow:hidden}.fil h3{font-size:14px;font-weight:600;display:flex;justify-content:space-between;margin:18px 0 9px}.fil h3 span{font-weight:400;color:var(--mid)}
.s{display:flex;align-items:center;gap:9px;height:36px;border-bottom:1px solid var(--low);color:var(--low)}
.hist{display:flex;align-items:flex-end;gap:2px;height:50px}.hist i{flex:1;background:#33456a;border-radius:1px 1px 0 0}.hist i.on{background:var(--acc)}
.g{display:grid;grid-template-columns:1fr auto;height:27px;align-items:center;color:var(--mid);position:relative}.g u{position:absolute;left:0;bottom:1px;height:2px;background:#33456a}
main{padding:0 20px;overflow:hidden}.bar{display:flex;align-items:center;height:56px;gap:10px;color:var(--mid)}.bar b{font-size:21px;font-weight:600;color:var(--ink);letter-spacing:-.02em;margin-right:6px}.chip{display:flex;gap:6px;align-items:center;height:28px;padding:0 10px;border:1px solid #3a4c70;border-radius:3px;color:var(--ink)}
.r{display:grid;grid-template-columns:34px minmax(150px,1.500fr) minmax(90px,.8fr) 46px 34px 34px 44px 84px;column-gap:14px;height:40px;align-items:center;border-bottom:1px solid var(--line);color:var(--mid)}.r.h{height:28px;color:var(--low);font-size:13px}.r .n{text-align:right}.r b{font-weight:550;color:var(--ink)}.r img,.r .noart{width:30px;height:30px;background:var(--up);display:block}
.r.on{margin:0 -20px;padding:0 20px;background:#22304e;border-color:transparent}.r.on .n1{color:var(--acc)}
aside{border-left:1px solid var(--line);padding:22px 24px 0;overflow:hidden}aside h2{font-size:30px;font-weight:600;letter-spacing:-.035em;line-height:1.050;margin:16px 0 6px}.sm{display:flex;gap:14px}.sm>img{width:132px;height:132px}
dl{display:grid;grid-template-columns:84px 1fr;row-gap:0;margin-top:14px}dt,dd{padding:7px 0;border-top:1px solid var(--line);margin:0}dt{color:var(--low)}
.wl{margin-top:16px}aside h3{font-size:14px;font-weight:600;margin:16px 0 8px}.sim{display:grid;grid-template-columns:30px 1fr auto;gap:10px;align-items:center;height:37px;color:var(--mid)}.sim img{width:30px;height:30px}
footer{grid-column:1/4;border-top:1px solid var(--line);background:var(--up);display:grid;grid-template-columns:216px 1fr 60px 24px;gap:24px;align-items:center;padding:0 24px}footer .c{display:flex;gap:18px;align-items:center;color:var(--mid)}footer .c span{width:42px;height:42px;background:var(--acc);color:#0d1524;border-radius:50%;display:grid;place-items:center}`
function wheel(sel) {
  const p = (r, a) => [100 + r * Math.sin(a), 100 - r * Math.cos(a)].map((v) => v.toFixed(1)).join(' ')
  let s = ''
  for (const [l, r0, r1] of [['A', 38, 64], ['B', 66, 96]])
    for (let i = 1; i <= 12; i++) {
      const a0 = ((i - 0.5) / 12) * 2 * Math.PI + 0.02, a1 = ((i + 0.5) / 12) * 2 * Math.PI - 0.02, am = (a0 + a1) / 2, k = i + l
      const n = parseInt(sel), near = k === sel || (l === sel.slice(-1) && [1, 11].includes(Math.abs(i - n))) || (i === n && l !== sel.slice(-1))
      const [x, y] = p((r0 + r1) / 2, am).split(' ')
      s += `<path d="M${p(r0, a0)}L${p(r1, a0)}A${r1} ${r1} 0 0 1 ${p(r1, a1)}L${p(r0, a1)}A${r0} ${r0} 0 0 0 ${p(r0, a0)}z" fill="${key(k)}" opacity="${near ? 1 : 0.24}"/><text x="${x}" y="${+y + 4}" text-anchor="middle" font-size="12" font-weight="600" fill="${near ? '#0d1524' : '#c9d6ec'}">${k}</text>`
    }
  return `<svg viewBox="0 0 200 200" width="196" height="196" style="display:block;margin:auto">${s}</svg>`
}
export default (d) => {
  const t = d.sel
  const hist = Array.from({ length: 34 }, (_, i) => { const b = 88 + i * 1.800; return [b, 6 + 40 * Math.exp(-(((b - 122) / 9) ** 2)) + 10 * Math.exp(-(((b - 102) / 5) ** 2)) + (i % 3) * 3] })
  return `${head('Index', 'family=Geist:wght@400..700', css)}
<header><b>Cratewise</b><a class="on">Library</a><a>Playlists</a><a>Genres</a><a>Overview</a><span style="flex:1"></span><a>Duplicates<em>13</em></a><a>Issues<em>22</em></a><a>Review<em>19</em></a><a>History</a>${icon('settings', 18)}</header>
<div class="fil"><div class="s">${icon('search', 16)}Artist, title, label</div>
<h3>Tempo <span>116–128</span></h3><div class="hist">${hist.map(([b, h]) => `<i class="${b >= 116 && b <= 128 ? 'on' : ''}" style="height:${h}px"></i>`).join('')}</div>
<h3>Key <span>fits ${t.key_camelot}</span></h3>${wheel(t.key_camelot)}
<h3>Genre <span>all</span></h3>${[['Deep House', 18, 100], ['Tech House', 12, 70], ['Melodic House', 9, 52], ['Afro House', 8, 46], ['Techno', 8, 46], ['Slow House', 7, 40]].map(([g, n, w]) => `<div class="g">${g}<span>${n}</span><u style="width:${w}%"></u></div>`).join('')}
<h3>Mood <span>any</span></h3></div>
<main><div class="bar"><b>${d.total} tracks</b><span class="chip">116–128 BPM ${icon('x', 12)}</span><span class="chip">Fits ${t.key_camelot} ${icon('x', 12)}</span><span style="flex:1"></span>${icon('columns', 17)}</div>
<div class="r h"><span></span><span>Track</span><span>Genre</span><span class="n">BPM</span><span>Key</span><span>Energy</span><span class="n">Time</span><span class="n">File</span></div>
${d.tracks.slice(0, 18).map((x) => `<div class="r ${x.id === t.id ? 'on' : ''}">${art(d, x, 64)}<span class="el"><b class="n1">${esc(x.title)}</b>&nbsp; ${esc(x.artist)}</span><span class="el">${esc(genre(x))}</span><span class="n" style="color:var(--ink)">${x.bpm?.toFixed(1)}</span><span style="color:${key(x.key_camelot)};font-weight:650">${x.key_camelot ?? ''}</span>${energy(x)}<span class="n">${time(x.duration_s)}</span><span class="n">${x.ext.toUpperCase()} ${kbps(x)}</span></div>`).join('')}</main>
<aside><div class="sm">${art(d, t, 300)}<div style="color:var(--mid);display:grid;align-content:space-between"><div><div style="font-size:30px;font-weight:600;color:var(--ink)">${t.bpm.toFixed(1)}</div>BPM</div><div><div style="font-size:30px;font-weight:600;color:${key(t.key_camelot)}">${t.key_camelot}</div>Key</div></div></div>
<h2>${esc(t.title)}</h2><div style="color:var(--mid);font-size:16px">${esc(t.artist)}</div>
<dl><dt>Mix</dt><dd>${esc(t.mix) || '–'}</dd><dt>Label</dt><dd>${esc(t.label)}, ${t.year}</dd><dt>Genre</dt><dd>${esc(genre(t))}</dd><dt>Mood</dt><dd>Warm, sunset, warm-up</dd><dt>Sound</dt><dd>Full range to ${(t.cutoff_hz / 1000).toFixed(1)} kHz${spectrum(200, 26, '#33456a')}</dd><dt>Club check</dt><dd>Ready</dd></dl>
<h3>Sounds like</h3>${d.like.slice(0, 4).map((x) => `<div class="sim">${art(d, x, 64)}<div class="el"><span style="color:var(--ink)">${esc(x.title)}</span>&nbsp; ${esc(x.artist)}</div><span style="color:${key(x.key_camelot)};font-weight:650">${x.key_camelot}</span></div>`).join('')}</aside>
<footer><div class="c">${icon('prev', 18)}<span>${icon('pause', 19)}</span>${icon('next', 18)}</div>${wave(d.waves[t.id], 1000, 46, { bar: 2, gap: 1, played: 0.34 }).replace('width="1000"', 'width="100%"')}<span style="color:var(--mid)">0:16 / ${time(t.duration_s)}</span>${icon('vol', 18)}</footer>`
}
