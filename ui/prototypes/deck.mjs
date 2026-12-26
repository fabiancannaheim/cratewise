// A "Deck": the drawer becomes a full-width deck under the list. Dense, neutral, pro-audio.
import { added, art, energy, esc, genre, head, icon, kbps, key, spectrum, time, wave } from './kit.mjs'
const css = `
:root{--bg:#121314;--pane:#191b1c;--deck:#1f2224;--line:#2c3033;--ink:#eceeee;--mid:#a5abae;--low:#7f868a;--acc:#45d6c4}
body{background:var(--bg);color:var(--ink);font:13px/1 Archivo,sans-serif;font-stretch:92%;display:grid;grid-template:44px 1fr 316px/64px 1fr}
nav{grid-row:1/3;background:var(--pane);border-right:1px solid var(--line);display:flex;flex-direction:column;align-items:center;padding-top:10px;gap:2px}
nav b{width:30px;height:30px;border-radius:7px;background:var(--ink);color:var(--bg);display:grid;place-items:center;margin-bottom:10px}
nav a{width:58px;padding:7px 0 6px;border-radius:6px;display:grid;justify-items:center;gap:5px;color:var(--mid);font-size:11px;position:relative}
nav a.on{color:var(--ink);background:#2a2e30}nav a em{position:absolute;top:2px;right:2px;font-style:normal;font-size:11px;color:var(--ink);background:#3a4043;border-radius:8px;padding:2px 5px}
header{display:flex;align-items:center;gap:6px;padding:0 12px;background:var(--pane);border-bottom:1px solid var(--line)}
.s{display:flex;align-items:center;gap:8px;width:230px;height:28px;padding:0 9px;background:var(--bg);border-radius:5px;color:var(--low);margin-right:8px}
.f{height:28px;display:flex;align-items:center;gap:5px;padding:0 9px;border-radius:5px;color:var(--mid)}.f.set{background:#2e3335;color:var(--ink)}.f.set .ic{color:var(--mid)}
.sp{flex:1}.cnt{color:var(--mid);margin-right:6px}.cnt b{color:var(--ink);font-weight:600}
main{overflow:hidden}
.r{display:grid;grid-template-columns:30px 26px 148px minmax(120px,1.300fr) 112px 118px 46px 44px 38px 44px 46px 44px 26px 40px 118px 112px 62px;align-items:center;height:28px;padding:0 12px 0 4px;column-gap:8px;color:var(--mid)}
.r.h{height:26px;font-size:12px;color:var(--low);border-bottom:1px solid var(--line)}.r .n{text-align:right}.r .t{color:var(--ink);font-weight:550}
.r img,.r .noart{width:22px;height:22px;border-radius:2px;background:#303538;display:block}
.r:nth-child(even){background:#151718}.r.on{background:#143a37;color:#c9dedb;box-shadow:inset 3px 0 var(--acc)}.r .p{color:var(--acc);display:grid;place-items:center}
.k{font-weight:700}.ok{color:var(--low)}
.deck{grid-column:1/3;background:var(--deck);border-top:1px solid #3a4043;display:grid;grid-template-columns:232px 1fr 300px;grid-template-rows:116px 1fr;column-gap:20px;padding:14px 18px 12px 14px}
.cov{grid-row:1/3}.cov img{width:232px;height:232px;border-radius:4px}.cov div{display:flex;gap:6px;margin-top:10px;align-items:center;color:var(--mid)}
.wavebox{grid-column:2/4;display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:16px}
.pl{width:52px;height:52px;border-radius:50%;background:var(--acc);color:#06211e;display:grid;place-items:center}.tr{display:flex;align-items:center;gap:14px;color:var(--mid)}
.info{padding-top:12px;display:grid;grid-template-columns:1.150fr 1fr;gap:22px}
h1{font-size:26px;font-weight:680;line-height:1.100;letter-spacing:-.01em}h2{font-size:14px;font-weight:500;color:var(--mid);margin-top:6px}
.big{display:flex;gap:26px;margin-top:20px}.big div{color:var(--low);font-size:12px}.big b{display:block;font-size:25px;font-weight:620;color:var(--ink);margin-bottom:6px}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:16px}.tags span{padding:5px 9px;border-radius:4px;background:#2e3335;color:var(--ink)}.tags .add{background:none;color:var(--mid);box-shadow:inset 0 0 0 1px #3a4043}
.ck{display:grid;grid-template-columns:18px 1fr;row-gap:10px;column-gap:8px;line-height:1.300;color:var(--mid)}.ck b{color:var(--ink);font-weight:600}.ck .ic{color:#7fd39a;margin-top:1px}
.sim{padding-top:12px}.sim h3,.info h3{font-size:12px;font-weight:600;color:var(--low);margin-bottom:9px}.sim .s2{display:grid;grid-template-columns:30px 1fr 34px 30px;gap:9px;align-items:center;height:33px;color:var(--mid)}.sim img{width:30px;height:30px;border-radius:2px}.sim p{color:var(--ink);font-weight:550;margin-bottom:4px}`
export default (d) => {
  const t = d.sel
  const nav = [['library', 'Library'], ['overview', 'Overview'], ['playlists', 'Playlists'], ['genres', 'Genres'], ['copies', 'Duplicates', 13], ['issues', 'Issues', 22], ['review', 'Review', 19], ['history', 'History']]
  return `${head('Deck', 'family=Archivo:wdth,wght@75..100,400..700', css)}
<nav><b>${icon('library', 17)}</b>${nav.map(([i, l, n], k) => `<a class="${k ? '' : 'on'}">${icon(i, 18)}${l}${n ? `<em>${n}</em>` : ''}</a>`).join('')}<span class="sp"></span><a style="margin-bottom:8px">${icon('settings', 18)}Settings</a></nav>
<header><div class="s">${icon('search', 14)}Search the library</div>
<span class="f set">Tempo 116–128 ${icon('x', 12)}</span>${['Key', 'Genre', 'Mood', 'Format', 'Sound', 'Year', 'More'].map((x) => `<span class="f">${x}${icon('down', 12)}</span>`).join('')}
<span class="sp"></span><span class="cnt"><b>${d.total}</b> tracks</span><span class="f">${icon('columns', 15)}Columns</span></header>
<main><div class="r h"><span></span><span></span><span>Artist</span><span>Title</span><span>Mix</span><span>Waveform</span><span class="n">BPM</span><span>Key</span><span>Energy</span><span class="n">Length</span><span>Format</span><span class="n">Quality</span><span></span><span class="n">Year</span><span>Label</span><span>Genre</span><span class="n">Added</span></div>
${d.tracks.slice(0, 18).map((x, i) => `<div class="r ${x.id === t.id ? 'on' : ''}"><span class="p">${x.id === t.id ? icon('pause', 12) : ''}</span>${art(d, x, 64)}<span class="el">${esc(x.artist)}</span><span class="el t">${esc(x.title)}</span><span class="el">${esc(x.mix)}</span>${wave(d.waves[x.id], 118, 20, { bar: 1, gap: 1 })}<span class="n" style="color:var(--ink)">${x.bpm?.toFixed(1)}</span><span class="k" style="color:${key(x.key_camelot)}">${x.key_camelot ?? ''}</span>${energy(x)}<span class="n">${time(x.duration_s)}</span><span>${x.ext.toUpperCase()}</span><span class="n">${kbps(x)}</span><span class="ok">${icon('check', 14)}</span><span class="n">${x.year ?? ''}</span><span class="el">${esc(x.label)}</span><span class="el">${esc(genre(x))}</span><span class="n">${added(i)}</span></div>`).join('')}</main>
<section class="deck"><div class="cov">${art(d, t, 500)}<div>${icon('edit', 15)}Edit&nbsp;&nbsp;&nbsp;${icon('folder', 15)}Show file&nbsp;&nbsp;&nbsp;${icon('more', 16)}</div></div>
<div class="wavebox"><div class="tr">${icon('prev', 18)}<span class="pl">${icon('pause', 22)}</span>${icon('next', 18)}</div>${wave(d.waves[t.id], 900, 104, { bar: 2, gap: 1, played: 0.34 }).replace('width="900"', 'width="100%"')}<div style="display:grid;gap:10px;justify-items:end;color:var(--mid)"><b style="font-size:19px;color:var(--ink)">0:16</b>${time(t.duration_s)}${icon('vol', 18)}</div></div>
<div class="info"><div><h1 class="el">${esc(t.title)}</h1><h2>${esc(t.artist)}${t.mix ? ` · ${esc(t.mix)}` : ''} · ${esc(t.label)} · ${t.year}</h2>
<div class="big"><div><b>${t.bpm.toFixed(1)}</b>BPM</div><div><b style="color:${key(t.key_camelot)}">${t.key_camelot}</b>Key</div><div><b>${(t.energy * 10).toFixed(1)}</b>Energy</div><div><b>${t.lufs.toFixed(1)}</b>Loudness</div></div>
<div class="tags"><span>${esc(genre(t))}</span><span>Warm</span><span>Sunset</span><span>Warm-up</span><span class="add">Add label</span></div></div>
<div><h3>Sound check</h3>${spectrum(230, 40, '#4b5357')}<div class="ck" style="margin-top:12px">${icon('check')}<span><b>Full range</b>, sound up to ${(t.cutoff_hz / 1000).toFixed(1)} kHz</span>${icon('check')}<span><b>Ready for the club</b>, bass holds in mono, no clicks</span>${icon('check')}<span><b>Best copy you own</b>, ${t.ext.toUpperCase()} ${kbps(t)}</span></div></div></div>
<div class="sim"><h3>Sounds like</h3>${d.like.slice(0, 4).map((x) => `<div class="s2">${art(d, x, 64)}<div><p class="el">${esc(x.title)}</p><div class="el">${esc(x.artist)}</div></div><span>${x.bpm.toFixed(0)}</span><span class="k" style="color:${key(x.key_camelot)}">${x.key_camelot}</span></div>`).join('')}</div></section>`
}
