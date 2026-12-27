// Long lists, on a made-up library of 8,000 tracks (scripts/make_big_library.py): every
// part of a page stays one click away, however much is in the others.
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { BIG_PAGES, openPage, THEMES } from './pages.mjs'

for (const theme of THEMES)
  for (const name of Object.keys(BIG_PAGES))
    test(`${name} (${theme})`, async ({ page }) => {
      test.slow() // the checker alone takes over 20 s on the longest playlist
      const errors: string[] = []
      page.on('pageerror', (e) => errors.push(e.message))
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await openPage(page, '', name, theme)
      // All rows are alike, and axe needs minutes for 900 of them.
      const { violations } = await new AxeBuilder({ page }).exclude('ol > li:nth-child(n + 60)').analyze()
      expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(' | ')}`)).toEqual([])
      expect(errors).toEqual([])
    })

test('review: every kind has its tab, and genres are answered in one go', async ({ page }) => {
  await page.goto('/#/review')
  const tabs = page.getByRole('tablist', { name: 'Kind of suggestion' })
  await expect(tabs.getByRole('tab', { name: /^Details/ })).toHaveAttribute('aria-selected', 'true')
  await page.getByRole('group', { name: 'Which detail' }).getByRole('button', { name: /^Label/ }).click()
  await expect(page.getByRole('button', { name: /^Accept Album/ })).toHaveCount(0)
  await tabs.getByRole('tab', { name: /^Genres/ }).click()
  await expect(tabs).toBeInViewport()

  const genres = page.getByRole('navigation', { name: 'Genres' })
  await page.getByRole('searchbox', { name: 'Find a genre' }).fill('techno')
  const first = genres.getByRole('button').first()
  const left = async () => Number((await first.locator('.num').innerText()).replace(/\D/g, ''))
  await first.click()
  const before = await left()
  await page.getByRole('checkbox', { name: /^Tick / }).nth(1).click()
  await page.getByRole('checkbox', { name: /^Tick / }).nth(4).click({ modifiers: ['Shift'] })
  await page.getByRole('button', { name: 'Yes to 4', exact: true }).click()
  await expect(page.getByText(/added to 4 tracks\./)).toBeVisible()
  await expect.poll(left).toBe(before - 4)

  // Many at once: asked first, and nothing happens without a yes.
  await page.getByRole('button', { name: 'No to all' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
  expect(await left()).toBe(before - 4)
})

test('playlists: folded parts stay folded, and one is found by name', async ({ page }) => {
  await page.goto('/#/playlists')
  const own = page.getByRole('button', { name: /^Your playlists/ })
  await expect(page.getByRole('button', { name: 'Show all 41' }).first()).toBeVisible()
  await own.click()
  await expect(own).toHaveAttribute('aria-expanded', 'false')
  await page.reload()
  await expect(own).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByRole('button', { name: /^Imported/ })).toBeInViewport()
  await page.getByRole('searchbox', { name: 'Find a playlist' }).fill('friday')
  await expect(page.getByRole('button', { name: /Friday night/ }).first()).toBeVisible()
  await expect(own).toHaveCount(0)
})

test('a playlist with 900 songs keeps its filter in view', async ({ page }) => {
  await openPage(page, '', 'biglist', 'dark')
  const missing = page.getByRole('tab', { name: /^Missing/ })
  await expect(missing).toBeInViewport()
  await missing.click()
  await expect(page.locator('ol li').first()).toContainText('lost')
})

test('settings: jump to a part', async ({ page }) => {
  await page.goto('/#/settings')
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Online services' }).click()
  await expect(page.getByRole('heading', { name: 'Online services' })).toBeInViewport()
})
