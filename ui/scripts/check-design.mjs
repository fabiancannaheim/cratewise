// Keeps the design system whole: sizes, spaces, radii, durations and colours in components
// come from the tokens in src/app.css. Part of `npm run check`.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

const LENGTH = /(?<![\w-])\d*\.?\d+(px|rem|em)\b/g
const only = (/** @type {RegExp} */ ok) => (/** @type {string} */ v) => ok.test(v.trim())
// Hairlines (1px) are allowed everywhere: they are lines, not spacing.
const tokensOnly = (/** @type {string} */ v) => [...v.matchAll(LENGTH)].every((m) => m[0] === '1px')

/** @type {[RegExp, (v: string) => boolean, string][]} */
const RULES = [
  [/^font-size$/, only(/^(var\(--t-[1-8]\)|inherit)$/), 'use the type scale: var(--t-1) … var(--t-8)'],
  [/^font$/, only(/^inherit$/), 'use font-size, font-weight … with tokens'],
  [/^font-weight$/, only(/^(400|500|600|700|inherit)$/), 'use 400, 500, 600 or 700'],
  [/^(padding|margin|gap|row-gap|column-gap)(-.+)?$/, tokensOnly, 'use the spacing scale: var(--s-1) … var(--s-9)'],
  [/^border-radius$/, (v) => tokensOnly(v) || v === '50%', 'use var(--radius-sm | radius | radius-lg | r-full)'],
  [/^(transition|animation)(-duration)?$/, (v) => /infinite/.test(v) || !/(?<![\w-])\d*\.?\d+m?s\b/.test(v), 'use var(--fast) or var(--slow)'],
  [/^box-shadow$/, (v) => /^(none|inset\b.*var\(--|0 0 0 \d+px var\(--|var\(--shadow)/s.test(v), 'use var(--shadow) or var(--shadow-sm)'],
]
const COLOUR = /#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch)\((?!\s*var\()(?!\s*\$)[^)]*/gi

const problems = []
for (const file of readdirSync('src', { recursive: true, encoding: 'utf8' })) {
  if (!file.endsWith('.svelte')) continue
  const text = readFileSync(join('src', file), 'utf8')
  const line = (/** @type {number} */ at) => text.slice(0, at).split('\n').length
  const at = text.indexOf('<style>')
  if (at >= 0) {
    const css = text.slice(at).replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '))
    for (const m of css.matchAll(/(?<=[\s;{])([a-z-]+):\s*([^;{}]+);/g))
      for (const [prop, ok, hint] of RULES)
        if (prop.test(m[1]) && !ok(m[2])) problems.push(`${file}:${line(at + m.index)}  ${m[1]}: ${m[2].replace(/\s+/g, ' ')}  -> ${hint}`)
  }
  for (const m of text.matchAll(COLOUR))
    if (!/\{#|href=|#\//.test(text.slice(Math.max(0, m.index - 2), m.index + 2)) && !/^#(each|key|if)/.test(m[0]))
      problems.push(`${file}:${line(m.index)}  ${m[0]}  -> use a colour token from app.css`)
  for (const m of text.matchAll(/<select\b|<datalist\b|(?<![.\w])(confirm|prompt|alert)\(/g))
    problems.push(`${file}:${line(m.index)}  ${m[0]}  -> native control: use Select or ask()`)
}
if (problems.length) {
  console.error(problems.join('\n') + `\n${problems.length} value(s) outside the design system (src/app.css).`)
  process.exit(1)
}
console.log('Design tokens: OK')
