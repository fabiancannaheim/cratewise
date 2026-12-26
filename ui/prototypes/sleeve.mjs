// B "Sleeve": covers and names lead. Two-line rows, generous type, the panel takes its colour from the cover.
import { added, art, energy, esc, genre, head, icon, kbps, key, spectrum, time, wave } from './kit.mjs'
const css = `
:root{--bg:#17141a;--ink:#f6f1ee;--mid:#b9b0b6;--low:#8f858d;--line:#2b2630;--up:#231f27}
body{background:var(--bg);color:var(--ink);font:14px/1.300 "Instrument Sans",sans-serif;display:grid;grid-template:1fr 84px/196px 1fr 408px}
nav{padding:22px 12px;display:flex;flex-direction:column;gap:1px}nav b{font-size:19px;font-weight:700;letter-spacing:-.02em;padding:0 10px 22px}
nav a{display:flex;align-items:center;gap:11px;height:36px;padding:0 10px;border-radius:9px;color:var(--mid);font-weight:500}nav a.on{background:var(--up);color:var(--ink)}nav em{margin-left:auto;font-style:normal;color:var(--low);font-size:13px}nav hr{border:0;height:16px}
main{padding:20px 20px 0 14px;overflow:hidden}
.top{display:flex;align-items:baseline;gap:12px}h1{font-size:34px;font-weight:650;letter-spacing:-.03em;line-height:1.100}.top span{color:var(--low);font-size:15px}
.fs{display:flex;gap:7px;margin:16px 0 12px;align-items:center}.f{height:34px;display:flex;align-items:center;gap:6px;padding:0 13px;border-radius:17px;background:var(--up);color:var(--mid);white-space:nowrap;font-weight:500}.f.set{background:var(--ink);color:#1d181f}.f.se{width:178px;color:var(--low)}
.r{display:grid;grid-template-columns:44px minmax(150px,1.700fr) minmax(104px,1fr) 48px 44px 36px 52px 62px;column-gap:13px;align-items:center;height:58px;padding:0 10px 0 7px;border-radius:12px}
.r.h{height:26px;color:var(--low);font-size:13px}.r .n{text-align:right}.r small{display:block;font-size:13px;color:var(--low)}.r p{font-weight:600;font-size:15px}.r img,.r .noart{width:44px;height:44px;border-radius:6px;background:var(--up);display:block}
.r.on{background:var(--tint)}.r.on small{color:#d5dadd}.k{display:inline-grid;place-items:center;width:38px;height:24px;border-radius:12px;font-weight:700;font-size:13px;color:#17141a}.bpm{font-size:17px;font-weight:600}
aside{grid-row:1/3;grid-column:3;position:relative;overflow:hidden;background:linear-gradient(var(--tint) 380px,color-mix(in oklab,var(--tint) 45%,#17141a));padding:0 24px}
aside>.hero{margin:0 -24px;height:330px;position:relative}.hero img{width:408px;height:330px}.hero:after{content:"";position:absolute;inset:55% 0 0;background:linear-gradient(transparent,var(--tint))}
.hero button{position:absolute;right:22px;bottom:-22px;width:60px;height:60px;border-radius:50%;background:var(--ink);color:#1d181f;display:grid;place-items:center;z-index:2}.hero u{position:absolute;right:16px;top:16px;width:34px;height:34px;border-radius:50%;background:#0008;display:grid;place-items:center}
aside h2{font-size:29px;font-weight:680;letter-spacing:-.025em;line-height:1.080;padding-right:74px}aside h4{font-size:16px;font-weight:500;color:#e2e6e8;margin-top:5px}
.nums{display:flex;justify-content:space-between;margin:20px 0 18px}.nums div{font-size:13px;color:#c9ced1}.nums b{display:block;font-size:23px;font-weight:650;color:var(--ink);line-height:1.150}
.tags{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:18px}.tags span{padding:6px 12px;border-radius:15px;background:#ffffff1f;font-weight:550}
.q{display:grid;grid-template-columns:104px 1fr;gap:14px;align-items:center;padding:13px 14px;border-radius:14px;background:#0003;margin-bottom:18px}.q b{font-weight:650}.q div{color:#d3d8da;font-size:13px}
h3{font-size:15px;font-weight:650;margin-bottom:9px}.sim{display:flex;gap:10px}.sim div{width:82px;font-size:13px;font-weight:550}.sim img{width:82px;height:82px;border-radius:8px;margin-bottom:6px}
.pb{grid-column:1/3;margin:0 14px 14px;background:var(--up);border-radius:18px;display:grid;grid-template-columns:210px 118px 1fr 44px;gap:18px;align-items:center;padding:0 16px 0 10px}.pb .now{display:flex;gap:11px;align-items:center}.pb img{width:50px;height:50px;border-radius:9px}.pb .c{display:flex;align-items:center;gap:15px;color:var(--mid)}.pb .c span{width:42px;height:42px;border-radius:50%;background:var(--ink);color:#1d181f;display:grid;place-items:center}`
export default (d) => {
  const t = d.sel
  const nav = [['library', 'Library'], ['playlists', 'Playlists'], ['genres', 'Genres'], ['overview', 'Overview'], 0, ['copies', 'Duplicates', 13], ['issues', 'Issues', 22], ['review', 'Review', 19], ['history', 'History']]
  return `${head('Sleeve', 'family=Instrument+Sans:wght@400..700', css)}<body style="--tint:${d.tint ?? '#5a3340'}">
<nav><b>Cratewise</b>${nav.map((x, k) => (x ? `<a class="${k ? '' : 'on'}">${icon(x[0], 18)}${x[1]}${x[2] ? `<em>${x[2]}</em>` : ''}</a>` : '<hr>')).join('')}<span style="flex:1"></span><a>${icon('settings', 18)}Settings</a></nav>
<main><div class="top"><h1>Library</h1><span>${d.total} tracks</span></div>
<div class="fs"><span class="f se">${icon('search', 15)}Search</span><span class="f set">116–128 BPM ${icon('x', 13)}</span>${['Key', 'Genre', 'Mood', 'Sound', 'More'].map((x) => `<span class="f">${x}${icon('down', 13)}</span>`).join('')}</div>
<div class="r h"><span></span><span>Title</span><span>Genre</span><span class="n">BPM</span><span>Key</span><span>Energy</span><span class="n">Length</span><span class="n">File</span></div>
${d.tracks.slice(0, 12).map((x) => `<div class="r ${x.id === t.id ? 'on' : ''}">${art(d, x, 120)}<div><p class="el">${esc(x.title)}</p><small class="el">${esc(x.artist)}${x.mix ? ` · ${esc(x.mix)}` : ''}</small></div><div><div class="el">${esc(genre(x))}</div><small class="el">${[esc(x.label), x.year].filter(Boolean).join(', ')}</small></div><span class="n bpm">${x.bpm?.toFixed(0)}</span><span class="k" style="background:${key(x.key_camelot)}">${x.key_camelot ?? ''}</span>${energy(x)}<span class="n" style="color:var(--mid)">${time(x.duration_s)}</span><div class="n">${x.ext.toUpperCase()}<small>${kbps(x)}</small></div></div>`).join('')}</main>
<aside><div class="hero">${art(d, t, 500)}<u>${icon('x', 17)}</u><button>${icon('pause', 26)}</button></div><h2>${esc(t.title)}</h2><h4>${esc(t.artist)}${t.mix ? ` · ${esc(t.mix)}` : ''}</h4>
<div class="nums"><div><b>${t.bpm.toFixed(1)}</b>BPM</div><div><b style="color:${key(t.key_camelot)}">${t.key_camelot}</b>Key</div><div><b>${(t.energy * 10).toFixed(1)}</b>Energy</div><div><b>${t.lufs.toFixed(1)}</b>Loudness</div><div><b>${t.year}</b>Year</div></div>
<div class="tags"><span>${esc(genre(t))}</span><span>Warm</span><span>Sunset</span><span>Warm-up</span></div>
<div class="q">${spectrum(104, 44, '#ffffff66')}<div><b style="color:var(--ink);font-size:15px">Sounds as good as it claims</b><br>Full range up to ${(t.cutoff_hz / 1000).toFixed(1)} kHz, ready for the club</div></div>
<h3>Sounds like</h3><div class="sim">${d.like.slice(0, 4).map((x) => `<div>${art(d, x, 200)}<p class="el">${esc(x.title)}</p></div>`).join('')}</div></aside>
<div class="pb"><div class="now">${art(d, t, 120)}<div><p class="el" style="font-weight:650">${esc(t.title)}</p><div class="el" style="color:var(--low)">${esc(t.artist)}</div></div></div><div class="c">${icon('prev', 18)}<span>${icon('pause', 19)}</span>${icon('next', 18)}</div>${wave(d.waves[t.id], 560, 48, { bar: 3, gap: 2, played: 0.34 }).replace('width="560"', 'width="100%"')}<span style="color:var(--mid)">${time(t.duration_s)}</span></div>`
}
