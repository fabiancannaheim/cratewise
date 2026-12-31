// Draws the new genre maps with the graphics chip (WebGL 2, no library), in three looks: circles of light, a space to fly
// through, and islands in a dark sea. The songs keep their buffer; all that moves is worked out in the shaders.
import { always } from '../space/gl'

export type Rgb = [number, number, number]
export type Look = 'glow' | 'space' | 'islands'
export type Eye = { at: [number, number, number]; far: number; yaw: number; pitch: number }
export type View = { m: Float32Array; right: number[]; up: number[]; from: number[]; w: number; h: number; scale: number }
export type Scene = { look: Look; view: View; dpr: number; time: number; light: boolean; bg: Rgb; ink: Rgb; morph: number; rise: number; mine: number; /** How wide the ground a song raises. */ wide: number }

const F = 1 / Math.tan((36 * Math.PI) / 360)

/** The eye looks at `at` from `far` away. Turned by nothing it looks straight down on the flat maps. */
export function look(e: Eye, w: number, h: number): View {
  const [sy, cy, sp, cp] = [Math.sin(e.yaw), Math.cos(e.yaw), Math.sin(e.pitch), Math.cos(e.pitch)]
  const back = [sy * cp, sp, cy * cp]
  const right = [cy, 0, -sy]
  const up = [-sy * sp, cp, -cy * sp]
  const from = e.at.map((v, i) => v + back[i] * e.far)
  const dot = (a: number[]) => a[0] * from[0] + a[1] * from[1] + a[2] * from[2]
  const [n, f] = [e.far / 60, e.far * 12]
  const rows = [[...right.map((v) => (v * F * h) / w), (-dot(right) * F * h) / w], [...up.map((v) => v * F), -dot(up) * F], [...back.map((v) => (v * (f + n)) / (n - f)), (-dot(back) * (f + n)) / (n - f) + (2 * f * n) / (n - f)], [...back.map((v) => -v), dot(back)]]
  const m = new Float32Array(16)
  rows.forEach((r, i) => r.forEach((v, j) => (m[j * 4 + i] = v)))
  return { m, right, up, from, w, h, scale: (F * h) / 2 }
}
/** Where a point is on the screen, and how far away. Size there = radius * scale / distance. */
export function onScreen(v: View, p: ArrayLike<number>, i = 0): [number, number, number] {
  const [x, y, z] = [p[i], p[i + 1], p[i + 2]]
  const m = v.m
  const w = m[3] * x + m[7] * y + m[11] * z + m[15]
  return [((m[0] * x + m[4] * y + m[8] * z + m[12]) / w + 1) * 0.5 * v.w, (1 - (m[1] * x + m[5] * y + m[9] * z + m[13]) / w) * 0.5 * v.h, w]
}

