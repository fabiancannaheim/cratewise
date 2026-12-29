// axe-core on every page, in both themes.
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { openPage, PAGES, THEMES } from './pages.mjs'

for (const theme of THEMES)
  for (const name of Object.keys(PAGES))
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
