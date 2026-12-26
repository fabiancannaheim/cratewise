import { expect, test } from '@playwright/test'
import { FIRST_MUSIC } from './servers.mjs'

test('from the welcome screen to analyzed tracks', async ({ page }) => {
  test.setTimeout(90_000)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Welcome to Cratewise' })).toBeVisible()
  const start = page.getByRole('button', { name: 'Start scan' })
  await expect(start).toBeDisabled()

  // A folder that doesn't exist: explained, not swallowed.
  const folder = page.getByPlaceholder(/Music/)
  await folder.fill(`${FIRST_MUSIC}-nope`)
  await start.click()
  await expect(page.locator('.error')).toBeVisible()

  await folder.fill(FIRST_MUSIC)
  await start.click()
  await expect(page.getByRole('grid')).toHaveAttribute('aria-rowcount', '5')
  // The audio analysis runs in the background; wait until every track has a tempo.
  await expect
    .poll(
      async () => {
        const r = await page.request.get('/api/tracks')
        return (await r.json()).items.filter((t: { bpm: number | null }) => t.bpm).length
      },
      { timeout: 75_000 },
    )
    .toBe(5)
})