const COMMON = `#version 300 es
precision highp float; precision highp int;
uniform mat4 cam; uniform vec3 right, up, bg, ink; uniform float time, morph, rise, mine, lightness, scale, dpr, space, isle, wide; uniform vec2 screen;
float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1., 0.)), f.x), mix(hash(i + vec2(0., 1.)), hash(i + vec2(1., 1.)), f.x), f.y); }
float cloud(vec2 p) { return .5 * noise(p) + .3 * noise(p * 2.1 + 7.) + .2 * noise(p * 4.3 + 19.); }
`
const DUST_V = `${COMMON} out vec2 at; void main() { vec2 p = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.; at = p; gl_Position = vec4(p, 0., 1.); }`
const DUST_F = `${COMMON} in vec2 at; out vec4 color;
void main() {
  vec2 p = gl_FragCoord.xy / dpr;
  float d = length(at * vec2(1., .8));
  vec3 c = mix(bg * mix(1.35, 1.0, lightness), bg * mix(.62, .955, lightness), smoothstep(0., 1.3, d));
  if (lightness < .5) { vec2 cell = floor(p / 26.); float h = hash(cell); vec2 q = (cell + vec2(hash(cell + 3.), hash(cell + 9.))) * 26.;
    float s = smoothstep(1.1, 0., length(p - q)) * step(.72, h); c += s * (.16 + .1 * sin(time * .7 + h * 90.)); }
  color = vec4(c + (hash(gl_FragCoord.xy) - .5) / 255., 1.);
}`
// One circle (or ball) per genre.
const BALL_V = `${COMMON}
layout(location=0) in vec4 a; layout(location=1) in vec4 b; layout(location=2) in vec4 hue; layout(location=3) in vec4 more;
out vec2 at; out vec3 tone; out float depth, hot, size, seed, kids;
void main() {
  vec2 p = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.;
  vec4 k = mix(a, b, morph); float r = k.w * rise * 1.25;
  vec3 w = k.xyz + (right * p.x + up * p.y) * r;
  at = p * 1.25; tone = hue.rgb; hot = hue.a; depth = more.x; kids = more.y; seed = more.z;
  gl_Position = cam * vec4(w, 1.); size = k.w * scale / gl_Position.w;
}`
const BALL_F = `${COMMON} in vec2 at; in vec3 tone; in float depth, hot, size, seed, kids; out vec4 color;
void main() {
  float d = length(at); if (d > 1.25) discard;
  float px = 1. / max(size, 1.);
  float n = cloud(at * 2.2 + seed * 11. + vec2(time * .018, -time * .012));
  float inside = smoothstep(1., 1. - 2. * px, d);
  float rim = smoothstep(1.6 * px, 0., abs(d - 1. + px)) * mix(.55, 1., hot);
  float halo = exp(-max(d - 1., 0.) * 16.) * (1. - inside);
  float body = inside * mix(.05 + .1 * n + .2 * pow(d, 5.), .10 + .22 * n + .22 * pow(d, 6.), clamp(1. - kids, 0., 1.));
  if (space > .5) { // a ball of mist: thicker where one looks through more of it
    float thick = sqrt(max(0., 1. - d * d));
    body = thick * thick * (kids > .5 ? .06 * n : .16 + .5 * n); rim = kids > .5 ? smoothstep(2. * px, 0., abs(d - 1. + px)) * .16 : 0.; rim = max(rim, hot * smoothstep(2. * px, 0., abs(d - 1. + px))); halo *= .25;
  }
  if (isle > .5) { if (kids < .5 && hot < .5) discard; body = 0.; rim *= .5; halo = 0.; } // a line around the islands that belong together
  if (lightness > .5) { body *= .6; rim = min(1., rim * 1.5); }
  float a = body + rim * .75 + halo * mix(.10, .4, hot);
  vec3 c = mix(tone, vec3(1.), rim * .25 * (1. - lightness));
  if (lightness > .5) color = vec4(mix(tone, vec3(0.), rim * .25) * a * 1.15, a * 1.15);
  else color = vec4(c * a, a * .35);
}`
// Bridges and threads: soft light from one genre to the other.
const WAY_V = `${COMMON}
layout(location=0) in vec4 a0; layout(location=1) in vec4 a1; layout(location=2) in vec4 b0; layout(location=3) in vec4 b1; layout(location=4) in vec4 h0; layout(location=5) in vec4 h1;
out vec2 at; out vec3 tone; out float near, hot, lengthy;
void main() {
  int i = gl_VertexID; float t = float(i >> 1) / 24., s = float(i & 1) * 2. - 1.;
  vec4 p = mix(a0, b0, morph), q = mix(a1, b1, morph);
  vec3 d = q.xyz - p.xyz; float l = length(d); vec3 dir = d / max(l, 1e-4);
  vec3 eyeward = normalize(cross(right, up)); vec3 side = normalize(cross(dir, eyeward) + 1e-5);
  near = h0.a; hot = h1.a; lengthy = l;
  float bend = near > .5 ? 0. : .16 * l * sin(t * 3.14159);
  vec3 w = p.xyz + d * t + side * bend;
  float wide = near > .5 ? p.w : 1.6 * dpr * length(vec3(0.) + (cam * vec4(w, 1.)).w) / scale / dpr * 1.4;
  w += side * s * wide * rise; at = vec2(t, s); tone = mix(h0.rgb, h1.rgb, smoothstep(.2, .8, t));
  gl_Position = cam * vec4(w, 1.);
}`
const WAY_F = `${COMMON} in vec2 at; in vec3 tone; in float near, hot, lengthy; out vec4 color;
void main() {
  float a;
  if (near > .5) { float e = 1. - at.y * at.y; float n = cloud(vec2(at.x * 4. - time * .05, at.y * 1.6 + 3.)); a = pow(e, 2.) * pow(sin(at.x * 3.14159), 1.4) * (.10 + .2 * n) * (1. + 1.5 * hot); }
  else a = (1. - at.y * at.y) * pow(sin(at.x * 3.14159), .5) * (.10 + .6 * hot) * (.7 + .3 * sin(at.x * lengthy * .5 - time * .9));
  vec3 c = mix(tone, vec3(1.), .25 * (1. - lightness));
  color = lightness > .5 ? vec4(tone * a, a) : vec4(c * a, a * .2);
}`
const SONG_V = `${COMMON}
layout(location=0) in vec3 a; layout(location=1) in vec3 b; layout(location=2) in vec4 hue; layout(location=3) in vec2 kind; // energy, own
out vec3 tone; out float bright, big, pale, dim;
void main() {
  float seed = fract(float(gl_VertexID) * .61803);
  float m = clamp(morph * 1.35 - seed * .35, 0., 1.); m = m * m * (3. - 2. * m);
  vec3 p = mix(a, b, m); p += (right * sin(time * .35 + seed * 40.) + up * cos(time * .3 + seed * 60.)) * .05;
  gl_Position = cam * vec4(p, 1.);
  float e = kind.x; pale = mine * (1. - kind.y);
  float real = (.17 + .2 * e) * mix(1., 1.35, lightness) * mix(1., 1.5, mine * kind.y) * scale / gl_Position.w * dpr;
  // Smaller than a point can be: fainter instead, or 50,000 songs would burn out to white.
  float faint = clamp(real * real / (1.6 * dpr * dpr), .14, 1.);
  big = clamp(real, 1.1 * dpr, 13. * dpr) * mix(1., .7, pale);
  float glow = lightness > .5 ? 1.25 : 3.4;
  if (isle > .5) big *= .8;
  gl_PointSize = big * 2. * glow * rise;
  tone = hue.rgb; bright = (.45 + .55 * e) * mix(1., .16, pale) * (.92 + .08 * sin(time * 1.4 + seed * 90.)) * clamp(rise * 3. - seed * 2., 0., 1.);
  dim = lightness > .5 ? sqrt(faint) : faint;
  if (space > .5) bright *= clamp(1.7 - gl_Position.w / space, .25, 1.);
}`
const SONG_F = `${COMMON} in vec3 tone; in float bright, big, pale, dim; out vec4 color;
void main() {
  float glow = lightness > .5 ? 1.25 : 3.4;
  float d = length(gl_PointCoord * 2. - 1.) * glow; if (d > glow) discard;
  float core = smoothstep(1., 1. - 1.6 / max(big, 1.6), d);
  if (lightness > .5) { vec3 c = mix(mix(tone, vec3(1.), .25), tone * .55, bright); float a = core * mix(1., .35, pale); color = vec4(c * a, a); }
  else { float halo = pow(max(0., 1. - d / glow), 3.) * .42; vec3 c = mix(tone * 1.15, vec3(1.), .5 * core * bright * smoothstep(2., 7., big)); float v = core * (.45 + .75 * bright) + halo * bright * 1.3; color = vec4(c * v, core * .7); }
  color *= dim;
}`
// Islands: every song raises the ground around it, the more energy the higher.
const HILL_V = `${COMMON}
layout(location=0) in vec3 a; layout(location=1) in vec3 b; layout(location=2) in vec4 hue; layout(location=3) in vec2 kind;
out vec3 tone; out float tall;
void main() { vec3 p = mix(a, b, smoothstep(0., 1., morph)); gl_Position = cam * vec4(p, 1.); gl_PointSize = clamp(wide * scale / gl_Position.w * dpr, 3., 255.); tone = hue.rgb; tall = (.3 + 1.1 * kind.x) * mix(1., .35 + .65 * kind.y, mine) * rise; }`
const HILL_F = `${COMMON} in vec3 tone; in float tall; out vec4 color;
void main() { vec2 p = gl_PointCoord * 2. - 1.; float d = dot(p, p); if (d > 1.) discard; float v = pow(1. - d, 2.) * tall * .2 * (70.6 / (wide * wide)); color = vec4(tone * v, v); }`
const LAND_F = `${COMMON} in vec2 at; uniform sampler2D hills; uniform vec2 texel; out vec4 color;
float high(vec2 u) { return texture(hills, u).a; }
void main() {
  vec2 u = at * .5 + .5; vec4 t = texture(hills, u);
  float rough = (cloud(gl_FragCoord.xy / dpr / 34.) - .5) * .11;
  float h = 1.25 * (1. - exp(-t.a * .85)); h += rough * 1.6 * exp(-pow((h - .3) * 5., 2.)) * smoothstep(.02, .2, t.a); vec3 tone = t.a > .001 ? t.rgb / t.a : ink;
  vec2 g = vec2(high(u + vec2(texel.x, 0.)) - high(u - vec2(texel.x, 0.)), high(u + vec2(0., texel.y)) - high(u - vec2(0., texel.y)));
  vec3 n = normalize(vec3(-g * 4.2, 1.)); float sun = dot(n, normalize(vec3(-.55, .65, .55)));
  float sea = .30, coast = h - sea; float px = fwidth(h) + 1e-5;
  float land = smoothstep(-px, px, coast);
  vec3 deep = bg * mix(.72, .93, lightness), shallow = mix(bg, tone, mix(.46, .3, lightness));
  float wave = .5 + .5 * sin(coast * 90. + time * .9); float shelf = smoothstep(-.3, 0., coast);
  vec3 water = mix(deep, shallow, shelf * (.55 + .2 * wave)); water += (cloud(gl_FragCoord.xy / dpr / 60. + time * .02) - .5) * .02;
  float up01 = clamp(coast / .75, 0., 1.);
  vec3 low = lightness > .5 ? mix(tone, vec3(1.), .55) : tone * .34, top = lightness > .5 ? mix(tone, vec3(1.), .12) : mix(tone, vec3(1.), .16) * .82;
  vec3 ground = mix(low, top, up01) * mix(.62, 1.22, clamp(sun, 0., 1.));
  float q = coast * 11., lines = smoothstep(1.3 * fwidth(q), 0., abs(fract(q - .5) - .5)) * step(fwidth(q), .5);
  ground = mix(ground, lightness > .5 ? tone * .55 : mix(tone, vec3(1.), .5), lines * .28);
  vec3 c = mix(water, ground, land);
  float shore = exp(-abs(coast) / (px * 1.6 + .004)); c = mix(c, lightness > .5 ? tone * .6 : mix(tone, vec3(1.), .55), shore * .8 * step(.02, t.a));
  color = vec4(c + (hash(gl_FragCoord.xy) - .5) / 255., 1.);
}`

