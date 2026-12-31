// Long lists, on a made-up library of 8,000 tracks (scripts/make_big_library.py): every
// part of a page stays one click away, however much is in the others.
import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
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

const waiting = (page: Page) => page.evaluate(() => fetch('/api/review/count').then((r) => r.json()))
const heading = (page: Page) => page.getByRole('heading', { level: 1 })

test('review: twenty songs answered by keyboard, and all of it undone', async ({ page }) => {
  await page.goto('/#/review')
  await expect(heading(page)).toHaveText(/^\d+ questions, about \d+ minutes$/)
  const before = await waiting(page)
  await page.keyboard.press('Enter')
  await expect(heading(page)).toHaveText(/^Are these \d+ songs .+\?$/)
  const group = await heading(page).innerText()
  await page.keyboard.press('o')
  await expect(heading(page)).toHaveText(/^Is this .+\?$/)
  for (let i = 0; i < 20; i++) {
    await expect(page.getByRole('button', { name: /^Yes/ })).toBeEnabled()
    await page.keyboard.press(i % 3 ? 'y' : 'n')
  }
  await expect.poll(async () => (await waiting(page)).genres).toBeLessThanOrEqual(before.genres - 20)
  for (let i = 0; i < 20; i++) await page.keyboard.press('z')
  await expect.poll(() => waiting(page)).toEqual(before)
  await page.keyboard.press('o')
  await expect(heading(page)).toHaveText(group)
})

test('review: take some out of a group, answer once, undo after a reload', async ({ page }) => {
  await page.goto('/#/review?kind=genre')
  await expect(heading(page)).toHaveText(/^Are these/)
  const before = await waiting(page)
  const group = await heading(page).innerText()
  const n = Number(group.replace(/\D/g, ''))
  await page.keyboard.press('t')
  await expect(heading(page)).toHaveText(/^What isn’t /)
  await page.keyboard.press('x')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('x')
  const yes = page.getByRole('button', { name: /^Yes to/ })
  await expect(yes).toHaveText(/no to 2/)
  // Escape keeps what was taken out.
  await page.keyboard.press('Escape')
  await expect(heading(page)).toHaveText(group)
  await expect(yes).toHaveText(new RegExp(`no to 2`))
  await yes.click()
  await expect(page.getByText(/ songs, not for 2\./)).toBeVisible()
  await expect(heading(page)).not.toHaveText(group)
  await expect.poll(async () => (await waiting(page)).genres).toBe(before.genres - n)

  await page.goto('/#/review')
  await page.reload()
  await page.getByRole('button', { name: 'Undo it' }).click()
  await expect.poll(() => waiting(page)).toEqual(before)
})

test('review: from the questions about one detail back to all of them', async ({ page }) => {
  await page.goto('/#/review')
  await expect(heading(page)).toHaveText(/^\d+ questions/)
  const all = await heading(page).innerText()
  const { questions } = await page.evaluate(() => fetch('/api/review/questions').then((r) => r.json()))
  const { key } = questions.find((q: { kind: string }) => q.kind === 'detail')
  expect(key).toBeTruthy()
  await page.goto('/#/review?kind=detail&field=label')
  await expect(heading(page)).toHaveText(/\?$/)
  await page.getByRole('button', { name: 'All questions' }).click()
  await expect(heading(page)).toHaveText(all)
})

test('review: a recording can be left for later and comes back', async ({ page }) => {
  await page.goto('/#/review?kind=recording')
  await expect(heading(page)).toHaveText('Which recording is this?')
  await expect(page.getByText('Best match')).toBeVisible()
  const before = await waiting(page)
  await page.keyboard.press('s')
  await expect(page.getByText('Left for later.')).toBeVisible()
  await page.keyboard.press('n')
  await expect.poll(async () => (await waiting(page)).identify).toBe(before.identify - 1)
  const undo = page.getByRole('button', { name: /^Undo/ })
  await expect(undo).toHaveCount(1) // the message before it fades out
  await undo.click()
  await expect.poll(() => waiting(page)).toEqual(before)
  await page.keyboard.press('Escape')
  await expect(heading(page)).toHaveText(new RegExp(`^${before.questions} questions`))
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

test("a friend's 50,000 songs: to the end, sorted and searched without a wait", async ({ page }) => {
  await openPage(page, '', 'bigfriend', 'dark')
  const songs = page.getByRole('table')
  await expect(songs).toHaveAttribute('aria-rowcount', '50001')
  const quick = async (what: () => Promise<unknown>, seen: () => Promise<unknown>) => {
    const start = Date.now()
    await what()
    await seen()
    return Date.now() - start
  }
  const view = page.getByRole('region', { name: /songs$/ })
  const took = {
    end: await quick(
      () => view.evaluate((el) => el.scrollTo(0, el.scrollHeight)),
      () => expect(songs.locator('[aria-rowindex="50001"] b')).toBeVisible(),
    ),
    sort: await quick(
      () => songs.getByRole('button', { name: 'BPM' }).click(),
      () => expect(songs.locator('[aria-rowindex="2"]')).toContainText('95'),
    ),
    search: await quick(
      () => page.getByRole('searchbox').first().fill('ember 4999'),
      () => expect(songs).not.toHaveAttribute('aria-rowcount', '50001'),
    ),
  }
  console.log(JSON.stringify(took))
  for (const ms of Object.values(took)) expect(ms).toBeLessThan(2000)
  // Nothing else moves sideways: long names are cut, not pushed.
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
})
