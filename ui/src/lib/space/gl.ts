// The stage, drawn by the graphics chip (WebGL 2, no library): a land whose height is the number of
// songs, a piece that can be cut out of it, and every song as a light. All that moves is worked out
// in the shaders, so the program itself has next to nothing to do per picture.
// Lines get their width in pixels from their own slope and edges are smoothed by the chip: sharp at
// every size. A fine grain hides the steps between dark colours that a screen can't show.

import { DEEP, HIGH, PAD, WIDE, type Camera } from './camera'

export type Rgb = [number, number, number]
export type Rect = [number, number, number, number] // u from, v from, u to, v to
export const NX = 240
export const NY = 132

export type Scene = {
  camera: Camera
  dpr: number
  time: number
  light: boolean
  bg: Rgb
  text: Rgb
  accent: Rgb
  ramp: Rgb[] // five colours from front to back
  tint: Rgb
  tinted: number // 0: the colours of the ramp, 1: `tint`
  rise: number // 0-1, building up at the start
  morph: number // 0-1, from the last land to this one
  sun: number // where the light is, 0-1
  sway: [number, number, number] // how much, seconds, and tempo at u = 0 …
  tempoSpan: number // … and how many BPM until u = 1
  flat: number // 0: land, 1: only a glow on the ground, under the songs
  above: number // 1: seen from above
  rect: Rect | null
  lift: number // how far the piece is out, 0-1
  hover: [number, number] | null
  lines: number
  fly: number // 0-1, the songs on their way to new places
  songs: number // 0-1, how much of the songs is there
  size: number
}

const COMMON = `#version 300 es
precision highp float; precision highp int;
uniform mat4 cam; uniform vec3 eye; uniform float time, rise, morph, flatness, lift, lightness, above, sun, tempoSpan, dpr;
uniform vec3 sway; uniform vec4 rect; uniform vec2 hoverAt; uniform float hovers, chosen;
uniform vec3 bg, ink, accent, tint, ramp[5]; uniform float tinted, lines; uniform int part;
vec3 along(float t) {
  float x = clamp(t, 0., 1.) * 4.; int i = int(min(x, 3.));
  return mix(ramp[i], ramp[i + 1], smoothstep(0., 1., x - float(i)));
}
// Interleaved gradient noise (Jimenez): grain too fine to see.
float grain(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(.06711056, .00583715)))) - .5; }
`

const LAND_V = `${COMMON}
layout(location=0) in vec2 uv; layout(location=1) in vec3 now; layout(location=2) in vec3 next; layout(location=3) in float foot;
out vec2 at; out vec3 world, normal; out float high;
void main() {
  float grown = clamp(rise * 1.7 - uv.x * .7, 0., 1.); grown = 1. - pow(1. - grown, 3.);
  vec3 l = mix(now, next, morph);
  float k = grown * (1. + sway.x * sin(sway.y * (sway.z + uv.x * tempoSpan) * 3.14159 / 60.));
  if (hovers > .5) { vec2 d = (uv - hoverAt) * vec2(16., 9.); k *= 1. + .1 * exp(-dot(d, d)); }
  high = l.x * k * foot;
  float y = high * (1. - flatness) * ${HIGH.toFixed(3)};
  world = vec3((uv.x - .5) * ${WIDE.toFixed(3)}, y, (.5 - uv.y) * ${DEEP.toFixed(3)});
  if (part == 1 || part == 2) world.y += lift * .2;
  vec2 slope = l.yz * k * (1. - flatness) * ${HIGH.toFixed(3)} / vec2(${WIDE.toFixed(3)}, -${DEEP.toFixed(3)});
  normal = vec3(-slope.x, 1., -slope.y);
  at = uv;
  gl_Position = cam * vec4(world, 1.);
}`

