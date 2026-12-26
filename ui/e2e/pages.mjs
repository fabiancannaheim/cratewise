// Every page worth a look: for the accessibility tests and the screenshots.
/** @typedef {import('@playwright/test').Page} Page */

/** @type {Record<string, { hash: string, ready?: (page: Page) => Promise<unknown> }>} */
export const PAGES = {
  library: { hash: 'library' },
  drawer: {
    hash: 'library',
    ready: async (page) => {
      await page.getByRole('grid').getByRole('gridcell').nth(3).dblclick()
      await page.getByRole('button', { name: 'Edit label' }).waitFor()
    },
  },
  overview: { hash: 'overview' },
  playlists: { hash: 'playlists' },
  playlist: { hash: 'playlists?id=1' },
  genres: { hash: 'genres' },
  duplicates: { hash: 'duplicates' },
  issues: { hash: 'issues' },
  review: { hash: 'review' },
  history: { hash: 'history' },
  jobs: { hash: 'jobs' },
  settings: { hash: 'settings' },
}
export const THEMES = /** @type {const} */ (['dark', 'light'])

/**
 * Open a page in a theme and wait until its data is there.
 * @param {Page} page @param {string} base @param {string} name @param {string} theme
 */
export async function openPage(page, base, name, theme) {
  const { hash, ready } = PAGES[name]
  await page.addInitScript((t) => localStorage.setItem('cratewise.theme', t), theme)
  await page.goto(`${base}/#/${hash}`)
  // Not "networkidle": the job stream stays open. Quiet = no request for 400 ms.
  await quiet(page)
  if (ready) {
    await ready(page)
    await quiet(page)
  }
}

/** @param {Page} page */
async function quiet(page) {
  let last = Date.now()
  const touch = () => (last = Date.now())
  page.on('requestfinished', touch)
  while (Date.now() - last < 400) await page.waitForTimeout(100)
  page.off('requestfinished', touch)
}
