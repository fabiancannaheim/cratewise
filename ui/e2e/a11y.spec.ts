// axe-core on every page, in both themes.
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { openPage, PAGES, THEMES } from './pages.mjs'

// The yardstick last: it draws songs by chance, and the games can't use them from then on.
const pages = THEMES.flatMap((theme) => Object.keys(PAGES).map((name) => ({ theme, name })))
for (const last of [false, true])
  for (const { theme, name } of pages.filter((p) => (p.name === 'yardstick') === last))
    test(`${name} (${theme})`, async ({ page }) => {
      test.setTimeout(120_000) // whole songs are read for some pages, slow on GitHub's machines
      const errors: string[] = []
      page.on('pageerror', (e) => errors.push(e.message))
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await openPage(page, '', name, theme)
      const { violations } = await new AxeBuilder({ page }).analyze()
      expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(' | ')}`)).toEqual([])
      expect(errors).toEqual([])
    })