// part 0: the land (with a hole where the piece was), 1: the piece, 2: its walls, 3: the walls of the hole
const LAND_F = `${COMMON}
in vec2 at; in vec3 world, normal; in float high; out vec4 color;
float line(float f, float width) {
  float w = fwidth(f);
  float l = 1. - smoothstep(width - .6, width + .6, abs(fract(f - .5) - .5) / max(w, 1e-6));
  return mix(l, min(1., width * 2. * w), smoothstep(.22, .6, w)); // too close together: an even shade
}
void main() {
  bool inside = chosen > .5 && at.x > rect.x && at.x < rect.z && at.y > rect.y && at.y < rect.w;
  if (part == 0 && inside && lift > .01) discard;
  if (part == 1 && !inside) discard;
  vec3 hue = mix(along(at.y), mix(tint, along(at.y), .2), tinted);
  vec3 n = normalize(normal), v = normalize(eye - world);
  float h = clamp(high, 0., 1.2);
  float edge = smoothstep(0., .045, min(min(at.x + ${PAD.toFixed(3)}, ${(1 + PAD).toFixed(3)} - at.x), min(at.y + ${PAD.toFixed(3)}, ${(1 + PAD).toFixed(3)} - at.y) * .6));
  vec3 c; float solid = 1.;
  if (part >= 2) {
    float up = clamp(world.y / ${HIGH.toFixed(3)}, 0., 1.);
    c = mix(bg, mix(hue, accent, .35), part == 2 ? .16 + .4 * up : .08 + .1 * up);
    c = mix(c, hue, line(high * 16., .5 * dpr) * .25);
    edge = 1.;
  } else {
    vec3 lamp = normalize(vec3((sun - .5) * 3.6, 1.15, .9) - world);
    float facing = max(0., dot(n, lamp));
    float close = exp(-pow((at.x - sun) / .24, 2.));
    float body = mix(.03 + .42 * h, .02 + .6 * sqrt(h), max(flatness, above * .7));
    body *= mix(.62 + .75 * facing, 1., max(flatness, above));
    c = mix(bg, hue, clamp(body, 0., .92) * (lightness > .5 ? .85 : 1.));
    // The lines run from left to right like the ridges they show; from above, where ridges can't be
    // seen, lines of the same height take over.
    float ridge = line(at.y * lines, .55 * dpr), level = line(h * 13., .5 * dpr) * smoothstep(.01, .05, h);
    float l = mix(ridge, level, above);
    float b = .16 + .62 * h + .24 * close * (.3 + h) + .26 * (facing - .5) * h;
    vec3 bright = mix(hue, ink, clamp(b - .62, 0., .6) * (lightness > .5 ? .5 : 1.));
    // Empty ground is no plate: the sky shines through between its lines.
    float drawn = l * clamp(.12 + b, 0., 1.) * (1. - flatness * .82), ground = part == 1 ? 1. : smoothstep(0., .16, h);
    solid = drawn + ground * (1. - drawn);
    c = (bright * drawn + c * ground * (1. - drawn)) / max(solid, 1e-4);
    // Where the land turns away from the eye, its outline glows.
    float rim = pow(1. - clamp(dot(n, v), 0., 1.), 4.) * smoothstep(.03, .25, h) * (1. - above) * (1. - flatness);
    c = mix(c, bright, rim * (lightness > .5 ? .45 : .7));
    float shine = pow(max(0., dot(reflect(-lamp, n), v)), 26.) * h * (1. - flatness) * (1. - above);
    c += (lightness > .5 ? .06 : .2) * shine * mix(hue, vec3(1.), .4);
    if (chosen > .5 && !inside) c = mix(c, bg, .58);
  }
  if (chosen > .5 && part < 2) {
    vec2 far = max(rect.xy - at, at - rect.zw); vec2 px = max(fwidth(at), 1e-6);
    float d = max(far.x / px.x, far.y / px.y);
    float mark = 1. - smoothstep(.8 * dpr, 1.9 * dpr, abs(d));
    c = mix(c, accent, mark); solid = max(solid, mark);
    if (inside && lift <= .01) { c = mix(c, accent, .14 * (1. - mark)); solid = max(solid, .3); }
  }
  color = vec4(c + grain(gl_FragCoord.xy) / 200., 1.) * edge * solid;
}`