export class Painter {
  #gl: WebGL2RenderingContext
  #p: Record<'dust' | 'ball' | 'way' | 'song' | 'hill' | 'land', WebGLProgram>
  #at = new Map<WebGLProgram, Map<string, WebGLUniformLocation | null>>()
  #vao: Record<'none' | 'ball' | 'way' | 'song', WebGLVertexArrayObject>
  #buf: Record<'ballA' | 'ballB' | 'ballHue' | 'ballMore' | 'way' | 'songA' | 'songB' | 'songHue' | 'songKind', WebGLBuffer>
  #n = { ball: 0, way: 0, song: 0 }
  #hills: { tex: WebGLTexture; fb: WebGLFramebuffer; w: number; h: number } | null = null
  /** This computer can draw the islands. */
  readonly canHills: boolean

  static on(canvas: HTMLCanvasElement): Painter | null {
    const gl = canvas.getContext('webgl2', { antialias: true, alpha: false, powerPreference: 'low-power', failIfMajorPerformanceCaveat: !always() })
    if (!gl) return null
    try {
      return new Painter(gl)
    } catch (e) {
      console.warn('No picture from the graphics chip:', e)
      return null
    }
  }
  private constructor(gl: WebGL2RenderingContext) {
    this.#gl = gl
    this.canHills = !!gl.getExtension('EXT_color_buffer_float') || !!gl.getExtension('EXT_color_buffer_half_float')
    this.#p = { dust: this.#program(DUST_V, DUST_F), ball: this.#program(BALL_V, BALL_F), way: this.#program(WAY_V, WAY_F), song: this.#program(SONG_V, SONG_F), hill: this.#program(HILL_V, HILL_F), land: this.#program(DUST_V, LAND_F) }
    const b = () => gl.createBuffer()!
    this.#buf = { ballA: b(), ballB: b(), ballHue: b(), ballMore: b(), way: b(), songA: b(), songB: b(), songHue: b(), songKind: b() }
    const v = () => gl.createVertexArray()!
    this.#vao = { none: v(), ball: v(), way: v(), song: v() }
    const attr = (buf: WebGLBuffer, i: number, n: number, each = 0, stride = 0, off = 0) => {
      gl.bindBuffer(gl.ARRAY_BUFFER, buf)
      gl.enableVertexAttribArray(i)
      gl.vertexAttribPointer(i, n, gl.FLOAT, false, stride, off)
      gl.vertexAttribDivisor(i, each)
    }
    gl.bindVertexArray(this.#vao.ball)
    ;(['ballA', 'ballB', 'ballHue', 'ballMore'] as const).forEach((k, i) => attr(this.#buf[k], i, 4, 1))
    gl.bindVertexArray(this.#vao.way)
    for (let i = 0; i < 6; i++) attr(this.#buf.way, i, 4, 1, 96, i * 16)
    gl.bindVertexArray(this.#vao.song)
    attr(this.#buf.songA, 0, 3)
    attr(this.#buf.songB, 1, 3)
    attr(this.#buf.songHue, 2, 4)
    attr(this.#buf.songKind, 3, 2)
    gl.bindVertexArray(null)
  }
  #program(vs: string, fs: string): WebGLProgram {
    const gl = this.#gl
    const p = gl.createProgram()!
    for (const [t, s] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]] as const) {
      const x = gl.createShader(t)!
      gl.shaderSource(x, s)
      gl.compileShader(x)
      if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x) ?? 'shader')
      gl.attachShader(p, x)
    }
    gl.linkProgram(p)
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? 'program')
    this.#at.set(p, new Map())
    return p
  }
  #u(p: WebGLProgram, n: string) {
    const m = this.#at.get(p)!
    if (!m.has(n)) m.set(n, this.#gl.getUniformLocation(p, n))
    return m.get(n)!
  }
  #fill(k: keyof Painter['_names'], data: Float32Array) {
    const gl = this.#gl
    gl.bindBuffer(gl.ARRAY_BUFFER, this.#buf[k])
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW)
  }
  declare _names: Record<'ballA' | 'ballB' | 'ballHue' | 'ballMore' | 'way' | 'songA' | 'songB' | 'songHue' | 'songKind', 1>

  /** x y z r each, before and now; r g b hot; depth, has kids, seed, - */
  balls(a: Float32Array, b: Float32Array, hue: Float32Array, more: Float32Array) {
    this.#fill('ballA', a)
    this.#fill('ballB', b)
    this.#fill('ballHue', hue)
    this.#fill('ballMore', more)
    this.#n.ball = b.length / 4
  }
  hues(hue: Float32Array) {
    this.#fill('ballHue', hue)
  }
  /** 24 numbers each: from and to before (width in w), from and to now, r g b near, r g b hot */
  ways(data: Float32Array) {
    this.#fill('way', data)
    this.#n.way = data.length / 24
  }
  songs(a: Float32Array, b: Float32Array, hue: Float32Array, kind: Float32Array) {
    this.#fill('songA', a)
    this.#fill('songB', b)
    this.#fill('songHue', hue)
    this.#fill('songKind', kind)
    this.#n.song = b.length / 3
  }
  /** One song follows the hand. */
  put(i: number, p: ArrayLike<number>) {
    const gl = this.#gl
    const v = new Float32Array([p[0], p[1], p[2]])
    for (const k of ['songA', 'songB'] as const) {
      gl.bindBuffer(gl.ARRAY_BUFFER, this.#buf[k])
      gl.bufferSubData(gl.ARRAY_BUFFER, i * 12, v)
    }
  }
  #use(p: WebGLProgram, s: Scene, w: number, h: number) {
    const gl = this.#gl
    gl.useProgram(p)
    gl.uniformMatrix4fv(this.#u(p, 'cam'), false, s.view.m)
    for (const [k, v] of [['right', s.view.right], ['up', s.view.up], ['bg', s.bg], ['ink', s.ink]] as const) gl.uniform3fv(this.#u(p, k), v)
    const one = { time: s.time, morph: s.morph, rise: s.rise, mine: s.mine, lightness: s.light ? 1 : 0, scale: s.view.scale, dpr: s.dpr, wide: s.wide, isle: s.look === 'islands' ? 1 : 0, space: s.look === 'space' ? Math.hypot(...s.view.from) + 1 : 0 }
    for (const [k, v] of Object.entries(one)) gl.uniform1f(this.#u(p, k), v)
    gl.uniform2f(this.#u(p, 'screen'), w, h)
  }
  draw(s: Scene, w: number, h: number) {
    const gl = this.#gl
    gl.disable(gl.DEPTH_TEST)
    if (s.look === 'islands') this.#raise(s, w, h)
    gl.bindFramebuffer(gl.FRAMEBUFFER, null)
    gl.viewport(0, 0, w, h)
    gl.disable(gl.BLEND)
    gl.bindVertexArray(this.#vao.none)
    if (s.look === 'islands' && this.#hills) {
      this.#use(this.#p.land, s, w, h)
      gl.activeTexture(gl.TEXTURE0)
      gl.bindTexture(gl.TEXTURE_2D, this.#hills.tex)
      gl.uniform1i(this.#u(this.#p.land, 'hills'), 0)
      gl.uniform2f(this.#u(this.#p.land, 'texel'), 1.5 / this.#hills.w, 1.5 / this.#hills.h)
    } else this.#use(this.#p.dust, s, w, h)
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
    gl.enable(gl.BLEND)
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
    this.#use(this.#p.ball, s, w, h)
    gl.bindVertexArray(this.#vao.ball)
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, this.#n.ball)
    if (this.#n.way && s.look !== 'islands') {
      this.#use(this.#p.way, s, w, h)
      gl.bindVertexArray(this.#vao.way)
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 50, this.#n.way)
    }
    this.#use(this.#p.song, s, w, h)
    gl.bindVertexArray(this.#vao.song)
    gl.drawArrays(gl.POINTS, 0, this.#n.song)
    gl.bindVertexArray(null)
  }
  #raise(s: Scene, w: number, h: number) {
    const gl = this.#gl
    const [W, H] = [Math.ceil(w / s.dpr / 2), Math.ceil(h / s.dpr / 2)]
    if (!this.#hills || this.#hills.w !== W || this.#hills.h !== H) {
      if (this.#hills) gl.deleteTexture(this.#hills.tex)
      const tex = gl.createTexture()!
      gl.bindTexture(gl.TEXTURE_2D, tex)
      gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA16F, W, H)
      for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v)
      const fb = this.#hills?.fb ?? gl.createFramebuffer()!
      gl.bindFramebuffer(gl.FRAMEBUFFER, fb)
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0)
      this.#hills = { tex, fb, w: W, h: H }
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.#hills.fb)
    gl.viewport(0, 0, W, H)
    gl.clearColor(0, 0, 0, 0)
    gl.clear(gl.COLOR_BUFFER_BIT)
    gl.enable(gl.BLEND)
    gl.blendFunc(gl.ONE, gl.ONE)
    this.#use(this.#p.hill, { ...s, dpr: 0.5 }, W, H)
    gl.bindVertexArray(this.#vao.song)
    gl.drawArrays(gl.POINTS, 0, this.#n.song)
  }
  gone() {
    this.#gl.getExtension('WEBGL_lose_context')?.loseContext()
  }
}