const SKY_V = `${COMMON}
layout(location=0) in vec2 p; out vec2 at; void main() { at = p; gl_Position = vec4(p, .9999, 1.); }`
const SKY_F = `${COMMON}
uniform float horizon, aspect; in vec2 at; out vec4 color;
void main() {
  vec2 d = (at - vec2((sun - .5) * 1.2, horizon)) * vec2(1., .9 / aspect);
  float r = length(d);
  vec3 hot = mix(along(.95), tint, tinted * .8), cold = mix(along(.1), tint, tinted * .5);
  float a = exp(-r * r * 5.5), b = exp(-r * r * 1.3);
  vec3 c = mix(bg, cold, b * (lightness > .5 ? .1 : .12) * rise);
  c = mix(c, hot, a * (lightness > .5 ? .16 : .2) * rise * (1. - above * .6));
  c = mix(bg, c, smoothstep(-1., -.72, at.y)); // no edge towards the page below
  color = vec4(c + grain(gl_FragCoord.xy) / 200., 1.);
}`

const SONG_V = `${COMMON}
layout(location=0) in vec3 a; layout(location=1) in vec3 b; layout(location=2) in vec4 paint;
uniform float fly, songs, size; out vec3 hue; out float strong;
void main() {
  float wait = fract(paint.w * 7.13) * .35; float t = clamp((fly - wait) / .65, 0., 1.); t = t * t * (3. - 2. * t);
  vec3 p = mix(a, b, t);
  p.y += sin(t * 3.14159) * .12 * fract(paint.w * 3.7);
  float up = clamp(songs * 1.5 - fract(paint.w * 5.3) * .5, 0., 1.);
  p.y *= up;
  vec3 world = vec3((p.x - .5) * ${WIDE.toFixed(3)}, p.y * ${HIGH.toFixed(3)} + .004, (.5 - p.z) * ${DEEP.toFixed(3)});
  gl_Position = cam * vec4(world, 1.);
  bool inside = chosen < .5 || (p.x > rect.x && p.x < rect.z && p.z > rect.y && p.z < rect.w);
  strong = up * (inside ? 1. : .12);
  hue = paint.rgb;
  gl_PointSize = size * dpr * (inside ? 1. : .7) * 4.6 / gl_Position.w;
}`
const SONG_F = `${COMMON}
in vec3 hue; in float strong; out vec4 color;
void main() {
  float r = length(gl_PointCoord - .5) * 2.; if (r > 1.) discard;
  float w = fwidth(r), core = 1. - smoothstep(.27 - w, .27 + w, r);
  float halo = pow(1. - r, 2.4) * (lightness > .5 ? .22 : .42);
  vec3 c = mix(hue, vec3(1.), core * (lightness > .5 ? 0. : .1 * (1. - r)));
  float a = max(core * .94, halo) * strong;
  // On dark, lights add up where songs crowd; on light, they cover.
  color = vec4(c * a, lightness > .5 ? a : a * mix(.25, 1., core));
}`

export class Stage {
  private gl: WebGL2RenderingContext
  private land: WebGLProgram
  private sky: WebGLProgram
  private song: WebGLProgram
  private where = new Map<WebGLProgram, Map<string, WebGLUniformLocation | null>>()
  private mesh: WebGLVertexArrayObject
  private wall: WebGLVertexArrayObject
  private quad: WebGLVertexArrayObject
  private cloud: WebGLVertexArrayObject
  private buffers: Record<'now' | 'next' | 'wall' | 'a' | 'b' | 'paint', WebGLBuffer>
  private indices: number
  private walls = 0
  private count = 0

  /** null: this computer can't (then there is a flat picture instead). */
  static on(canvas: HTMLCanvasElement): Stage | null {
    // Without a graphics chip the processor would have to draw every point, and the whole page
    // would lag. 'cratewise.space.always' is for the tests, whose computers have none.
    const failIfMajorPerformanceCaveat = !always()
    const gl = canvas.getContext('webgl2', { antialias: true, alpha: false, powerPreference: 'low-power', failIfMajorPerformanceCaveat })
    if (!gl) return null
    try {
      return new Stage(gl)
    } catch (e) {
      console.warn('No 3D picture:', e)
      return null
    }
  }

  private constructor(gl: WebGL2RenderingContext) {
    this.gl = gl
    this.land = this.program(LAND_V, LAND_F)
    this.sky = this.program(SKY_V, SKY_F)
    this.song = this.program(SONG_V, SONG_F)
    const buffer = () => gl.createBuffer()!
    this.buffers = { now: buffer(), next: buffer(), wall: buffer(), a: buffer(), b: buffer(), paint: buffer() }
    const attribute = (b: WebGLBuffer, place: number, size: number, stride = 0, offset = 0) => {
      gl.bindBuffer(gl.ARRAY_BUFFER, b)
      gl.enableVertexAttribArray(place)
      gl.vertexAttribPointer(place, size, gl.FLOAT, false, stride, offset)
    }

    this.mesh = gl.createVertexArray()!
    gl.bindVertexArray(this.mesh)
    const uv = new Float32Array(NX * NY * 2)
    for (let j = 0, k = 0; j < NY; j++)
      for (let i = 0; i < NX; i++) {
        uv[k++] = gridU(i)
        uv[k++] = gridV(j)
      }
    const uvs = buffer()
    gl.bindBuffer(gl.ARRAY_BUFFER, uvs)
    gl.bufferData(gl.ARRAY_BUFFER, uv, gl.STATIC_DRAW)
    attribute(uvs, 0, 2)
    attribute(this.buffers.now, 1, 3)
    attribute(this.buffers.next, 2, 3)
    gl.vertexAttrib1f(3, 1)
    const index = new Uint32Array((NX - 1) * (NY - 1) * 6)
    for (let j = 0, k = 0; j < NY - 1; j++)
      for (let i = 0; i < NX - 1; i++) {
        const p = j * NX + i
        index.set([p, p + 1, p + NX, p + 1, p + NX + 1, p + NX], k)
        k += 6
      }
    this.indices = index.length
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffer())
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, index, gl.STATIC_DRAW)

    this.wall = gl.createVertexArray()!
    gl.bindVertexArray(this.wall)
    attribute(this.buffers.wall, 0, 2, 36, 0)
    attribute(this.buffers.wall, 1, 3, 36, 8)
    attribute(this.buffers.wall, 2, 3, 36, 20)
    attribute(this.buffers.wall, 3, 1, 36, 32)

    this.quad = gl.createVertexArray()!
    gl.bindVertexArray(this.quad)
    const corners = buffer()
    gl.bindBuffer(gl.ARRAY_BUFFER, corners)
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
    attribute(corners, 0, 2)

    this.cloud = gl.createVertexArray()!
    gl.bindVertexArray(this.cloud)
    attribute(this.buffers.a, 0, 3)
    attribute(this.buffers.b, 1, 3)
    attribute(this.buffers.paint, 2, 4)
    gl.bindVertexArray(null)
  }

  private program(vertex: string, fragment: string): WebGLProgram {
    const { gl } = this
    const p = gl.createProgram()!
    for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
      const s = gl.createShader(kind)!
      gl.shaderSource(s, text)
      gl.compileShader(s)
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s) ?? 'shader')
      gl.attachShader(p, s)
    }
    gl.linkProgram(p)
    if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(p) ?? 'program')
    return p
  }
  private at(p: WebGLProgram, name: string) {
    let names = this.where.get(p)
    if (!names) this.where.set(p, (names = new Map()))
    if (!names.has(name)) names.set(name, this.gl.getUniformLocation(p, name))
    return names.get(name)!
  }
  private fill(b: WebGLBuffer, data: Float32Array) {
    this.gl.bindBuffer(this.gl.ARRAY_BUFFER, b)
    this.gl.bufferData(this.gl.ARRAY_BUFFER, data, this.gl.DYNAMIC_DRAW)
  }

  /** Height and slopes of every point of the grid, before and after. */
  setLand(now: Float32Array, next: Float32Array) {
    this.fill(this.buffers.now, now)
    this.fill(this.buffers.next, next)
  }
  /** The four sides of the piece, as high as the land is there. */
  setWalls(rect: Rect | null, now: Float32Array, next: Float32Array) {
    const out: number[] = []
    if (rect) {
      const N = 72
      const [a, b, c, d] = rect
      const round: [number, number][] = []
      for (const [x0, y0, x1, y1] of [[a, b, c, b], [c, b, c, d], [c, d, a, d], [a, d, a, b]]) for (let i = 0; i <= N; i++) round.push([x0 + ((x1 - x0) * i) / N, y0 + ((y1 - y0) * i) / N])
      for (const [u, v] of round) for (const foot of [1, 0]) out.push(u, v, ...sample(now, u, v), ...sample(next, u, v), foot)
    }
    this.walls = out.length / 9
    this.fill(this.buffers.wall, new Float32Array(out))
  }
  /** Places [u, up, v] before and after, and [r, g, b, a number of its own] for every song. */
  setSongs(a: Float32Array, b: Float32Array, paint: Float32Array) {
    this.count = a.length / 3
    this.fill(this.buffers.a, a)
    this.fill(this.buffers.b, b)
    this.fill(this.buffers.paint, paint)
  }

  /** Waits until the last picture is really finished, to time it. */
  finish() {
    this.gl.readPixels(0, 0, 1, 1, this.gl.RGBA, this.gl.UNSIGNED_BYTE, new Uint8Array(4))
  }

  draw(s: Scene) {
    const { gl } = this
    const canvas = gl.canvas as HTMLCanvasElement
    const [w, h] = [Math.round(s.camera.w * s.dpr), Math.round(s.camera.h * s.dpr)]
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w
      canvas.height = h
    }
    gl.viewport(0, 0, w, h)
    gl.clearColor(...s.bg, 1)
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
    const use = (p: WebGLProgram) => {
      gl.useProgram(p)
      const one = (n: string, v: number) => gl.uniform1f(this.at(p, n), v)
      gl.uniformMatrix4fv(this.at(p, 'cam'), false, s.camera.m)
      gl.uniform3fv(this.at(p, 'eye'), s.camera.eye)
      for (const [n, v] of Object.entries({ time: s.time, rise: s.rise, morph: s.morph, flatness: s.flat, lift: s.lift, lightness: s.light ? 1 : 0, above: s.above, sun: s.sun, tempoSpan: s.tempoSpan, dpr: s.dpr, tinted: s.tinted, lines: s.lines, hovers: s.hover ? 1 : 0, chosen: s.rect ? 1 : 0, fly: s.fly, songs: s.songs, size: s.size })) one(n, v)
      gl.uniform3fv(this.at(p, 'sway'), s.sway)
      gl.uniform4fv(this.at(p, 'rect'), s.rect ?? [0, 0, 0, 0])
      gl.uniform2fv(this.at(p, 'hoverAt'), s.hover ?? [0, 0])
      for (const [n, v] of Object.entries({ bg: s.bg, ink: s.text, accent: s.accent, tint: s.tint })) gl.uniform3fv(this.at(p, n), v)
      gl.uniform3fv(this.at(p, 'ramp'), s.ramp.flat())
    }
    gl.disable(gl.DEPTH_TEST)
    gl.disable(gl.BLEND)
    use(this.sky)
    // The glow stands behind the far edge of the ground.
    const { m } = s.camera
    const z = -DEEP / 2
    gl.uniform1f(this.at(this.sky, 'horizon'), (m[9] * z + m[13]) / (m[11] * z + m[15]))
    gl.uniform1f(this.at(this.sky, 'aspect'), s.camera.w / s.camera.h)
    gl.bindVertexArray(this.quad)
    gl.drawArrays(gl.TRIANGLES, 0, 3)

    gl.enable(gl.DEPTH_TEST)
    gl.depthFunc(gl.LEQUAL)
    gl.enable(gl.BLEND)
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
    use(this.land)
    gl.vertexAttrib1f(3, 1)
    const part = (n: number) => gl.uniform1i(this.at(this.land, 'part'), n)
    gl.bindVertexArray(this.mesh)
    part(0)
    gl.drawElements(gl.TRIANGLES, this.indices, gl.UNSIGNED_INT, 0)
    if (s.rect && s.lift > 0.01) {
      part(1)
      gl.drawElements(gl.TRIANGLES, this.indices, gl.UNSIGNED_INT, 0)
      gl.bindVertexArray(this.wall)
      gl.enable(gl.POLYGON_OFFSET_FILL)
      gl.polygonOffset(1, 2) // the outline of the piece stays in front of its walls
      for (const n of [3, 2]) {
        part(n)
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, this.walls)
      }
      gl.disable(gl.POLYGON_OFFSET_FILL)
    }
    if (s.songs > 0.01 && this.count) {
      use(this.song)
      if (s.flat > 0.5) gl.disable(gl.DEPTH_TEST) // the ground doesn't cut a light in half
      gl.depthMask(false)
      gl.bindVertexArray(this.cloud)
      gl.drawArrays(gl.POINTS, 0, this.count)
      gl.depthMask(true)
    }
    gl.bindVertexArray(null)
  }

  end() {
    this.gl.getExtension('WEBGL_lose_context')?.loseContext()
  }
}

/** 3D however slow it is: for the tests. */
export const always = () => localStorage.getItem('cratewise.space.always') === 'yes'

export const gridU = (i: number) => -PAD + ((1 + 2 * PAD) * i) / (NX - 1)
export const gridV = (j: number) => -PAD + ((1 + 2 * PAD) * j) / (NY - 1)

/** Height and slopes between the points of the grid. */
export function sample(land: Float32Array, u: number, v: number): [number, number, number] {
  const x = Math.max(0, Math.min(NX - 1.001, ((u + PAD) / (1 + 2 * PAD)) * (NX - 1)))
  const y = Math.max(0, Math.min(NY - 1.001, ((v + PAD) / (1 + 2 * PAD)) * (NY - 1)))
  const [i, j] = [Math.floor(x), Math.floor(y)]
  const [a, b] = [x - i, y - j]
  const at = (k: number) => {
    const p = (jj: number, ii: number) => land[(jj * NX + ii) * 3 + k]
    return (p(j, i) * (1 - a) + p(j, i + 1) * a) * (1 - b) + (p(j + 1, i) * (1 - a) + p(j + 1, i + 1) * a) * b
  }
  return [at(0), at(1), at(2)]
}

/** The land from counted songs: every step is a soft hill, the highest place is 1. */
export function shape(cells: [number, number, number, number][], sx: number, sy: number): Float32Array {
  const wu = Math.max(0.013, Math.min(0.042, 1.3 / sx))
  const wv = Math.max(0.03, Math.min(0.075, 0.85 / sy))
  const across = new Float32Array(sy * NX)
  for (const [i, j, n] of cells) {
    const u = (i + 0.5) / sx
    for (let k = 0; k < NX; k++) {
      const d = (gridU(k) - u) / wu
      if (Math.abs(d) < 3.6) across[j * NX + k] += n * Math.exp((-d * d) / 2)
    }
  }
  const h = new Float32Array(NX * NY)
  let top = 0
  for (let r = 0; r < NY; r++)
    for (let j = 0; j < sy; j++) {
      const d = (gridV(r) - (j + 0.5) / sy) / wv
      if (Math.abs(d) > 3.6) continue
      const w = Math.exp((-d * d) / 2)
      for (let k = 0; k < NX; k++) h[r * NX + k] += w * across[j * NX + k]
    }
  for (const x of h) top = Math.max(top, x)
  // Not in proportion: a few hundred songs at 125 BPM must not flatten everything else.
  for (let i = 0; i < h.length; i++) h[i] = top ? (h[i] / top) ** 0.62 : 0
  return withSlopes(h, new Float32Array(NX * NY * 3))
}

/** What the stage needs of a land: height and both slopes of every point. */
export function withSlopes(h: Float32Array, out: Float32Array): Float32Array {
  const [du, dv] = [(1 + 2 * PAD) / (NX - 1), (1 + 2 * PAD) / (NY - 1)]
  for (let r = 0; r < NY; r++)
    for (let k = 0; k < NX; k++) {
      const p = r * NX + k
      const [l, t] = [Math.max(0, k - 1), Math.min(NX - 1, k + 1)]
      const [f, b] = [Math.max(0, r - 1), Math.min(NY - 1, r + 1)]
      out[p * 3] = h[p]
      out[p * 3 + 1] = (h[r * NX + t] - h[r * NX + l]) / ((t - l) * du)
      out[p * 3 + 2] = (h[b * NX + k] - h[f * NX + k]) / ((b - f) * dv)
    }
  return out
}
