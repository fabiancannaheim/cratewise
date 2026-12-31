// The things a DJ does all the time, on the demo library. These change Cratewise's data
// and move demo files, so they run one after another on their own copy.
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, utimesSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { expect, type Locator, type Page } from '@playwright/test'
import { brokenDatabase, openAlbum, openCues, openFilter, openFlight, openGame, openPart, openRekordbox, openSound, openSplit, openVibe, playCheck, sortSplit, undoSplit } from './pages.mjs'
import { FIRST_MUSIC } from './servers.mjs'
import { test } from './slow.js'

const rows = (page: Page) => page.getByRole('grid')
const total = async (page: Page) => Number(await rows(page).getAttribute('aria-rowcount'))

async function openLibrary(page: Page, query = '') {
  await page.goto(`/#/library${query}`)
  await expect.poll(() => total(page)).toBeGreaterThan(0)
}

const present = async (page: Page) =>
  (await (await page.request.get('/api/tracks?limit=1')).json()).total as number

test('scan again finds nothing new', async ({ page }) => {
  await openLibrary(page)
  const before = await total(page)
  await page.goto('/#/settings')
  await page.getByRole('button', { name: 'Scan now' }).click()
  await expect(page.getByText('Scan and analysis queued')).toBeVisible()
  await expect
    .poll(async () => {
      const jobs = (await (await page.request.get('/api/jobs')).json()).items
      return jobs[0].status + jobs[1].status
    })
    .toBe('completedcompleted')
  await openLibrary(page)
  expect(await total(page)).toBe(before)
})

test('search and filter, then reset', async ({ page }) => {
  await openLibrary(page)
  const all = await total(page)
  await page.locator('#search').fill('Mira Volant')
  await expect.poll(() => total(page)).toBeLessThan(all)
  await expect(rows(page).getByText('Mira Volant').first()).toBeVisible()

  await page.getByRole('button', { name: 'Reset filters' }).click()
  await expect.poll(() => total(page)).toBe(all)

  await openFilter(page, 'Any tempo')
  await page.getByRole('button', { name: '122–126', exact: true }).click()
  await expect.poll(() => total(page)).toBeLessThan(all)
  expect(page.url()).toContain('bpm_min=122')
  // A filter lives in the address, so it survives a reload.
  const filtered = await total(page)
  await page.reload()
  await expect.poll(() => total(page)).toBe(filtered)
})

test('play a track', async ({ page }) => {
  await openLibrary(page)
  await rows(page).getByRole('gridcell').nth(3).click()
  await rows(page).getByTitle('Preview').first().click()
  const panel = page.getByRole('region', { name: 'Track' })
  const pause = panel.getByRole('button', { name: 'Pause' })
  await expect(pause).toBeVisible()
  await expect(panel.locator('.clock')).not.toHaveText(/^0:00/)
  // It goes on while the list moves to other songs: then the bar at the bottom shows it.
  await expect(page.locator('footer')).toHaveCount(0)
  await rows(page).focus()
  await page.keyboard.press('ArrowDown')
  await page.locator('footer').getByRole('button', { name: 'Pause' }).click()
  await expect(page.locator('footer').getByRole('button', { name: 'Play', exact: true })).toBeVisible()
  // Space plays the song the list stands on.
  await page.keyboard.press('Escape')
  await rows(page).focus()
  await page.keyboard.press('Space')
  await expect(pause).toBeVisible()
  await page.keyboard.press('Space')
  await expect(panel.getByRole('button', { name: 'Play', exact: true })).toBeVisible()
})

test('a question in plain words sets filters, and several songs are edited at once', async ({ page }) => {
  await openLibrary(page)
  const all = await total(page)
  const warm = page.getByRole('button', { name: 'Warm-up', exact: true })
  await warm.click()
  await expect.poll(() => total(page)).toBeLessThan(all)
  await expect(warm).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Peak time', exact: true }).click() // replaces it
  await expect(warm).toHaveAttribute('aria-pressed', 'false')
  await page.getByRole('button', { name: 'Peak time', exact: true }).click()
  await expect.poll(() => total(page)).toBe(all)

  await rows(page).getByRole('gridcell').nth(3).click()
  await page.keyboard.press('Shift+ArrowDown')
  await page.keyboard.press('Shift+ArrowDown')
  const many = page.getByRole('region', { name: 'Selected songs' })
  await expect(many.getByRole('heading', { name: '3 songs selected' })).toBeVisible()
  await page.keyboard.press('Control+Space')
  await expect(many.getByRole('heading', { name: '2 songs selected' })).toBeVisible()
  await many.getByRole('button', { name: /^Edit details/ }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await many.getByRole('button', { name: 'Clear the selection' }).click()
  await expect(many).toHaveCount(0)
})

test('edit a detail, and go back to the tag', async ({ page }) => {
  await openLibrary(page, '?q=Kaltwasser')
  await rows(page).getByRole('gridcell').nth(3).click()
  await openPart(page, 'Details')
  await page.getByRole('button', { name: 'Edit label' }).click()
  await page.getByRole('textbox', { name: 'Label' }).fill('Test Pressing')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Label saved')).toBeVisible()
  await page.reload()
  await openPart(page, 'Details')
  await expect(page.locator('dd').getByText('Test Pressing')).toBeVisible()
  await page.getByRole('button', { name: 'Label: back to the tag' }).click()
  await expect(page.getByText('Label: back to the tag').first()).toBeVisible()
  await expect(page.locator('dd').getByText('Test Pressing')).toHaveCount(0)
})

test('hear the difference between copies, with the page keys off', async ({ page }) => {
  const before = await present(page)
  await page.goto('/#/duplicates')
  await page.getByRole('button', { name: 'Hear the difference' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'Hear the difference' })
  const high = dialog.getByRole('button', { name: /^Only above/ })
  await expect(high).toHaveCount(2, { timeout: 40_000 })
  await high.first().click()
  await expect(high.first()).toHaveAttribute('aria-pressed', 'true')
  await high.last().click()
  await expect(high.first()).toHaveAttribute('aria-pressed', 'false')
  for (const button of [high.last(), high.first(), ...(await dialog.getByRole('button', { name: 'Everything' }).all())]) {
    if ((await button.getAttribute('aria-pressed')) === 'true') await button.click()
    const answer = page.waitForResponse(/proof\.wav/)
    await button.click()
    expect((await answer).status()).toBe(200)
  }
  await expect(dialog.getByRole('alert')).toHaveCount(0)
  await dialog.getByRole('heading', { name: 'Hear the difference' }).click() // focus off the buttons
  await page.keyboard.press('Enter') // would resolve the group behind the dialog
  await page.keyboard.press('n')
  await expect(page.getByRole('dialog')).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  expect(await present(page)).toBe(before)
})

test('resolve a duplicate, then undo it', async ({ page }) => {
  const before = await present(page)
  await page.goto('/#/duplicates')
  await page.getByRole('button', { name: /^Keep copy \d, quarantine/ }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('Nothing is deleted')).toBeVisible()
  await dialog.getByRole('button', { name: /^Move \d+ file/ }).click()
  await expect(page.getByText(/^Moved \d+ file/)).toBeVisible()
  expect(await present(page)).toBeLessThan(before)

  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(page.getByText(/^Put back \d+ file/)).toBeVisible()
  expect(await present(page)).toBe(before)
  await page.goto('/#/history')
  await expect(page.getByText(/put back/).first()).toBeVisible()
})

test('choose another copy, say they are no duplicates, and undo', async ({ page }) => {
  await page.goto('/#/duplicates')
  const stage = page.getByRole('region', { name: /copies$/ })
  const song = await stage.getAttribute('aria-label')
  await expect(stage.getByRole('article', { name: 'Copy 1, to keep' })).toBeVisible()
  await page.keyboard.press('2')
  await expect(stage.getByRole('article', { name: 'Copy 2, to keep' })).toContainText('Your choice.')
  await page.keyboard.press('1')
  await expect(stage.getByRole('article', { name: 'Copy 1, to keep' })).toBeVisible()
  await page.keyboard.press('n')
  await expect(page.getByText('Kept both: not duplicates.')).toBeVisible()
  await expect(stage).not.toHaveAttribute('aria-label', song!)
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(page.getByRole('region', { name: song! })).toBeVisible()
})

test('issues start with the most serious one; ignore and undo', async ({ page }) => {
  await page.goto('/#/issues')
  const main = page.getByRole('region', { name: 'Unreadable' })
  await expect(main.getByRole('heading', { name: /^Unreadable/ })).toBeVisible()
  await main.getByRole('button', { name: 'Ignore', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Cut off' })).toBeVisible() // the next one comes by itself
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(main).toBeVisible()
  await page.getByRole('navigation', { name: 'Problems' }).getByRole('button', { name: /^Low bitrate/ }).click()
  const low = page.getByRole('region', { name: 'Low bitrate' })
  await low.getByRole('checkbox', { name: /^Select all/ }).check()
  await expect(low.getByRole('button', { name: /^Quarantine 16/ })).toBeVisible()
})

test('move a column by dragging its name', async ({ page }) => {
  await openLibrary(page)
  const names = async () => (await page.getByRole('columnheader').allInnerTexts()).map((x) => x.replace(/[▲▼\s]+/g, ' ').trim()).filter(Boolean)
  const drag = async (from: string, to: string, drop = true) => {
    const a = (await page.getByRole('columnheader', { name: from }).boundingBox())!
    const b = (await page.getByRole('columnheader', { name: to }).boundingBox())!
    await page.mouse.move(a.x + 14, a.y + 12)
    await page.mouse.down()
    await page.mouse.move(b.x + b.width / 2, b.y + 12, { steps: 8 })
    if (!drop) await page.keyboard.press('Escape')
    await page.mouse.up()
  }
  const before = await names()
  expect(before.slice(1)).toEqual(['BPM', 'Key', 'Energy', 'Genre', 'Length'])
  await drag('Genre', 'BPM')
  await expect.poll(names).toEqual([before[0], 'Genre', 'BPM', 'Key', 'Energy', 'Length'])
  await expect(page.getByRole('columnheader', { name: 'Genre' })).toHaveAttribute('aria-sort', 'none') // moved, not sorted
  const kept = async () => {
    const order: string[] = (await (await page.request.get('/api/ui-settings')).json()).library_columns?.visible ?? []
    return order.indexOf('bpm') - order.indexOf('genre')
  }
  await expect.poll(kept).toBe(1) // the reload may not overtake the saving
  await page.reload()
  await expect.poll(names).toEqual([before[0], 'Genre', 'BPM', 'Key', 'Energy', 'Length'])
  await drag('Genre', 'Length', false) // Escape: stays
  expect((await names())[1]).toBe('Genre')
  // The same from its menu, for the keyboard.
  for (let i = 0; i < 3; i++) {
    await page.getByRole('columnheader', { name: 'Genre' }).click({ button: 'right' })
    await page.getByRole('menuitem', { name: 'Move to the right' }).click()
  }
  await expect.poll(names).toEqual(before)
})

test('a failed load says so and offers another try', async ({ page }) => {
  for (const [hash, call] of [['duplicates', 'duplicates'], ['issues', 'issues'], ['history', 'actions'], ['playlists', 'playlists'], ['genres', 'genres'], ['library', 'tracks']]) {
    await page.route(`**/api/${call}**`, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"Broken for the test"}' }))
    await page.route(`**/api/${call}/**`, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"Broken for the test"}' }))
    await page.goto(`/#/${hash}`)
    await expect(page.locator('main').getByRole('heading', { name: 'This didn’t load' }), hash).toBeVisible()
    await page.unrouteAll()
    await page.getByRole('button', { name: 'Try again' }).click()
    await expect(page.getByRole('heading', { name: 'This didn’t load' }), hash).toHaveCount(0)
  }
})

test('quarantine the track that is playing', async ({ page }) => {
  await openLibrary(page, '?q=Kaltwasser')
  const before = await present(page)
  await rows(page).getByRole('gridcell').nth(3).hover()
  await rows(page).getByTitle('Preview').first().click()
  await expect(page.locator('footer, .side').getByRole('button', { name: 'Pause' })).toBeVisible()
  await rows(page).getByRole('gridcell').nth(3).click({ button: 'right' })
  await page.getByRole('menuitem', { name: /^Move to quarantine/ }).click()
  await page.getByRole('dialog').getByRole('button', { name: /^Move \d+ file/ }).click()
  await expect(page.getByText(/^Moved 1 file/)).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('footer').getByRole('button', { name: /^(Pause|Play)$/ })).toHaveCount(0)
  expect(await present(page)).toBe(before - 1)
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(page.getByText(/^Put back 1 file/)).toBeVisible()
})

test('change a setting and keep it', async ({ page }) => {
  await page.goto('/#/settings')
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Advanced' }).click()
  const seconds = page.getByLabel('Seconds analyzed per song')
  const next = (await seconds.inputValue()) === '75' ? '80' : '75'
  await seconds.fill(next)
  await seconds.press('Enter')
  await expect(page.getByText('Saved.', { exact: true })).toBeVisible()
  await page.reload()
  await expect(seconds).toHaveValue(next)
})

test('a link into Settings opens that part', async ({ page }) => {
  await page.goto('/#/settings?to=online')
  await expect(page.getByRole('heading', { name: 'Online services' })).toBeInViewport()
  const top = () => page.getByRole('navigation').first().evaluate((el) => Math.round(el.getBoundingClientRect().top))
  await page.waitForTimeout(300)
  expect(await top()).toBe(0)
})

test('song info: every source in one place, and old links find it', async ({ page }) => {
  await page.goto('/#/settings?to=discogs')
  await expect(page).toHaveURL(/#\/info/)
  const discogs = page.getByRole('main').getByRole('listitem').filter({ hasText: 'catalogue number and year. The best' })
  await discogs.getByRole('button', { name: 'Details' }).click()
  await expect(discogs.getByRole('link', { name: 'data.discogs.com' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'How it sounds' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'What got filled' })).toBeVisible()
})

test('bags: pack, move by hand and by menu, make it the tree, undo it all', async ({ page }) => {
  await page.goto('/#/bags')
  const bags = page.getByRole('list', { name: 'Your bags' }).locator(':scope > li[aria-label]')
  await expect(bags.first()).toBeVisible()
  // It starts with the mother genres (D-152). One that isn't wanted goes away, and comes back.
  const house = page.getByRole('listitem', { name: 'House', exact: true })
  await expect(house).toContainText('Chicago')
  await expect(page.getByRole('listitem', { name: 'Deep House', exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: 'No bag for House' }).click()
  await expect(house).toHaveCount(0)
  await page.getByRole('button', { name: 'Back to the mother genres' }).click()
  await expect(house).toBeVisible()
  // More bags with the slider, and back with Z.
  const some = await bags.count()
  await page.getByRole('slider', { name: 'How many bags' }).press('Home')
  await expect.poll(() => bags.count()).not.toBe(some)
  await expect(house).toBeVisible() // the biggest genres stay (D-159)
  await page.keyboard.press('z')
  await expect.poll(() => bags.count()).toBe(some)
  // A bag with a name of one's own.
  await page.getByRole('button', { name: /New bag/ }).click()
  await page.getByLabel('Name of the bag').fill('Sunday morning')
  await page.keyboard.press('Enter')
  const mine = page.getByRole('listitem', { name: 'Sunday morning', exact: true })
  await expect(mine).toBeVisible()
  // Drag a genre into it, and take that back.
  const chip = page.locator('.bags .chip').first()
  const name = (await chip.textContent())!.replace(/\d+$/, '').trim()
  const from = (await chip.boundingBox())!
  await mine.scrollIntoViewIfNeeded()
  const at = (await chip.boundingBox()) ?? from
  const to = (await mine.boundingBox())!
  await page.mouse.move(at.x + 10, at.y + 10)
  await page.mouse.down()
  await page.mouse.move(to.x + 150, to.y + 60, { steps: 8 })
  await page.mouse.up()
  await expect(mine.getByRole('button', { name: new RegExp(`^${name.replace(/[/&()]/g, '.')}`) })).toBeVisible()
  await page.getByRole('button', { name: 'These are my bags' }).click()
  const make = page.getByRole('button', { name: 'Make this my genre tree' })
  const packed = page.getByRole('heading', { name: 'Your music is packed' })
  await expect(make.or(packed)).toBeVisible()
  if (await make.isVisible()) await make.click()
  await expect(packed).toBeVisible()
  const tree = async () => (await (await page.request.get('/api/genres')).json()).nodes as { name: string; bag: boolean }[]
  expect((await tree()).some((n) => n.name === 'Sunday morning' && n.bag)).toBe(true)
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('list', { name: 'Your bags' })).toBeVisible()
  expect((await tree()).some((n) => n.name === 'Sunday morning')).toBe(false)
})

test('bags: where a genre between two bags goes, or that it is not used', async ({ page }) => {
  // The demo has too few songs for a question: one more for the genre, and a word with two meanings.
  await page.route('**/api/record-bags', async (r) => {
    if (r.request().method() !== 'GET') return r.fallback()
    const draft = await (await r.fetch()).json()
    const node = (name: string) => draft.nodes.find((n: { name: string }) => n.name === name)
    node('Melodic House & Techno').direct.push(node('Deep House').direct[0])
    draft.questions = [{
      word: 'Electro', songs: 6, examples: node('Techno').examples, now: [], said: [{ source: 'tag', raw: 'Electro' }],
      choices: [{ name: 'Electro', what: 'broken beats', key: null, in: [node('Electronic').key] }, { name: 'Electro House', what: 'loud bass', key: null, in: [node('House').key] }],
    }]
    await r.fulfill({ json: draft })
  })
  await page.goto('/#/bags')
  await page.getByRole('button', { name: 'These are my bags' }).click()
  await expect(page.getByRole('heading', { name: 'Where do these go?' })).toBeVisible()
  const ask = page.getByRole('radiogroup', { name: 'Where Melodic House & Techno goes' })
  await expect(ask.getByRole('radio', { name: /^In both/ })).toBeChecked()
  await ask.getByRole('radio', { name: /^Only in Techno/ }).click()
  await expect(ask.getByRole('radio', { name: /^Only in Techno/ })).toBeChecked()
  await ask.getByRole('radio', { name: /^I don’t use this genre/ }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'House', exact: true }).click()
  await expect(ask.getByRole('radio', { name: /Its songs are just House/ })).toBeChecked()
  const word = page.getByRole('radiogroup', { name: 'What Electro means' })
  await expect(word.getByRole('radio', { name: /^Electro House/ })).toContainText('Goes into House')
  await expect(word.getByRole('radio', { name: /^It depends/ })).toBeChecked()
  await page.screenshot({ path: test.info().outputPath('words.png') })
  await page.getByRole('button', { name: 'Make this my genre tree' }).click()
  await expect(page.getByRole('heading', { name: 'Your music is packed' })).toBeVisible()
  const names = async () => ((await (await page.request.get('/api/genres')).json()).nodes as { name: string }[]).map((n) => n.name)
  expect(await names()).not.toContain('Melodic House & Techno')
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('list', { name: 'Your bags' })).toBeVisible()
  expect(await names()).toContain('Melodic House & Techno')
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

test('explore: charts filter each other and the list', async ({ page }) => {
  await openLibrary(page)
  await page.getByRole('button', { name: 'Split', exact: true }).click()
  const all = await total(page)
  // Drag across part of the tempo chart.
  const chart = page.getByRole('region', { name: 'Explore' }).getByLabel(/^Tempo\./)
  const box = (await chart.boundingBox())!
  await page.mouse.move(box.x + box.width * 0.35, box.y + 30)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * 0.55, box.y + 30, { steps: 5 })
  await page.mouse.up()
  await expect.poll(() => total(page)).toBeLessThan(all)
  expect(page.url()).toContain('bpm_min=')
  const some = await total(page)
  // A second chart narrows it further; removing the chip brings the first result back.
  await page.getByRole('button', { name: /^Deep House/ }).first().click()
  await expect.poll(() => total(page)).toBeLessThan(some)
  expect(page.url()).toContain('genre=')
  await page.getByRole('button', { name: 'Reset filters' }).click()
  await expect.poll(() => total(page)).toBe(all)
})

test('sound: the map shows songs that sound alike, and finds more like one', async ({ page }) => {
  await page.goto('/#/library')
  await page.getByRole('button', { name: 'Explore', exact: true }).click()
  await page.getByRole('button', { name: 'Sounds alike' }).click()
  const map = page.getByRole('group', { name: /^Songs that sound alike/ })
  await cut(page, map)
  await expect(page).toHaveURL(/sound_box=/)
  await page.getByRole('button', { name: 'Part of the sound map' }).click()
  await expect(page).not.toHaveURL(/sound_box=/)

  await page.goto('/#/library?track=3')
  const deck = page.getByRole('region', { name: 'Track' })
  await openPart(page, 'Sounds like this')
  await deck.getByRole('link', { name: 'Show all that sound alike' }).click()
  await expect(page.getByRole('button', { name: /^Sounds like “/ })).toBeVisible()
})

test('moods: filter by one, then say what a track is', async ({ page }) => {
  test.slow()
  await page.goto('/#/library')
  await page.getByRole('button', { name: 'Explore', exact: true }).click()
  const day = page.getByRole('group', { name: 'Time of day' })
  await day.getByRole('button', { name: /^Night: \d+ songs/ }).click()
  await expect(page).toHaveURL(/feel=\d+/)
  await expect(day.getByRole('button', { name: /^Night/ })).toHaveAttribute('aria-pressed', 'true')
  await day.getByRole('button', { name: /^Night/ }).click()
  await expect(page).not.toHaveURL(/feel=/)

  await page.goto('/#/library?track=3')
  const deck = page.getByRole('region', { name: 'Track' })
  await openPart(page, 'Mood and moment')
  const closing = deck.getByRole('button', { name: /^Closing/ }) // may be guessed already: which song is number 3 depends on the disk
  await closing.click()
  await expect(closing).toHaveAttribute('aria-pressed', 'true')
  await page.reload()
  await expect(closing).toHaveAttribute('aria-pressed', 'true')
  await closing.click()
  await expect(closing).toHaveAttribute('aria-pressed', 'false')
})

test('own tags: a new word on a song, a second one, and only songs with both', async ({ page }) => {
  await page.goto('/#/library?track=3')
  await openPart(page, 'Mood and moment')
  const deck = page.getByRole('region', { name: 'Track' })
  const field = deck.getByRole('textbox', { name: 'Add a tag of your own' })
  for (const word of ['organic', 'ethnic']) {
    await field.fill(word)
    await field.press('Enter')
    await expect(deck.getByRole('button', { name: word, exact: true })).toHaveAttribute('aria-pressed', 'true')
  }
  await page.goto('/#/library?track=4')
  await openPart(page, 'Mood and moment')
  const organic = deck.getByRole('button', { name: 'organic', exact: true })
  await organic.click()
  await expect(organic).toHaveAttribute('aria-pressed', 'true')

  await page.goto('/#/library')
  await page.getByRole('button', { name: 'Filters', exact: true }).click()
  await page.getByRole('button', { name: 'Any mood or tag' }).click()
  await page.getByRole('dialog', { name: 'Mood and tags' }).getByRole('button', { name: 'organic', exact: true }).click()
  await page.getByRole('dialog', { name: 'Mood and tags' }).getByRole('button', { name: 'ethnic', exact: true }).click()
  const count = (every: boolean) => page.evaluate(async (all) => {
    const q = new URLSearchParams(location.hash.split('?')[1])
    if (!all) q.delete('feel_all')
    return (await (await fetch(`/api/tracks?${q}`)).json()).total as number
  }, every)
  await expect.poll(() => count(false)).toBe(2)
  await page.getByRole('checkbox', { name: 'Only songs with all of these tags' }).check()
  await expect(page).toHaveURL(/feel_all=true/)
  await expect.poll(() => count(true)).toBe(1)
  await page.screenshot({ path: test.info().outputPath('tags.png') })
})

test('own tags: on many songs at once, taken back, and off again', async ({ page }) => {
  await openLibrary(page)
  const tagged = async (name: string) => {
    const lists = (await (await page.request.get('/api/labels')).json()) as { key: string; labels: { name: string; own: number }[] }[]
    return lists.find((l) => l.key === 'own')!.labels.find((l) => l.name === name)?.own ?? 0
  }
  const rows = page.locator('[role="row"][aria-selected]')
  await rows.nth(0).click()
  await rows.nth(2).click({ modifiers: ['Shift'] })
  await expect(page.getByRole('heading', { name: '3 songs selected' })).toBeVisible()
  await page.keyboard.press('t')
  const dialog = page.getByRole('dialog', { name: 'Your tags on 3 songs' })
  await dialog.getByRole('textbox', { name: 'A new tag' }).fill('sunrise')
  await page.keyboard.press('Enter')
  await expect(page.getByText('“sunrise” added to 3 songs.')).toBeVisible()
  await expect.poll(() => tagged('sunrise')).toBe(3)
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect.poll(() => tagged('sunrise')).toBe(0)
  await page.keyboard.press('t')
  await dialog.getByRole('button', { name: /^sunrise/ }).click()
  await expect.poll(() => tagged('sunrise')).toBe(3)
  await page.keyboard.press('t')
  await dialog.getByRole('radio', { name: 'Take a tag off' }).check()
  await dialog.getByRole('button', { name: /^sunrise/ }).click()
  await expect(page.getByText('“sunrise” taken off 3 songs.')).toBeVisible()
  await expect.poll(() => tagged('sunrise')).toBe(0)
})

test('ask AI: off at first, then the price before anything is sent', async ({ page }) => {
  await openLibrary(page)
  const ask = async () => {
    await page.getByRole('grid').getByRole('gridcell').nth(3).click({ button: 'right' })
    await page.getByRole('menuitem', { name: /^Ask AI/ }).click()
  }
  await ask()
  await page.getByRole('dialog').getByRole('link', { name: 'Open settings' }).click()
  await page.getByRole('checkbox', { name: 'Allow asking the AI' }).check()
  await page.getByLabel('Most it may cost per month').fill('5')
  await page.getByLabel('Most it may cost per month').press('Tab')
  await page.goto('/#/library')
  await ask()
  await expect(page.getByRole('dialog')).toContainText('of $5.00')
  await expect(page.getByRole('dialog').getByRole('button', { name: 'Ask for $0.02' })).toBeEnabled()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('the view is kept: list, split, explore', async ({ page }) => {
  await openLibrary(page)
  await page.getByRole('button', { name: 'Explore', exact: true }).click()
  await expect(page.getByRole('group', { name: /^Tempo and energy/ })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('group', { name: /^Tempo and energy/ })).toBeVisible()
  await page.keyboard.press('v')
  await expect(rows(page)).toBeVisible()
})

test('the light theme is kept, and one click leaves it', async ({ page }) => {
  await openLibrary(page)
  const theme = () => page.evaluate(() => document.documentElement.dataset.theme)
  const toggle = page.getByRole('button', { name: /theme/i })
  await toggle.click()
  expect(await theme()).toBe('light')
  await page.reload()
  expect(await theme()).toBe('light')
  await toggle.click()
  expect(await theme()).toBe('dark')
})

test('export a playlist to a stick, then find it there', async ({ page }) => {
  test.slow() // decodes and analyzes every track
  await page.goto('/#/playlists?id=1')
  await page.getByRole('button', { name: 'Export to USB' }).click()
  await expect(page).toHaveURL(/#\/usb$/)
  await expect(page.getByRole('radio', { name: /STICK/ })).toBeChecked() // the only one
  await expect(page.getByRole('checkbox', { name: /^Friday night/ })).toBeChecked()
  await expect(page.getByText(/to copy \(/)).toBeVisible()
  await page.getByRole('button', { name: /^Export \d+ songs/ }).click()
  await expect(page.getByRole('heading', { name: 'Ready to play' })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText(/1 playlist, \d+ songs?/)).toBeVisible()
  await page.getByRole('button', { name: 'Export again' }).click()
  await expect(page.getByText('all files are already there')).toBeVisible()

  // Opened later, the page starts with what the stick holds, so nothing vanishes from it.
  await page.reload()
  await expect(page.getByRole('checkbox', { name: /^Friday night/ })).toBeChecked()
  await page.getByRole('checkbox', { name: /^Warm-up/ }).check()
  await expect(page.getByText(/no longer needed/)).toHaveCount(0)
})

test('make a playlist, order it, take a track out and back', async ({ page }) => {
  await openLibrary(page, '?q=Mira')
  const n = await total(page)
  expect(n).toBeGreaterThan(2)
  await rows(page).getByRole('gridcell').nth(3).click()
  await page.keyboard.press('Control+a')
  await expect(page.getByRole('heading', { name: `${n} songs selected` })).toBeVisible()
  await page.keyboard.press('p')
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('textbox', { name: 'Name of a new playlist' }).fill('Sunday')
  await dialog.getByRole('button', { name: 'Create' }).click()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Sunday' })).toBeVisible()

  const names = () => page.locator('ol .title a').allTextContents()
  const first = await names()
  expect(first).toHaveLength(n)
  // Drag the first track below the second one.
  const grip = page.getByRole('button', { name: /arrow up or down$/ })
  await grip.first().scrollIntoViewIfNeeded()
  const a = (await grip.nth(0).boundingBox())!
  const b = (await grip.nth(1).boundingBox())!
  await page.mouse.move(a.x + 8, a.y + a.height / 2)
  await page.mouse.down()
  await page.mouse.move(b.x + 8, b.y + b.height - 4, { steps: 5 })
  await page.waitForTimeout(100)
  await page.mouse.up()
  const swapped = [first[1], first[0], ...first.slice(2)]
  await expect.poll(names).toEqual(swapped)
  // And back with the keyboard; the focus stays on the moved track.
  await grip.nth(1).focus()
  await page.keyboard.press('ArrowUp')
  await expect.poll(names).toEqual(first)

  await page.getByRole('button', { name: /^Take .* out of the playlist$/ }).first().click()
  await expect.poll(names).toEqual(first.slice(1))
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect.poll(names).toEqual(first)

  const more = page.getByRole('button', { name: 'More for this playlist' })
  await more.click()
  await page.getByRole('menuitem', { name: 'Rename…' }).click()
  await page.getByRole('dialog').getByRole('textbox', { name: 'Name' }).fill('Sunday morning')
  await page.getByRole('dialog').getByRole('button', { name: 'Rename' }).click()
  await expect(page.getByRole('heading', { name: 'Sunday morning' })).toBeVisible()
  await more.click()
  await page.getByRole('menuitem', { name: 'Delete the playlist' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Delete playlist' }).click()
  await expect(page.getByRole('heading', { name: 'Your playlists' })).toBeVisible()
  await expect(page.getByText('Sunday morning')).toHaveCount(0)
})

test('suggest an order for a playlist, use it, and undo it', async ({ page }) => {
  await page.goto('/#/playlists?id=2')
  const names = () => page.locator('ol .title a').allTextContents()
  await expect.poll(async () => (await names()).length).toBeGreaterThan(3)
  const before = await names()
  await page.getByRole('button', { name: 'Suggest an order…' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('radio', { name: /^Wind down/ }).check()
  await dialog.getByRole('checkbox', { name: /^Start with/ }).check()
  await expect(dialog.getByRole('cell').first()).toBeVisible()
  await dialog.getByRole('button', { name: 'Use this order' }).click()
  await expect(dialog).toHaveCount(0)
  await expect.poll(names).not.toEqual(before)
  const after = await names()
  expect(after[0]).toBe(before[0])
  expect([...after].sort()).toEqual([...before].sort())
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect.poll(names).toEqual(before)
})

test('playlists: play one from its cover, import a list, forget it', async ({ page }) => {
  await page.goto('/#/playlists')
  // A click on the cover opens it, its play button plays it.
  const tile = page.getByRole('listitem').filter({ hasText: 'Warm-up' })
  await tile.click({ position: { x: 100, y: 40 } })
  await expect(page.getByRole('heading', { name: 'Warm-up' })).toBeVisible()
  await page.getByRole('button', { name: 'All playlists' }).click()
  await page.getByRole('button', { name: 'Listen to Warm-up' }).click()
  await expect(page).toHaveURL(/#\/playlists$/)
  await expect(page.getByRole('region', { name: 'Player' }).or(page.locator('footer'))).toContainText(/\w/)
  await page.getByRole('button', { name: 'Import…' }).click()
  await page.locator('input[type=file]').setInputFiles({
    name: 'found.csv', mimeType: 'text/csv', buffer: Buffer.from('Artist,Title\nNobody,Not in any library\nMira Volant,Paper Lanterns\n'),
  })
  await page.getByRole('textbox', { name: 'Playlist name' }).fill('From a friend')
  await page.getByRole('button', { name: 'Import', exact: true }).click()
  await page.getByRole('button', { name: 'From a friend', exact: true }).click()
  await expect(page.getByText('of 2 in your library')).toBeVisible()
  await page.getByRole('tab', { name: /^Missing/ }).click()
  await expect(page.locator('ol.rows li')).toHaveCount(1)
  await expect(page.getByRole('link', { name: 'Beatport' })).toBeVisible()
  await page.getByRole('button', { name: 'All playlists' }).click()
  await page.getByRole('button', { name: 'More for From a friend' }).click()
  await page.getByRole('menuitem', { name: 'Forget this playlist' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Forget playlist' }).click()
  await expect(page.getByRole('button', { name: 'From a friend', exact: true })).toHaveCount(0)
})

// The restore itself is tested in tests/test_restore.py: here it would pull the library away from the other tests.
test('backups: go back to a copy, also when the database is damaged', async ({ page }) => {
  let asked = ''
  const answer = async () => page.route('**/api/backups/restore', async (r) => {
    asked = r.request().postDataJSON().name
    await r.fulfill({ json: { moves_kept: true } })
  })
  await answer()
  await page.goto('/#/settings?to=backups')
  await page.getByRole('button', { name: /^Restore / }).first().click()
  await expect(page.getByRole('dialog')).toContainText('Your music files stay where they are')
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
  expect(asked).toBe('')
  await page.getByRole('button', { name: /^Restore / }).first().click()
  await page.getByRole('dialog').getByRole('button', { name: 'Restore' }).click()
  await expect(page.getByText(/^Restored\./)).toBeVisible()
  expect(asked).toMatch(/^cratewise/)

  // After going back, the way home stands on top.
  await page.goto('/#/library')
  await page.route('**/api/backups', async (r) => {
    const got = await (await r.fetch()).json()
    got.copies.unshift({ ...got.copies[0], name: 'cratewise-before-restore.sqlite3', why: 'restore' })
    await r.fulfill({ json: got })
  })
  await page.goto('/#/settings?to=backups')
  await page.getByRole('button', { name: 'Return to where I was…' }).click()
  const again = page.waitForEvent('load') // the page loads itself anew after that
  await page.getByRole('dialog').getByRole('button', { name: 'Restore' }).click()
  await expect.poll(() => asked).toBe('cratewise-before-restore.sqlite3')
  await again
  await page.unroute('**/api/backups')

  await page.goto('/#/library')
  await brokenDatabase(page)
  await answer()
  await expect(page.getByRole('heading', { name: 'The library can’t be opened' })).toBeVisible()
  await page.unroute('**/api/**')
  await page.getByRole('button', { name: /^Restore / }).first().click()
  await page.getByRole('dialog').getByRole('button', { name: 'Restore' }).click()
  await expect(page.getByRole('heading', { name: 'Backups' })).toBeVisible()
})

test('rekordbox: see what its file brings, import it, undo it', async ({ page }) => {
  await page.goto('/#/playlists')
  await page.getByRole('button', { name: 'Import…' }).click()
  await page.getByRole('button', { name: 'Import from Rekordbox…' }).click()
  await page.getByLabel('The file from Rekordbox').setInputFiles({ name: 'other.xml', mimeType: 'text/xml', buffer: Buffer.from('<x/>') })
  await expect(page.getByRole('alert')).toContainText('isn\'t a collection from Rekordbox')
  await openRekordbox(page)
  await expect(page.getByText('4 of 5 songs in the file are in your library')).toBeVisible()
  await expect(page.getByRole('checkbox', { name: /Sommer \/ Nacht am See 1 of 2 songs/ })).toBeChecked()
  await expect(page.getByRole('checkbox', { name: /^Empty/ })).toBeDisabled()
  await expect(page.getByText('1 song not in your library')).toBeVisible()
  await page.getByRole('button', { name: 'Import', exact: true }).click()
  await expect(page.getByText(/2 playlists, .*beat grids for 3 songs/)).toBeVisible()
  await expect(page.getByText('kick and groove of 3 songs were measured with the old beats')).toBeVisible()
  await page.getByRole('button', { name: 'See your playlists' }).click()
  await expect(page.getByRole('button', { name: 'Sommer / Nacht am See', exact: true })).toBeVisible()
  await page.goto('/#/playlists?import=rekordbox')
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(page.getByText('Taken back.')).toBeVisible()
  await page.goto('/#/playlists')
  await expect(page.getByRole('button', { name: 'Peak', exact: true })).toHaveCount(0)
})

test('copy an imported playlist into an own one', async ({ page }) => {
  await page.goto('/#/playlists?id=1')
  await page.getByRole('button', { name: 'Make my own…' }).click()
  await page.getByRole('dialog').getByRole('textbox', { name: 'Name' }).fill('Friday, mine')
  await page.getByRole('dialog').getByRole('button', { name: 'Create' }).click()
  await expect(page.getByRole('heading', { name: 'Friday, mine' })).toBeVisible()
  expect(await page.locator('ol .title a').count()).toBeGreaterThan(5)
  await expect(page.getByText('not in your library any more')).toHaveCount(0)
})

test('tidy the folders by year, and undo it', async ({ page }) => {
  await page.goto('/#/tidy')
  await page.getByRole('button', { name: 'Show what would move' }).click()
  await page.getByRole('button', { name: /^Move \d+ files/ }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Move files' }).click()
  await expect(page.getByRole('heading', { name: 'All tidy' })).toBeVisible()
  await page.getByRole('button', { name: 'Show what would move' }).click()
  await expect(page.getByRole('heading', { name: 'Nothing to move' })).toBeVisible()

  await page.goto('/#/history')
  const batch = page.getByRole('listitem').filter({ hasText: /Tidied into/ })
  await expect(batch).not.toContainText('put back')
  await batch.getByRole('button', { name: 'Undo' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Put back' }).click()
  await expect(batch).toContainText('All put back')
  await page.goto('/#/tidy')
  await page.getByRole('button', { name: 'Show what would move' }).click()
  await expect(page.getByRole('heading', { name: /would move/ })).toBeVisible()
})

test('what got filled, and genres suggested from the library', async ({ page }) => {
  await page.goto('/#/overview')
  await expect(page.getByRole('heading', { name: 'What got filled' })).toBeVisible()
  await expect(page.getByRole('row', { name: /^Genre/ })).toContainText('%')
  await page.goto('/#/review')
  await page.getByRole('button', { name: 'Suggest genres' }).click()
  await expect(page.getByText(/suggested from your library|No clear genre found/)).toBeVisible()
})

test('club check of a playlist', async ({ page }) => {
  await page.goto('/#/playlists?id=1')
  await page.getByRole('button', { name: 'Check for the club' }).click()
  const check = page.getByRole('region', { name: 'Club check' })
  await expect(check).toContainText(/\d+ songs? ready for the club/)
  await expect(check).not.toContainText('not checked yet')
  // The same songs are marked in the list, also where another copy goes on the stick.
  const found = Number((await check.getByText(/^\d+ songs? to look at$/).innerText()).split(' ')[0])
  await page.getByRole('tab', { name: `May sound wrong ${found}` }).click()
  await expect(page.locator('ol.rows > li')).toHaveCount(found)
  await expect(page.locator('ol.rows > li').first()).toContainText('The copy for the stick: ')
  // A playlist the stick can't hold already: those are ticked by the page itself.
  await page.goto('/#/usb')
  await page.getByRole('checkbox', { name: /^Warm-up/ }).check()
  await expect(page.getByRole('region', { name: 'Club check' })).toBeVisible()
})

test('own playlist: songs that may sound wrong are marked, taken out and put back; the stick can go without them', async ({ page }) => {
  // Not innerText: that is empty while a row isn't drawn yet.
  const names = async () => (await page.locator('ol li .title a').allTextContents()).map((x) => x.trim())
  await page.goto('/#/playlists?id=2')
  await expect(page.locator('ol li')).toHaveCount(9)
  const before = await names()
  await expect(page.locator('ol li').getByRole('img', { name: /^To look at: / })).toHaveCount(1)
  await page.getByRole('button', { name: /^May sound wrong/ }).click()
  await expect(page.locator('ol li')).toHaveCount(1)
  const [song] = await names()
  await expect(page.getByRole('button', { name: /^Move / })).toBeDisabled()
  await page.getByRole('button', { name: 'Take out this song' }).click()
  await expect(page.locator('ol li')).toHaveCount(8) // nothing is left to filter: all are shown again
  expect(await names()).toEqual(before.filter((n) => n !== song))
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(page.locator('ol li')).toHaveCount(9)
  expect(await names()).toEqual(before)

  await page.goto('/#/usb')
  const friday = page.getByRole('checkbox', { name: /^Friday night/ }) // a test before this one ticked it
  await friday.uncheck()
  await page.getByRole('checkbox', { name: /^Warm-up/ }).check()
  await expect(page.getByText('Only chosen (1)')).toBeVisible()
  const go = page.getByRole('button', { name: /^Export \d+ songs$/ })
  await expect(go).toHaveText(/ [89] songs/) // one has a format the player can't play, unless a test before this one changed that
  const all = Number((await go.innerText()).match(/\d+/)![0])
  await page.getByRole('combobox', { name: /^Songs the check found something in/ }).click()
  await page.getByRole('option', { name: 'Leave it out' }).click()
  await expect(go).toHaveText(new RegExp(` ${all - 1} songs`))
  await expect(page.getByText('1 song left out: the club check found something')).toBeVisible()
})

test('every playlist can be searched, however short', async ({ page }) => {
  for (const [id, name] of [[1, 'Friday night'], [2, 'Warm-up']] as const) {
    await page.goto(`/#/playlists?id=${id}`)
    await expect(page.getByRole('heading', { level: 1, name })).toBeVisible() // not the one before it any more
    const rows = page.locator('ol li')
    const link = rows.nth(2).locator('a').first()
    await expect(link).toHaveText(/\S/)
    const title = await link.innerText()
    const all = await rows.count()
    const find = page.getByRole('searchbox', { name: 'Find a song in this playlist' })
    await find.fill(title.toUpperCase().split(' ').toReversed().join(' ')) // any order, any case
    await expect.poll(() => rows.count()).toBeLessThan(all)
    await expect(rows.first()).toContainText(title)
    await find.fill('')
    await expect(rows).toHaveCount(all)
  }
})

test('switch to a copy of the music folder and back: nothing is lost', async ({ page }, info) => {
  const before = await present(page)
  const root = (await (await page.request.get('/api/roots')).json())[0].path as string
  const copy = info.outputPath('Real library')
  cpSync(root, copy, { recursive: true, filter: (p) => !p.includes('_cratewise_quarantine') })

  for (const [from, to] of [[root, copy], [copy, root]]) {
    await page.goto('/#/settings')
    const row = page.getByRole('listitem').filter({ has: page.getByText(from, { exact: true }) })
    await row.getByRole('button', { name: 'Switch…' }).click()
    const dialog = page.getByRole('dialog', { name: 'Switch to another folder' })
    await expect(dialog.getByRole('button', { name: 'Switch', exact: true })).toBeDisabled()
    await dialog.getByRole('textbox', { name: 'Folder' }).fill(to)
    await dialog.getByRole('checkbox', { name: /^Analyze the new songs/ }).uncheck()
    await dialog.getByRole('button', { name: 'Switch', exact: true }).click()
    await expect(page.getByText(/^Switched\. \d+ songs kept what Cratewise knew, 0 new\.$/)).toBeVisible({ timeout: 20_000 })
    await expect(row.getByRole('button', { name: 'Switch…' })).toHaveCount(0)
    expect(await present(page)).toBe(before)
    await page.reload()
  }
})

test('genres: explain an unknown name, undo it, and open a genre', async ({ page }) => {
  await page.goto('/#/genres?tab=unmapped')
  const row = page.getByRole('listitem').filter({ has: page.getByRole('heading', { name: 'Downtempoo' }) })
  await row.getByRole('button', { name: 'Downtempo' }).click()
  await expect(page.getByText(/^“Downtempoo” is Downtempo now: \d+ songs? changed\.$/)).toBeVisible()
  await expect(row).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(row).toBeVisible()
  await page.getByRole('combobox', { name: 'Open a genre' }).fill('Deep House')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Deep House', level: 1 })).toBeVisible()
  await expect(page.getByRole('list', { name: 'Songs' }).getByRole('listitem').first()).toBeVisible()
})

test('genres: change the tree from the menu of a row', async ({ page }) => {
  await page.goto('/#/genres?tab=tree')
  await page.getByRole('button', { name: 'Change Jazz' }).click()
  await page.getByRole('menuitem', { name: 'Rename' }).click()
  await page.getByRole('textbox', { name: 'New name for Jazz' }).fill('Jazz & Co')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('link', { name: 'Jazz & Co' })).toBeVisible()
})

test('genres: undo a merge, bring it back, and return to an earlier moment', async ({ page }) => {
  await page.goto('/#/genres?tab=tree')
  const genre = (name: string) => page.getByRole('link', { name, exact: true })
  await page.getByLabel('Filter genres').fill('Trip')
  await page.getByRole('button', { name: 'Change Trip-Hop' }).click()
  await page.getByRole('menuitem', { name: /^Merge/ }).click()
  await page.getByRole('combobox', { name: 'Merge into' }).fill('Downtempo')
  await page.getByRole('option', { name: /^Downtempo/ }).first().waitFor()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Merged Trip-Hop into Downtempo.')).toBeVisible()
  await expect(genre('Trip-Hop')).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(genre('Trip-Hop')).toBeVisible()
  // The list of changes: an undo can be undone too.
  await page.getByRole('tab', { name: 'Changes' }).click()
  const merge = '“Trip-Hop” became part of “Downtempo”'
  await page.getByRole('button', { name: `Bring back: Undone: ${merge}` }).click()
  await expect(page.getByRole('listitem').first()).toContainText(`Again: ${merge}`)
  await page.getByRole('listitem').filter({ hasText: `Undone: ${merge}` }).getByRole('button', { name: 'Back to here' }).click()
  await expect(page.getByText('Your genres are as they were then.')).toBeVisible()
  await page.getByRole('tab', { name: 'Edit' }).click()
  await page.getByLabel('Filter genres').fill('Trip')
  await expect(genre('Trip-Hop')).toBeVisible()
})

test('review: the file and Discogs name different genres', async ({ page }) => {
  await page.goto('/#/review')
  await page.getByRole('button', { name: 'See all as a list' }).click()
  const row = page.getByRole('button', { name: /^Afro House or Deep House\?/ })
  const open = async () => {
    await row.click()
    await expect(page.getByRole('heading', { name: 'Afro House or Deep House?' })).toBeVisible()
  }
  await open()
  await expect(page.getByText('For 2 songs your files say Afro House, Discogs says Deep House.')).toBeVisible()
  // The first answer is slow to save: undone and answered anew meanwhile, the last word counts.
  await page.route('**/api/review/answer', async (r) => { await new Promise((ok) => setTimeout(ok, 1500)); await r.continue() }, { times: 1 })
  const sent: string[] = []
  page.on('request', (r) => { const m = /\/api\/review\/(answer|undo)$/.exec(r.url()); if (m) sent.push(m[1]) })
  await page.getByRole('button', { name: /^Deep House instead for 2/ }).click()
  await expect(page.getByText('Deep House instead of Afro House for 2 songs.')).toBeVisible()
  await page.keyboard.press('z')
  await expect(page.getByRole('heading', { name: 'Afro House or Deep House?' })).toBeVisible()
  await page.keyboard.press('n') // only what the file says: asked no more
  await expect(page.getByText('Not Deep House: 2 songs.')).toBeVisible()
  await expect.poll(() => sent.join(' ')).toBe('answer undo answer')
  await page.goto('/#/library')
  await page.goto('/#/review')
  await page.getByRole('button', { name: 'See all as a list' }).click()
  await expect(page.getByRole('list').first()).toBeVisible()
  await expect(row).toHaveCount(0)
})

test('genres: say how well a song fits, and note what is easy to mix up', async ({ page }) => {
  await openLibrary(page)
  await rows(page).getByRole('row').nth(1).click()
  await page.locator('.genres').getByRole('button', { name: 'Genre', exact: true }).click()
  await page.getByRole('combobox', { name: 'Add a genre' }).fill('Ambient')
  await page.getByRole('option', { name: /^Ambient/ }).first().waitFor()
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'How well it fits Ambient' }).click()
  await page.getByRole('menuitem', { name: 'Borderline' }).click()
  await expect(page.getByText('Borderline Ambient')).toBeVisible()
  await expect(page.getByText('borderline', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'How well it fits Ambient' }).click()
  await page.getByRole('menuitem', { name: 'Close, but not it' }).click()
  await expect(page.getByText('Ambient (close)')).toBeVisible()
  await page.getByRole('button', { name: 'Take back “not Ambient”' }).click()
  await expect(page.getByText('Ambient (close)')).toHaveCount(0)

  await page.goto('/#/genres')
  await page.getByRole('combobox', { name: 'Open a genre' }).fill('Deep House')
  await page.keyboard.press('Enter')
  const notes = page.getByRole('region', { name: 'Notes about other genres' })
  await notes.getByRole('combobox', { name: 'Often confused with' }).fill('Tech House')
  await page.getByRole('option', { name: /^Tech House/ }).first().waitFor()
  await page.keyboard.press('Enter')
  await expect(notes.getByRole('link', { name: 'Tech House' })).toBeVisible()
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(notes.getByRole('link', { name: 'Tech House' })).toHaveCount(0)
})

test('activity: look for new music', async ({ page }) => {
  await page.goto('/#/jobs')
  await page.getByRole('button', { name: 'Look for new music' }).click()
  await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible()
  await expect(page.getByRole('listitem').filter({ hasText: 'no changes' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'More to start' }).click()
  await expect(page.getByRole('menuitem', { name: 'Try failed songs again' })).toBeVisible()
})

test('the song panel, the lists and the menu take the width I drag them to', async ({ page }) => {
  await openLibrary(page)
  const line = page.getByRole('separator', { name: 'Width of the song panel' })
  const width = async () => Number(await line.getAttribute('aria-valuenow'))
  const normal = await width()
  const box = (await line.boundingBox())!
  await page.mouse.move(box.x, 400)
  await page.mouse.down()
  await page.mouse.move(box.x - 60, 400)
  await page.mouse.move(box.x - 120, 400)
  await page.mouse.up()
  await expect.poll(width).toBe(normal + 120)
  await page.reload() // remembered
  await expect.poll(width).toBe(normal + 120)
  await line.focus()
  await page.keyboard.press('ArrowRight')
  await expect.poll(width).toBe(normal + 96)
  await page.keyboard.press('End') // the list keeps its room
  expect((await rows(page).boundingBox())!.width).toBeGreaterThan(470)
  await line.dblclick()
  await expect.poll(width).toBe(normal)

  const menu = page.getByRole('separator', { name: 'Width of the menu' })
  const before = Number(await menu.getAttribute('aria-valuenow'))
  await menu.focus()
  await page.keyboard.press('ArrowRight')
  await expect(menu).toHaveAttribute('aria-valuenow', String(before + 24))
  await page.keyboard.press('Enter')
  await expect(menu).toHaveAttribute('aria-valuenow', String(before))
  for (const [where, name] of [['duplicates', 'Width of the list of songs'], ['issues', 'Width of the list of problems']]) {
    await page.goto(`/#/${where}`)
    const list = page.getByRole('separator', { name })
    await expect(list).not.toHaveAttribute('aria-valuenow', '0') // measured once it stands
    const was = Number(await list.getAttribute('aria-valuenow'))
    await list.focus()
    await page.keyboard.press('ArrowRight')
    await expect(list).toHaveAttribute('aria-valuenow', String(was + 24))
  }
})

test('an album shows its songs in order and plays from the first', async ({ page }) => {
  await openLibrary(page)
  await openAlbum(page)
  const songs = page.getByRole('list', { name: 'Songs of Night Ferry' }).getByRole('listitem')
  await expect(songs).toHaveCount(4) // the fifth is a WAV, which names no album
  const numbers = (await songs.locator('.num:first-child').allTextContents()).map(Number)
  expect(numbers[0]).toBeGreaterThan(0)
  expect(numbers).toEqual([...numbers].sort((a, b) => a - b))
  await expect(songs.filter({ hasText: 'Paper Lanterns' })).toContainText('2 copies')
  await page.getByRole('main').getByRole('button', { name: 'Play', exact: true }).click()
  await expect(songs.first()).toHaveClass(/sounds/)
  await page.getByRole('button', { name: 'Back', exact: true }).click()
  await expect(rows(page)).toBeVisible()
})

test('cues are set, moved, named, looped and undone with the keyboard, and are still there later', async ({ page }, info) => {
  const FIRST_LIBRARY = (await (await page.request.get('/api/roots')).json())[0].path as string
  await openLibrary(page)
  await openCues(page)
  const pads = page.getByRole('region', { name: 'Hot cues' })
  await page.keyboard.press('Shift+Digit1')
  await page.keyboard.press('Shift+Digit2') // left over from an earlier run
  await expect(pads.getByRole('button', { name: 'A Set hot cue here' })).toBeVisible()
  await page.keyboard.press('ArrowRight') // no cue chosen: the song moves
  await page.keyboard.press('Digit2')
  const b = pads.getByRole('button', { name: /^B .*play hot cue/ })
  await expect(b).toBeVisible()
  const first = await b.getAttribute('aria-label')
  await page.keyboard.press('Shift+ArrowRight')
  await expect(b).not.toHaveAttribute('aria-label', first!)
  const edit = page.getByRole('region', { name: 'Hot cue B' })
  await edit.getByRole('button', { name: 'Drop' }).click()
  await edit.getByRole('button', { name: '8 beats', exact: true }).click()
  await expect(b).toHaveAttribute('aria-label', /Drop/)
  // The loop as a file for the studio, but never into the library.
  const samples = info.outputPath('Samples é')
  mkdirSync(samples)
  await edit.getByRole('button', { name: 'Save loop as WAV…' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Folder').fill(FIRST_LIBRARY)
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(dialog.getByRole('alert')).toContainText('belongs to your music library')
  await dialog.getByLabel('Folder').fill(samples)
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(dialog).toHaveCount(0)
  expect(readdirSync(samples)).toEqual([expect.stringMatching(/ BPM .*2 bars at .*\.wav$/)])
  await page.keyboard.press('m')
  await expect(page.getByRole('button', { name: /^Memory point .*at/ })).toHaveCount(1)
  await page.keyboard.press('z')
  await expect(page.getByRole('button', { name: /^Memory point .*at/ })).toHaveCount(0)
  const id = /of=(\d+)/.exec(page.url())![1]
  await expect
    .poll(async () => ((await (await page.request.get(`/api/tracks/${id}/cues`)).json()).cues as { name: string }[]).map((c) => c.name))
    .toEqual(['Drop'])
  await page.reload()
  await expect(b).toHaveAttribute('aria-label', /Drop/)
  // The marks elsewhere: the song panel, and the filter for songs that still need cues.
  await page.goto(`/#/library?track=${id}`)
  await page.getByRole('group', { name: 'Cues of this song' }).getByRole('button', { name: 'B Drop' }).click()
  await expect(page.getByRole('region', { name: 'Track' }).getByRole('button', { name: 'Pause' })).toBeVisible()
  await page.getByRole('button', { name: 'Without cues' }).click()
  await expect(page).toHaveURL(/has_cues=false/)
  await page.goto(`/#/cues?of=${id}`)
  await expect(b).toBeVisible()
  await page.keyboard.press('Digit2') // set already: plays from there
  await expect(page.getByRole('main').getByRole('button', { name: 'Pause' })).toBeVisible()
  await page.keyboard.press('Shift+Digit2')
  await expect(pads.getByRole('button', { name: 'B Set hot cue here' })).toBeVisible()
})

test('the parts of a song are shown and played, and suggested cues are only set when accepted', async ({ page }) => {
  const id = (await (await page.request.get('/api/tracks?q=Wisłą')).json()).items[0].id as number
  const saved = async () => ((await (await page.request.get(`/api/tracks/${id}/cues`)).json()).cues as { name: string }[]).map((c) => c.name)
  await page.request.put(`/api/tracks/${id}/cues`, { headers: { 'X-Cratewise': '1' }, data: { cues: [] } }) // left over from an earlier run
  await page.goto(`/#/cues?of=${id}`)
  const parts = page.getByRole('group', { name: 'Parts of the song' })
  await parts.getByRole('button', { name: /^Break 12 bars, play from 1:12/ }).click()
  await expect(page.getByRole('main').getByRole('button', { name: 'Pause' })).toBeVisible()
  const ideas = page.getByRole('region', { name: 'Suggested cues' })
  await expect(ideas).toBeVisible()
  expect(await saved()).toEqual([])
  await ideas.getByRole('button', { name: /^B Break 1:12/ }).click()
  await expect(ideas.getByRole('button', { name: /^B Break 1:12/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^B Break .*play hot cue/ })).toBeVisible()
  await expect.poll(saved).toEqual(['Break'])
  await ideas.getByRole('button', { name: /^Set all/ }).click()
  await expect(ideas).toHaveCount(0)
  await expect.poll(saved).toEqual(['Groove', 'Break', 'Drop', 'Outro'])
  await page.keyboard.press('z') // all of them in one step
  await expect.poll(saved).toEqual(['Break'])
  await page.keyboard.press('z')
  await expect.poll(saved).toEqual([])
})

test('songs are found by how they are built, and the song panel shows the parts', async ({ page }) => {
  await openLibrary(page)
  await openFilter(page, 'Intro and breaks')
  await page.getByRole('group', { name: 'Breaks' }).getByRole('button', { name: '1', exact: true }).click()
  await expect(page).toHaveURL(/breaks_min=1&breaks_max=1/)
  await page.getByRole('group', { name: 'Outro' }).getByRole('button', { name: '8+ bars' }).click()
  await expect(page).toHaveURL(/outro_min=8/)
  await expect(page.getByRole('button', { name: 'Find the parts' })).toHaveCount(0) // all are read
  await page.keyboard.press('Escape')
  await expect(rows(page).getByText('Świt nad Wisłą').first()).toBeVisible()
  const id = (await (await page.request.get('/api/tracks?q=Wisłą')).json()).items[0].id as number
  await page.goto(`/#/library?track=${id}`)
  const panel = page.getByRole('region', { name: 'Track' })
  await panel.getByRole('group', { name: 'Parts of the song' }).getByRole('button', { name: /^Drop 24 bars/ }).click()
  await expect(panel.getByRole('button', { name: 'Pause' })).toBeVisible()
  await panel.getByRole('button', { name: 'Pause' }).click()
})

test("my library is shown before it is saved, and a friend's file opens apart from my songs", async ({ page }) => {
  const mine = await (await page.request.get('/api/tracks?limit=1')).json()
  await page.goto('/#/friends')
  await page.getByRole('link', { name: 'Share my library' }).click()
  const table = page.getByRole('table', { name: 'Songs in the file' })
  await expect(table.getByRole('row').nth(2)).toBeVisible()
  await expect(page.getByRole('checkbox', { name: 'Warm-up' })).not.toBeChecked()
  await page.getByRole('searchbox', { name: 'Search the preview' }).fill('mira volant')
  await expect(table.getByRole('row').nth(1)).toContainText('Mira Volant')
  await page.getByRole('checkbox', { name: 'My genres' }).uncheck()
  await page.getByRole('checkbox', { name: 'Warm-up' }).check()
  await expect(page.getByText(/plus 1 playlist: Warm-up/)).toBeVisible()
  await page.getByLabel('Your name').fill('')
  await page.getByRole('button', { name: 'Save the file' }).click()
  await expect(page.getByText('Your friends need a name')).toBeVisible()
  await page.getByLabel('Your name').fill('Test DJ')
  const waiting = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Save the file' }).click()
  const file = await waiting
  expect(file.suggestedFilename()).toBe('test dj.cratewise-share')
  await expect(page.getByText('Saved in your Downloads folder')).toBeVisible()

  await page.getByRole('link', { name: 'Friends', exact: true }).first().click()
  const open = page.getByLabel("A friend's library file")
  await open.setInputFiles(await file.path())
  await expect(page.getByText('This is your own library.')).toBeVisible()
  // The comparison with my library is done before their first songs are there: they still appear.
  const late = await hold(page, /\/api\/friends\/\d+\/tracks/)
  const compared = page.waitForResponse((r) => r.request().method() === 'GET' && r.url().endsWith('/compare'))
  await open.setInputFiles(`${FIRST_MUSIC}/../Oru.cratewise-share`)
  await compared
  await page.waitForTimeout(200)
  late()
  await expect(page.getByRole('heading', { level: 1, name: 'Oru' })).toBeVisible()
  const songs = page.getByRole('table', { name: "Oru's songs" })
  await expect(songs).toHaveAttribute('aria-rowcount', '401')
  await expect(songs.getByRole('row').nth(1)).toContainText(/\d+[AB].*\d:\d\d/) // key and length
  await page.getByRole('searchbox', { name: "Search Oru's songs" }).fill('joga')
  await expect(songs.getByRole('row').nth(1)).toContainText('Jóga')
  await songs.getByRole('button', { name: 'BPM' }).click()
  await expect(songs.getByRole('columnheader', { name: 'BPM' })).toHaveAttribute('aria-sort', 'ascending')
  await page.getByRole('button', { name: 'Reset' }).click()
  await expect(songs).toHaveAttribute('aria-rowcount', '401')
  expect((await (await page.request.get('/api/tracks?limit=1')).json()).total).toBe(mine.total)

  // What only they have goes on the shopping list; it stays there when the friend goes.
  const group = (name: string) => page.getByRole('group', { name: 'Which songs' }).getByRole('button', { name })
  await group('We both').click()
  await expect(songs.getByRole('row').nth(1)).toContainText(/I have it|Another edit/)
  await group('Only I').click()
  await expect(page.getByRole('table', { name: "My songs that Oru doesn't have" }).getByRole('row').nth(1)).toBeVisible()
  await expect(page.getByRole('button', { name: /shopping list$/ })).toHaveCount(0)
  // While the other list is on its way, my songs are gone: a click on one would add a wrong song.
  let answer = () => {}
  const held = new Promise<void>((done) => (answer = done))
  await page.route(/\/api\/friends\/\d+\/tracks/, async (r) => (await held, await r.continue()))
  await group('Only they').click()
  await expect(group('Only they')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: /shopping list$/ })).toHaveCount(0)
  answer()
  const add = songs.getByRole('row').nth(1).getByRole('button', { name: /shopping list$/ })
  await expect(add).toBeVisible()
  // What suits my library best comes first, and says why.
  await expect(songs.getByRole('columnheader', { name: 'Suits my library' })).toHaveAttribute('aria-sort', 'ascending')
  await expect(songs.getByRole('row').nth(1)).toContainText(/You have (the [^,]+, )?\d+ by /)
  const title = (await songs.getByRole('row').nth(1).locator('b').textContent())!
  await add.click()
  await expect(add).toHaveAttribute('aria-pressed', 'true')
  await add.click()
  await expect(add).toHaveAttribute('aria-pressed', 'false')
  await add.focus()
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Show the list' }).last().click()
  const toGet = page.getByRole('list', { name: 'To get' })
  await expect(toGet.getByText(title, { exact: true })).toBeVisible()
  await expect(toGet.getByRole('link', { name: 'Beatport' })).toHaveAttribute('href', /^https:\/\/www\.beatport\.com\/search\?q=/)
  await page.getByRole('button', { name: `Take ${title} off the list` }).click()
  await expect(page.getByRole('heading', { name: 'Nothing to get yet' })).toBeVisible()
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(toGet.getByRole('listitem')).toHaveCount(1)

  await page.goto('/#/friends')
  await page.getByRole('button', { name: 'Remove Oru' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'See what your friends play' })).toBeVisible()
})

test('a shared folder: start, find a friend, stop', async ({ page }) => {
  const folder = `${FIRST_MUSIC}/../cloud`
  rmSync(folder, { recursive: true, force: true })
  mkdirSync(folder)
  cpSync(`${FIRST_MUSIC}/../Oru.cratewise-share`, `${folder}/Oru.cratewise-share`)
  await page.goto('/#/share')
  await page.getByLabel('Your name').fill('Test DJ')
  await page.getByRole('button', { name: 'In a shared folder' }).click()
  const start = page.getByRole('button', { name: 'Start sharing here' })
  await expect(start).toBeDisabled()
  await page.getByRole('textbox', { name: 'Folder' }).fill(`${folder}/nowhere`)
  await start.click()
  await expect(page.getByRole('alert')).toHaveText("This folder can't be found.")
  expect(existsSync(`${folder}/test dj.cratewise-share`)).toBe(false)
  await page.getByRole('textbox', { name: 'Folder' }).fill(folder)
  await start.click()
  await expect(page.getByText('Your library is in the folder.')).toBeVisible()
  expect(existsSync(`${folder}/test dj.cratewise-share`)).toBe(true)

  await page.goto('/#/friends')
  await page.getByRole('region', { name: 'New in the shared folder' }).getByRole('button', { name: 'Add Oru' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Oru' })).toBeVisible()
  await page.goto('/#/friends')
  await expect(page.getByRole('list', { name: 'Friends' }).getByText('Oru', { exact: true })).toBeVisible()
  rmSync(`${folder}/Oru.cratewise-share`)
  await page.getByRole('button', { name: 'Look now' }).click()
  await expect(page.getByText('No longer shared in the folder')).toBeVisible()

  await page.goto('/#/share')
  await page.getByRole('button', { name: 'Stop sharing…' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Stop sharing' }).click()
  await expect(page.getByText('Your file is removed from the folder')).toBeVisible()
  expect(existsSync(`${folder}/test dj.cratewise-share`)).toBe(false)
  await page.goto('/#/friends')
  await page.getByRole('button', { name: 'Remove Oru' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'See what your friends play' })).toBeVisible()
})

test('studio: the structure of a song as a new Live set', async ({ page }) => {
  await page.goto('/#/studio')
  await page.getByRole('button', { name: 'Structure of a song…' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('searchbox').fill('Hollow Bloom')
  const saved = page.waitForEvent('download')
  await dialog.getByRole('list', { name: 'Songs' }).getByRole('button', { name: /^Hollow Bloom/ }).first().click()
  expect((await saved).suggestedFilename()).toBe('Hollow Bloom - structure.als')
  await expect(page.getByText(/^Saved to your Downloads folder: an empty Live set/)).toBeVisible()
})

test('studio: my track from a file against two references, switched by ear', async ({ page }) => {
  const dialog = page.getByRole('dialog')
  // A file from a folder: go to the folder of a song by its path.
  const song = (await (await page.request.get('/api/tracks?q=Wisłą')).json()).items[0].path as string
  const parts = song.split(/[\\/]/)
  const folder = song.slice(0, song.length - parts.at(-1)!.length - 1)
  await page.route('**/api/fs/folders**', async (r) => {
    const url = new URL(r.request().url())
    if (!url.searchParams.get('path')) url.searchParams.set('path', folder)
    await r.continue({ url: url.href })
  })
  await page.goto('/#/studio')
  await page.getByRole('button', { name: 'Choose my track…' }).click()
  await dialog.getByRole('button', { name: 'Up', exact: true }).click()
  await dialog.getByRole('button', { name: parts.at(-2)!, exact: true }).click()
  await dialog.getByRole('button', { name: parts.at(-1)!, exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Now add a reference' })).toBeVisible()
  for (const q of ['Hollow Bloom', 'Glass Dunes']) {
    await page.getByRole('button', { name: 'Add a reference…' }).click()
    await dialog.getByRole('searchbox').fill(q)
    await dialog.getByRole('list', { name: 'Songs' }).getByRole('button', { name: new RegExp(`^${q}`) }).first().click()
  }
  await expect(page.getByRole('heading', { name: 'What differs' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('region', { name: 'Listen' }).getByRole('button', { name: 'Play' }).click()
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible()
  await page.keyboard.press('2')
  const who = page.getByRole('group', { name: 'Which song you hear' })
  await expect(who.getByRole('button').nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('table', { name: 'Loudness' }).getByRole('row')).toHaveCount(6)
  // How they are built: a part plays from where it starts.
  const map = page.getByRole('region', { name: 'Arrangement' })
  await map.getByRole('group', { name: 'Parts of My track' }).getByRole('button', { name: /^Drop 24 bars/ }).click({ timeout: 30000 })
  await map.getByRole('button', { name: 'Stop my track' }).click()
  await expect(map.getByRole('button', { name: 'Stop my track' })).toHaveCount(0)
  // The tone of the kick, for each of the songs or that it isn't clear.
  const kicks = page.getByRole('table', { name: 'Kick' }).getByRole('row')
  await expect(kicks).toHaveCount(4, { timeout: 30000 })
  await expect(kicks.filter({ hasText: /around [A-G]b? .*Hz.*ms/ }).first()).toBeVisible()
  // The choice survives a look at another page; the sound stops.
  await page.goto('/#/library')
  await page.goto('/#/studio')
  await expect(page.getByRole('heading', { name: 'What differs' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Listen' }).getByRole('button', { name: 'Play' })).toBeVisible()
  await page.getByRole('button', { name: 'Take out Hollow Bloom' }).click()
  await expect(page.getByText('Your reference', { exact: true })).toBeVisible({ timeout: 30000 })
})

test('versions: bounces are found, compared, heard in step, and notes stay', async ({ page }, info) => {
  // Notes left over from an earlier run.
  for (const n of await (await page.request.get('/api/versions/notes?song=night%20bus')).json()) await page.request.delete(`/api/versions/notes/${n.id}`, { headers: { 'X-Cratewise': '1' } })
  // Real bounces: the second one is quieter and has a longer start.
  const folder = info.outputPath('Bounces é')
  mkdirSync(folder)
  writeFileSync(join(folder, 'Night Bus v1.wav'), bounce(0, 1))
  writeFileSync(join(folder, 'Night Bus v2.wav'), bounce(8, 0.5))
  utimesSync(join(folder, 'Night Bus v1.wav'), 1_700_000_000, 1_700_000_000)
  await page.goto('/#/studio')
  await page.getByRole('button', { name: 'Its versions' }).click()
  await page.getByRole('button', { name: /^(Choose the folder of my bounces|Change)…/ }).click() // kept from an earlier run
  await page.getByRole('dialog').getByLabel('Folder').fill(folder)
  await page.getByRole('button', { name: 'Show my tracks' }).click()
  const track = page.getByRole('button', { name: /^Night Bus 2 versions/ })
  await track.click()
  const changed = page.getByRole('region', { name: 'What changed' })
  await expect(changed.getByRole('button', { name: /8\.0 seconds\)? added/ })).toBeVisible({ timeout: 45000 })
  await expect(changed.getByText(/6\.\d dB quieter than before/)).toBeVisible()
  await changed.getByRole('button', { name: /added/ }).click()
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible()
  await page.keyboard.press('2')
  await expect(page.getByRole('group', { name: 'Which version you hear' }).getByRole('button', { name: 'Older' })).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Stop', exact: true }).click()
  // A note, ticked, removed and brought back.
  await page.getByRole('textbox', { name: 'Note at this moment' }).fill('Kick too loud')
  await page.keyboard.press('Enter')
  await expect(track).toHaveAccessibleName(/1 open note$/)
  await page.getByRole('checkbox', { name: 'Done: Kick too loud' }).check()
  await expect(track).not.toHaveAccessibleName(/open note/)
  await page.getByRole('button', { name: 'Remove note: Kick too loud' }).click()
  await page.getByRole('button', { name: 'Undo' }).click()
  await page.reload()
  await track.click()
  await expect(page.getByRole('checkbox', { name: 'Done: Kick too loud' })).toBeChecked()
  // The other way round.
  await expect(changed).toBeVisible({ timeout: 45000 })
  await page.getByRole('combobox', { name: 'Newer version' }).click()
  await page.getByRole('option', { name: /v1/ }).click()
  await expect(changed.getByRole('button', { name: /taken out/ })).toBeVisible({ timeout: 45000 })
})

test('versions: a bounce exported again under the same name is read again', async ({ page }, info) => {
  const folder = info.outputPath('Bounces')
  mkdirSync(folder)
  writeFileSync(join(folder, 'Day Bus v1.wav'), bounce(0, 1))
  await page.goto('/#/studio?view=versions')
  await page.getByRole('button', { name: /^(Choose the folder of my bounces|Change)…/ }).click()
  await page.getByRole('dialog').getByLabel('Folder').fill(folder)
  await page.getByRole('button', { name: 'Show my tracks' }).click()
  const heard: string[] = []
  page.on('request', (r) => r.url().includes('/api/reference/clip') && heard.push(r.url()))
  const listen = async () => {
    await page.getByRole('button', { name: /^Day Bus/ }).click()
    await page.getByRole('main').getByRole('button', { name: 'Play', exact: true }).click({ timeout: 45000 })
    await page.getByRole('button', { name: 'Stop', exact: true }).click()
  }
  await listen()
  writeFileSync(join(folder, 'Day Bus v1.wav'), bounce(0, 1))
  await listen()
  expect(heard).toHaveLength(2)
  expect(heard[1]).toBe(heard[0]) // the same place: only the file is another one
})

/** 40 seconds of kicks and random hits as WAV; `more` seconds of other hits come first. */
function bounce(more: number, level: number): Buffer {
  const rate = 22050
  const part = (seconds: number, seed: number) => {
    const x = new Float32Array(seconds * rate)
    const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647
    for (let k = 0; k < seconds * 10; k++) {
      const [from, hz, loud] = [Math.floor(random() * (x.length - rate / 2)), 60 + random() ** 2 * 5000, 0.05 + random() * 0.12]
      for (let i = 0; i < rate / 2; i++) x[from + i] += loud * Math.sin((2 * Math.PI * hz * i) / rate) * Math.exp((-i / rate) * 9)
    }
    return x
  }
  const x = [...(more ? part(more, 77) : []), ...part(40, 5)]
  const out = Buffer.alloc(44 + x.length * 2)
  out.write('RIFF', 0)
  out.writeUInt32LE(36 + x.length * 2, 4)
  out.write('WAVEfmt ', 8)
  out.writeUInt32LE(16, 16)
  out.writeUInt16LE(1, 20)
  out.writeUInt16LE(1, 22)
  out.writeUInt32LE(rate, 24)
  out.writeUInt32LE(rate * 2, 28)
  out.writeUInt16LE(2, 32)
  out.writeUInt16LE(16, 34)
  out.write('data', 36)
  out.writeUInt32LE(x.length * 2, 40)
  x.forEach((s, i) => out.writeInt16LE(Math.round(Math.max(-1, Math.min(1, s * level)) * 32767), 44 + i * 2))
  return out
}

test('build a set: settings, keep, swap, never, undo, save', async ({ page }) => {
  await page.goto('/#/playlists')
  await page.getByRole('link', { name: 'Build a set…' }).click()
  const set = page.getByRole('list', { name: 'The set' })
  const names = () => set.locator('.song b').allTextContents()
  await page.getByLabel('Length, minutes').fill('10')
  await page.getByLabel('Per song, minutes').fill('1')
  await expect.poll(async () => (await names()).length).toBeGreaterThan(8)
  const rise = page.waitForResponse((r) => r.url().endsWith('/api/sets/build') && r.request().postDataJSON().shape === 'build')
  await page.getByRole('radio', { name: /^Rise/ }).check()
  const drawn = (await (await rise).json()).songs.map((s: { track: { title: string } }) => s.track.title)
  await expect.poll(names).toEqual(drawn)
  await expect(page.locator('.result')).toHaveAttribute('aria-busy', 'false')
  const first = await names()

  // What is kept stays in every other draft.
  await set.locator('.song').nth(2).getByRole('button', { name: /^Keep/ }).click()
  await page.getByRole('button', { name: 'Another draft' }).click()
  await expect.poll(names).not.toEqual(first)
  expect((await names())[2]).toBe(first[2])

  const before = await names()
  await set.locator('.song').nth(4).getByRole('button', { name: /^Another song/ }).click()
  const others = page.getByRole('list', { name: 'Other songs for this place' })
  await expect(others.locator('b').first()).toBeVisible()
  // One whose title isn't in the set yet, to see that it changed: a remix can share it.
  const titles = await others.locator('b').allTextContents()
  const pick = titles.findIndex((t) => !before.includes(t))
  expect(pick).toBeGreaterThanOrEqual(0)
  const other = titles[pick]
  await others.getByRole('button', { name: /^Take/ }).nth(pick).click()
  await expect.poll(async () => (await names())[4]).toBe(other)
  await expect(set.getByRole('listitem').nth(4).getByRole('button', { name: /^Keep/ })).toHaveAttribute('aria-pressed', 'true')

  const swapped = await names()
  const whole = () => set.locator('.song .what').allTextContents()
  const sixth = (await whole())[6]
  await set.locator('.song').nth(6).getByRole('button', { name: /^More for/ }).click()
  await page.getByRole('menuitem', { name: 'Never in this set' }).click()
  await expect.poll(async () => (await whole())[6]).not.toBe(sixth)
  expect((await names()).filter((_, i) => i !== 6)).toEqual(swapped.filter((_, i) => i !== 6))
  await page.getByText(/^Left out:/).click()
  await expect(page.getByText('never in this set').first()).toBeVisible()
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect.poll(names).toEqual(swapped)
  await set.locator('.song').nth(3).getByRole('button', { name: /^More for/ }).click() // two songs can share a title
  await page.getByRole('menuitem', { name: 'Play it first' }).click()
  await expect.poll(async () => (await names())[0]).toBe(swapped[3])

  // The draft is still there after a look elsewhere; saved, it is an own playlist.
  const done = await names()
  await page.goto('/#/library')
  await page.goto('/#/set')
  await expect.poll(names).toEqual(done)
  await page.getByRole('button', { name: 'Use this…' }).click()
  await page.getByRole('dialog').getByRole('textbox', { name: 'Name' }).fill('Friday set')
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Friday set' })).toBeVisible()
  await expect.poll(() => page.locator('ol .title a').allTextContents()).toHaveLength(done.length)
})

test('hear the transitions: play, length, earlier, next, close', async ({ page }) => {
  test.setTimeout(90_000) // reads and cuts whole songs, slow on GitHub's machines
  await page.goto('/#/set?playlist=1')
  // Songs that fit together: too far apart in tempo there is only a straight cut.
  const fits = page.waitForResponse((r) => r.url().endsWith('/api/sets/build') && /"bpm_min":118,"bpm_max":128/.test(r.request().postData() ?? ''))
  await page.getByLabel('Slowest BPM').fill('118')
  await page.getByLabel('Fastest BPM').fill('128')
  await fits
  await page.getByRole('button', { name: 'Hear the transitions' }).click()
  const box = page.getByRole('dialog', { name: 'Hear the transitions' })
  const slider = box.getByRole('slider', { name: 'Position in the transition' })
  const at = async () => Number(await slider.getAttribute('aria-valuenow'))
  // It plays by itself, and the clock runs.
  await expect(box.getByRole('button', { name: 'Pause' })).toBeVisible({ timeout: 45_000 })
  await expect.poll(at).toBeGreaterThan(1)
  await box.getByRole('button', { name: 'Pause' }).click()
  const stopped = await at()
  await page.waitForTimeout(700)
  expect(await at()).toBe(stopped)
  await slider.focus()
  await page.keyboard.press('ArrowRight')
  await expect.poll(at).toBeGreaterThan(stopped)
  await page.keyboard.press('Space')
  await expect(box.getByRole('button', { name: 'Pause' })).toBeVisible()

  await box.getByRole('button', { name: 'Cut' }).click()
  await expect(box.locator('.both')).toHaveCount(0, { timeout: 45_000 })
  await box.getByRole('button', { name: '8 bars', exact: true }).click()
  await expect(box.locator('.both')).toHaveCount(1, { timeout: 45_000 })
  const out = box.locator('.song').first().getByText(/Goes out from/)
  const before = await out.textContent()
  await box.getByRole('button', { name: /: 8 bars earlier/ }).first().click()
  await expect.poll(() => out.textContent(), { timeout: 45_000 }).not.toBe(before)

  await page.keyboard.press('n')
  await expect(box.getByText('Transition 2 of')).toBeVisible()
  await expect(box.getByRole('button', { name: 'Pause' })).toBeVisible({ timeout: 45_000 })
  await page.keyboard.press('Escape')
  await expect(box).toHaveCount(0)
  await expect(page.getByRole('list', { name: 'The set' })).toBeVisible()
  // Every step between two songs has it, not only the hard ones.
  const songs = await page.locator('ol .song').count()
  await expect(page.getByRole('list', { name: 'The set' }).getByText('Hear it')).toHaveCount(songs - 1)
})

/** Answers to `part` wait until `open()` is called. */
async function hold(page: Page, part: RegExp) {
  let open = () => {}
  const gate = new Promise<void>((done) => (open = done))
  await page.route(part, async (route) => {
    const answer = await route.fetch()
    await gate
    await route.fulfill({ response: answer })
  })
  return open
}

test('issues: while another kind loads, nothing can be done to the one before', async ({ page }) => {
  await page.goto('/#/issues')
  const all = page.getByRole('button', { name: /^Ignore( all .*)?$/ })
  await expect(all).toBeVisible()
  const kinds = (await (await page.request.get('/api/issues/summary')).json()).filter((k: { open: number }) => k.open)
  const now = (await page.locator('tbody tr').count()) - 1
  const open = await hold(page, /\/api\/issues\?/)
  await page.goto(`/#/issues?kind=${kinds.at(-1).kind}`)
  await expect(all).toBeHidden()
  expect(now).toBeGreaterThanOrEqual(0)
  open()
  await expect(all).toBeVisible()
})

test('playlists: a slow one does not take the place of the one opened after it', async ({ page }) => {
  const lists = await (await page.request.get('/api/playlists')).json()
  const [a, b] = lists
  const open = await hold(page, new RegExp(`/api/playlists/${a.id}$`))
  await page.goto(`/#/playlists?id=${a.id}`)
  await page.goto(`/#/playlists?id=${b.id}`)
  await expect(page.getByRole('heading', { name: b.name, exact: true })).toBeVisible()
  open()
  await page.waitForTimeout(700)
  await expect(page.getByRole('heading', { name: b.name, exact: true })).toBeVisible()
})

test('build a set: two moves right after each other both count', async ({ page }) => {
  await page.goto('/#/set')
  await page.getByLabel('Length, minutes').fill('10')
  await page.getByLabel('Per song, minutes').fill('1')
  const names = () => page.getByRole('list', { name: 'The set' }).locator('.song b').allTextContents()
  await expect.poll(async () => (await names()).length).toBeGreaterThan(8)
  await expect(page.locator('.result')).toHaveAttribute('aria-busy', 'false')
  const was = await names()
  const open = await hold(page, /\/api\/sets\/describe/)
  const move = async (i: number, how: string) => {
    await page.locator('.song').nth(i).getByRole('button', { name: /^More for/ }).click()
    await page.getByRole('menuitem', { name: how }).click()
  }
  await move(3, 'Play it first')
  await move(5, 'One later')
  const want = [was[3], was[0], was[1], was[2], was[4], was[6], was[5], ...was.slice(7)]
  await expect.poll(names).toEqual(want)
  open()
  await page.waitForTimeout(700)
  expect(await names()).toEqual(want)
})

test('build a set: a setting changed just before a move still counts', async ({ page }) => {
  await page.goto('/#/set')
  await page.getByLabel('Length, minutes').fill('10')
  await page.getByLabel('Per song, minutes').fill('1')
  const names = () => page.getByRole('list', { name: 'The set' }).locator('.song b').allTextContents()
  await expect.poll(async () => (await names()).length).toBeGreaterThan(8)
  await expect(page.locator('.result')).toHaveAttribute('aria-busy', 'false')
  const was = await names()
  const asked: { minutes: number; keep: unknown[] }[] = []
  page.on('request', (r) => r.url().endsWith('/api/sets/build') && asked.push(r.postDataJSON()))
  const open = await hold(page, /\/api\/sets\/build/)
  await page.getByLabel('Length, minutes').fill('14')
  await expect.poll(() => asked.length).toBe(1)
  await page.locator('.song').nth(3).getByRole('button', { name: /^More for/ }).click()
  await page.getByRole('menuitem', { name: 'Play it first' }).click()
  open()
  await expect.poll(async () => (await names()).length).toBeGreaterThan(was.length)
  expect((await names())[0]).toBe(was[3]) // the move stays
  await page.waitForTimeout(700)
  expect(asked.map((a) => [a.minutes, a.keep.length])).toEqual([[14, 0], [14, 1]]) // and it isn't built over and over
})

test('cues: when one is not saved, those set after it go too', async ({ page }) => {
  await openLibrary(page)
  await openCues(page)
  const pads = page.getByRole('region', { name: 'Hot cues' })
  const id = /of=(\d+)/.exec(page.url())![1]
  const stored = async () => ((await (await page.request.get(`/api/tracks/${id}/cues`)).json()).cues as { slot: number }[]).map((c) => c.slot)
  await expect.poll(stored).toContain(0)
  const before = await stored()
  let sent = 0
  await page.route(`**/api/tracks/${id}/cues`, async (r) => {
    if (r.request().method() !== 'PUT' || sent++) return r.continue()
    await new Promise((done) => setTimeout(done, 500))
    await r.fulfill({ status: 409, json: { detail: 'The cues of this song were changed in another window.' } })
  })
  await page.keyboard.press('Digit7')
  await page.keyboard.press('Digit8')
  await expect(page.getByText('changed in another window')).toBeVisible()
  await expect(pads.getByRole('button', { name: 'H Set hot cue here' })).toBeVisible()
  await page.waitForTimeout(500)
  expect(await stored()).toEqual(before)
  expect(sent).toBe(1)
  await page.keyboard.press('Digit7') // and the next one is saved again
  await expect.poll(stored).toContain(6)
  await page.keyboard.press('Shift+Digit7')
  await expect.poll(stored).toEqual(before)
})

test('duplicates: Enter resolves the group reached with the arrows after a click', async ({ page }) => {
  await page.goto('/#/duplicates')
  const entry = (i: number) => page.locator(`[data-index="${i}"]`)
  await entry(1).click()
  await expect(entry(1)).toHaveAttribute('aria-current', 'true')
  await page.keyboard.press('ArrowDown')
  await expect(entry(2)).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog').getByText('Nothing is deleted')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(entry(2)).toHaveAttribute('aria-current', 'true')
})

test("a friend's songs appear once the comparison is done, also if there were none before", async ({ page }) => {
  await page.goto('/#/friends')
  await page.getByLabel("A friend's library file").setInputFiles(`${FIRST_MUSIC}/../Oru.cratewise-share`)
  await expect(page.getByRole('heading', { level: 1, name: 'Oru' })).toBeVisible()
  await expect(page.getByRole('group', { name: 'Which songs' }).getByRole('button', { name: /^We both \d/ })).toBeVisible()
  // As on the first visit: the comparison is still running, so nothing is known to be in common.
  const job = (await (await page.request.get('/api/jobs')).json()).items.find((j: { kind: string }) => j.kind === 'friend_compare').id
  let done = () => {}
  const compared = new Promise<void>((r) => (done = r))
  let known = false
  await page.route(/\/api\/friends\/\d+\/tracks/, async (r) => {
    if (known) return r.continue()
    await r.fulfill({ json: { items: [], total: 0 } })
  })
  await page.route(/\/api\/friends\/\d+\/compare$/, async (r) => {
    if (r.request().method() !== 'POST') return r.continue()
    await compared
    await r.fulfill({ json: { counts: null, fresh: false, job } })
  })
  await page.goto(page.url() + '&have=both')
  await page.reload()
  await expect(page.getByRole('button', { name: /^We both$/ })).toBeVisible()
  await expect(page.getByRole('main').getByText(/in common/i).first()).toBeVisible()
  known = true
  done()
  await expect(page.getByRole('table', { name: "Oru's songs" }).getByRole('row').nth(1)).toContainText(/I have it|Another edit/)
  await page.goto('/#/friends')
  await page.getByRole('button', { name: 'Remove Oru' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Remove Oru' })).toHaveCount(0)
})

test('playlists: a song opens beside the list, its cues are set from there, and Back leads to the list', async ({ page }) => {
  test.setTimeout(120_000)
  for (const id of [1, 2]) { // an imported one and an own one
    await page.goto(`/#/playlists?id=${id}`)
    const list = page.getByRole('main').getByRole('list').filter({ has: page.getByRole('button', { name: /^Listen to / }) }).first()
    const songs = list.getByRole('link').filter({ hasNotText: /^(Beatport|Bandcamp)$/ })
    const second = (await songs.nth(1).textContent())!
    await songs.first().click()
    const panel = page.getByRole('region', { name: 'Track', exact: true })
    await expect(panel.getByRole('heading', { level: 2 })).toBeVisible()
    await expect(page).toHaveURL(new RegExp(`playlists\\?id=${id}&track=\\d+`))
    await expect(songs.first()).toHaveAttribute('aria-current', 'true')
    await panel.getByRole('button', { name: 'Next', exact: true }).click()
    await expect(songs.nth(1)).toHaveAttribute('aria-current', 'true')
    const here = page.url()

    // The songs of the playlist are prepared one after another.
    await panel.getByRole('button', { name: 'Set cues' }).click()
    // Reads the whole song and finds its beats: 10 s and more on a busy machine.
    await expect(page.getByRole('region', { name: 'Hot cues' })).toBeVisible({ timeout: 40_000 })
    await expect(page.getByRole('heading', { level: 1 })).toContainText(second)
    const cues = page.url()
    // The next song comes slowly: left before it is there, it must not follow to the list.
    const next = /\/api\/tracks\/\d+\/cues$/
    await page.route(next, async (r) => { await new Promise((done) => setTimeout(done, 700)); await r.continue() })
    const late = page.waitForResponse(next)
    await page.getByRole('button', { name: /^Next/ }).first().click()
    await expect(page).not.toHaveURL(cues)
    // Closed before the slow list is there: the focus still lands on the song.
    const slow = new RegExp(`/api/playlists/${id}$`)
    await page.route(slow, async (r) => { await new Promise((done) => setTimeout(done, 1500)); await r.continue() })
    await page.getByRole('button', { name: 'Back', exact: true }).click()
    await expect(page).toHaveURL(here)
    await expect(panel).toBeVisible()
    await expect(songs).toHaveCount(0)
    await (await late).finished()
    await page.waitForTimeout(200)
    await expect(page).toHaveURL(here)
    await page.unroute(next)

    await page.keyboard.press('Escape')
    await expect(panel).toHaveCount(0)
    await expect(page).toHaveURL(new RegExp(`playlists\\?id=${id}$`))
    await expect(songs.nth(1)).toBeFocused()
  }
})

test('key wheel: arrows go around it and between the rings, and Enter filters', async ({ page }) => {
  await openLibrary(page)
  await page.goto('/#/library')
  await page.getByRole('button', { name: 'Filters' }).click()
  await page.getByRole('button', { name: 'Any key' }).click()
  const wheel = page.getByRole('group', { name: 'Camelot wheel' }).last()
  const key = (name: string) => wheel.getByRole('button', { name: new RegExp(`^${name}, `) })
  await expect(wheel.locator('[tabindex="0"]')).toHaveCount(1) // one stop for the Tab key
  await key('12B').focus()
  await page.keyboard.press('ArrowRight')
  await expect(key('1B')).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(key('1A')).toBeFocused()
  await page.keyboard.press('ArrowLeft')
  await expect(key('12A')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/key=12A/)
  await expect(key('12A')).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Enter')
  await expect(page).not.toHaveURL(/key=/)
})

test("a friend's song I am asked about: listen, answer, change my mind", async ({ page }) => {
  await page.goto('/#/friends')
  await page.getByLabel("A friend's library file").setInputFiles(`${FIRST_MUSIC}/../Oru.cratewise-share`)
  const group = (name: RegExp) => page.getByRole('group', { name: 'Which songs' }).getByRole('button', { name })
  await expect(group(/^Not sure \d/)).toBeVisible()
  const number = async () => Number((await group(/^Not sure/).textContent())!.replace(/\D/g, ''))
  const before = await number()
  expect(before).toBeGreaterThan(0)
  await group(/^Not sure/).click()
  const row = page.getByRole('table', { name: "Oru's songs" }).getByRole('row').nth(1)
  await row.getByRole('button', { name: /^Listen to my copy/ }).click()
  await row.getByRole('button', { name: /^Pause my copy/ }).click()
  const same = row.getByRole('button', { name: /^Same song/ })
  await same.focus()
  await page.keyboard.press('Enter')
  await expect(same).toHaveAttribute('aria-pressed', 'true')
  await expect(same).toBeFocused() // the song stays until the list is opened again
  await expect.poll(number).toBe(before - 1)
  await row.getByRole('button', { name: /^Not the same/ }).click()
  await expect(same).toHaveAttribute('aria-pressed', 'false')
  const title = (await row.locator('.song b').textContent())!
  await group(/^Only they/).click()
  await page.getByRole('searchbox', { name: "Search Oru's songs" }).fill(title)
  await page.getByRole('button', { name: `${title}: take my answer back` }).click()
  await expect.poll(number).toBe(before)
  await page.goto('/#/friends')
  await page.getByRole('button', { name: 'Remove Oru' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Remove Oru' })).toHaveCount(0)
})

test('answering: a comparison that ends meanwhile moves no song away', async ({ page }) => {
  await page.goto('/#/friends')
  await page.getByLabel("A friend's library file").setInputFiles(`${FIRST_MUSIC}/../Oru.cratewise-share`)
  const unsure = page.getByRole('group', { name: 'Which songs' }).getByRole('button', { name: /^Not sure \d/ })
  await expect(unsure).toBeVisible()
  const job = (await (await page.request.get('/api/jobs')).json()).items.find((j: { kind: string }) => j.kind === 'friend_compare').id
  const friend = page.url().match(/id=(\d+)/)![1]
  const now = await (await page.request.get(`/api/friends/${friend}/compare`)).json()
  let end = () => {}
  const running = new Promise<void>((r) => (end = r))
  await page.route(/\/api\/friends\/\d+\/compare$/, async (r) => {
    if (r.request().method() === 'POST') return r.fulfill({ json: { ...now, fresh: false, job } })
    await running
    await r.continue()
  })
  // The list of jobs may arrive after the answer that names the job.
  await page.route('**/api/jobs/stream', async (r) => {
    await new Promise((later) => setTimeout(later, 1500))
    await r.continue()
  })
  await page.reload()
  const listed = page.waitForResponse(/have=unsure/)
  await unsure.click()
  await listed
  const row = page.getByRole('table', { name: "Oru's songs" }).getByRole('row').nth(1)
  const same = row.getByRole('button', { name: /^Same song/ })
  await expect(same).toBeVisible()
  const title = (await row.locator('.song b').textContent())!
  await same.click()
  await expect(same).toHaveAttribute('aria-pressed', 'true')
  const told = page.waitForResponse((r) => r.request().method() === 'GET' && /\/compare$/.test(r.url()))
  end()
  await told
  await page.waitForTimeout(500) // a list read again would be there by now
  await expect(row.locator('.song b')).toHaveText(title)
  await same.click() // the answer is taken back on the same song
  await expect(same).toHaveAttribute('aria-pressed', 'false')
  await page.unroute(/\/api\/friends\/\d+\/compare$/)
  await page.goto('/#/friends')
  await page.getByRole('button', { name: 'Remove Oru' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Remove Oru' })).toHaveCount(0)
})

test('leaving a page while its search is still typing leaves it for good', async ({ page }) => {
  await openLibrary(page)
  await page.goto('/#/library')
  const box = page.getByRole('searchbox').first()
  await box.fill('a')
  await expect(page).toHaveURL(/q=a/)
  // The search is due in the moment between the new address and the page change.
  await box.evaluate(async (e: HTMLInputElement) => {
    e.value = 'ab'
    e.dispatchEvent(new Event('input', { bubbles: true }))
    await Promise.resolve()
    const until = performance.now() + 400
    while (performance.now() < until);
    location.hash = '#/friends'
  })
  await page.waitForTimeout(500)
  await expect(page).toHaveURL(/#\/friends$/)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
})

/** Drag a piece out of a picture, across and to the back. */
async function cut(page: Page, picture: Locator) {
  await expect(picture).toBeVisible()
  const b = (await picture.boundingBox())!
  await page.waitForTimeout(1200) // it rises first
  await page.mouse.move(b.x + b.width * 0.35, b.y + b.height * 0.8)
  await page.mouse.down()
  await page.mouse.move(b.x + b.width * 0.62, b.y + b.height * 0.62, { steps: 6 })
  await page.mouse.up()
}

test('the picture on the Overview: read it, let one genre shape it, take a piece out', async ({ page }) => {
  await page.goto('/#/overview')
  const land = page.getByRole('group', { name: /^Tempo and energy/ })
  await land.focus()
  await page.keyboard.press('ArrowRight') // starts where most songs are
  await expect(land).toHaveAccessibleName(/\d+ BPM.* songs?$/)
  const genre = page.getByRole('group', { name: 'Which music' }).getByRole('button').nth(1)
  const drawn = page.waitForResponse(/tracks\/land.*genre=/)
  await genre.click()
  await expect(genre).toHaveAttribute('aria-pressed', 'true')
  await drawn
  await land.focus()
  await page.keyboard.press('ArrowRight')
  await expect(land).toHaveAccessibleName(/\d+ BPM.* songs?$/)
  await page.keyboard.press('Shift+ArrowRight')
  await page.keyboard.press('Shift+ArrowUp')
  await page.keyboard.press('Enter')
  const open = page.getByRole('button', { name: 'Open in the Library' })
  await expect(open).toBeVisible()
  await page.getByRole('button', { name: 'Put the piece back' }).click()
  await expect(open).toHaveCount(0)

  await cut(page, land)
  const said = (await page.getByRole('status').filter({ hasText: /\d songs? / }).textContent())!
  await open.click()
  await expect(page).toHaveURL(/#\/library\?.*bpm_m(in|ax)=/)
  await expect(page).toHaveURL(/energy_m(in|ax)=/)
  await expect(page.getByText(new RegExp(`^${said.trim().match(/^[\d,]+/)![0]} songs?$`)).first()).toBeVisible() // as many as it said
})

test('any two attributes make a picture, and any of them is a filter', async ({ page }) => {
  await page.goto('/#/library')
  await page.getByRole('button', { name: 'Explore', exact: true }).click()
  await page.getByRole('combobox', { name: 'Across' }).click()
  await page.getByRole('option', { name: 'Loudness' }).click()
  const land = page.getByRole('group', { name: /^Loudness and energy/ })
  await cut(page, land)
  await expect(page).toHaveURL(/dims=loudness/)
  await page.getByRole('button', { name: 'Every song' }).click()
  await page.getByRole('combobox', { name: 'Up' }).click()
  await page.getByRole('option', { name: 'Tempo' }).click()
  await page.reload()
  await expect(land).toBeVisible() // the axes are remembered
  await page.goto('/#/library')
  await page.getByRole('button', { name: 'List', exact: true }).click()

  await page.getByRole('button', { name: 'Filters', exact: true }).click()
  await page.getByRole('button', { name: 'Any character' }).click()
  // Measured things come first, one group at a time.
  await page.locator('summary', { hasText: 'Groove' }).click()
  await expect(page.getByRole('slider', { name: 'Swing from' })).toBeVisible()
  await page.locator('summary', { hasText: 'How it feels' }).click()
  await expect(page.getByRole('slider', { name: 'Swing from' })).toBeHidden()
  const from = page.getByRole('slider', { name: 'Dark from' })
  await from.focus()
  for (let i = 0; i < 10; i++) await page.keyboard.press('ArrowRight')
  await expect(page).toHaveURL(/dims=dark%3A0\.5%3A/)
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: /^Character Dark 50–100 %/ }).click()
  await from.focus()
  await page.keyboard.press('Home')
  await expect(page).not.toHaveURL(/dims=/)
})

test('new genre maps to try: switch, go into a genre, pull a song and take it back', async ({ page }) => {
  test.slow() // these computers have no graphics chip
  const errors: string[] = []
  page.on('console', (m) => m.type() !== 'log' && /WebGL|shader|graphics/i.test(m.text()) && errors.push(m.text()))
  await page.addInitScript(() => localStorage.setItem('cratewise.space.always', 'yes'))
  await page.goto('/#/genres')
  const map = page.getByRole('img', { name: /^Map of your genres: \d/ })
  for (const style of ['Space', 'Islands', 'Glow']) {
    await page.getByRole('button', { name: style, exact: true }).click()
    await expect(map).toBeVisible()
  }
  // Close up, songs turn into their covers.
  const cover = page.waitForRequest(/artwork\?size=128/)
  const box = (await map.boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  for (let i = 0; i < 12; i++) await page.mouse.wheel(0, -180)
  await cover
  await page.getByRole('button', { name: 'Hold it still' }).click()
  // The list beside it does the same for the keyboard.
  await page.getByRole('navigation', { name: 'Top-level genres' }).getByRole('button', { name: /^Electronic/ }).press('Enter')
  await expect(page).toHaveURL(/c=\d+/)
  const say = await page.request.get('/api/genre-space').then((r) => r.json())
  const song = say.songs.find((x: [number, number[]]) => x[1].length === 1)
  const other = say.songs.find((x: [number, number[]]) => x[1].length === 1 && x[1][0] !== song[1][0])
  const place = async () => (await page.request.get('/api/genre-space').then((r) => r.json())).songs.find((x: [number]) => x[0] === song[0])[1]
  const r = await page.request.put('/api/genre-space', { headers: { 'X-Cratewise': '1' }, data: { track_id: song[0], genres: other[1] } })
  const { step } = await r.json()
  expect(await place()).toEqual(other[1])
  await page.request.post(`/api/genres/history/${step}/undo`, { headers: { 'X-Cratewise': '1' }, data: {} })
  expect(await place()).toEqual(song[1])
  expect(errors.filter((e) => !/GPU stall|fallback/i.test(e))).toEqual([])
})

test('the picture in 3D: turn it, see it from above, hold it still', async ({ page }) => {
  test.slow() // these computers have no graphics chip
  const errors: string[] = []
  page.on('console', (m) => m.type() !== 'log' && /3D|WebGL|shader/i.test(m.text()) && errors.push(m.text()))
  await page.addInitScript(() => localStorage.setItem('cratewise.space.always', 'yes'))
  await page.goto('/#/overview')
  await page.getByRole('button', { name: 'Turn left' }).click()
  const above = page.getByRole('button', { name: 'From above' })
  await above.click()
  await expect(above).toHaveAttribute('aria-pressed', 'true')
  await above.click()
  const still = page.getByRole('button', { name: 'Hold the picture still' })
  await still.click()
  await page.reload()
  await page.getByRole('button', { name: 'Move the picture' }).click() // remembered, and taken back
  await expect(still).toBeVisible()
  expect(errors.filter((e) => !/GPU stall|fallback/i.test(e))).toEqual([])
})

test('one song as a landscape: a click plays from there, the arrows go through it', async ({ page }) => {
  test.slow()
  await page.goto('/#/library')
  await openSound(page)
  const land = page.getByRole('slider', { name: /^Place in/ })
  const at = async () => Number(await land.getAttribute('aria-valuenow'))
  const most = Number(await land.getAttribute('aria-valuemax'))
  await land.click()
  await expect(page.getByRole('main').getByRole('button', { name: 'Pause' }).first()).toBeVisible()
  await expect.poll(at).toBeGreaterThan(most * 0.2)
  await land.press('Home')
  await expect.poll(at).toBeLessThan(4)
  await page.getByRole('button', { name: '8 bars' }).click()
  await land.press('ArrowRight')
  await expect.poll(at).toBeGreaterThanOrEqual(5)
  await page.goto('/#/sound?id=999999')
  await expect(page.getByText("This song isn't here")).toBeVisible()
})

test('a playlist as a flight: every song a stop, a taste of each', async ({ page }) => {
  test.slow()
  await page.goto('/#/playlists')
  await openFlight(page)
  const songs = page.getByRole('list', { name: 'The songs in their order' }).getByRole('listitem')
  await songs.nth(1).getByRole('button', { name: /^Listen to/ }).click()
  await expect(songs.nth(1).getByRole('button', { name: /^Pause/ })).toBeVisible()
  await page.getByRole('button', { name: 'Fly through' }).click()
  await page.getByRole('button', { name: 'Stop', exact: true }).click()
  await expect(songs.nth(1).getByRole('button', { name: /^Listen to/ })).toBeVisible()
  const view = page.getByRole('group', { name: 'Views' }).getByRole('button').nth(1)
  await view.click()
  await expect(view).toHaveAttribute('aria-pressed', 'true')
  await page.reload()
  await expect(view).toHaveAttribute('aria-pressed', 'true')
})

test('the anatomy: what stands out in a song, what goes together, and to the Library', async ({ page }) => {
  await page.goto('/#/overview')
  await page.getByRole('link', { name: 'Anatomy' }).click()
  await expect(page.getByRole('heading', { name: 'What goes together in your music' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'What stands out' })).toHaveCount(0)
  await page.goto('/#/anatomy?song=3')
  const words = page.getByRole('complementary', { name: 'In words' })
  await expect(words.getByRole('heading', { name: 'What stands out' })).toBeVisible()
  const first = words.getByRole('listitem').first().getByRole('button')
  const name = (await first.locator('b').textContent())!
  await first.click()
  await expect(words.getByRole('heading', { name })).toBeVisible()
  await words.getByRole('button', { name: /^Hear the/ }).first().click()
  await expect(page.getByRole('button', { name: 'Pause' }).first()).toBeVisible()
  await words.getByRole('button', { name: /^Show the top tenth/ }).click()
  await expect(page).toHaveURL(/library\?dims=/)
  await expect.poll(() => total(page)).toBeGreaterThan(0)
  expect(await total(page)).toBeLessThan(30)
})

test('without 3D graphics the picture is a flat map', async ({ page }) => {
  await page.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...rest: unknown[]) {
      return kind === 'webgl2' ? null : (get as (...a: unknown[]) => unknown).call(this, kind, ...rest)
    } as typeof get
  })
  await page.goto('/#/overview')
  const land = page.getByRole('group', { name: /^Tempo and energy/ })
  await cut(page, land)
  await expect(page.getByRole('button', { name: 'Open in the Library' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Turn left' })).toHaveCount(0)
})

test('upgrades: hear both copies, swap one, undo it', async ({ page }) => {
  await page.goto('/#/upgrades')
  const ready = page.getByRole('region', { name: 'Ready to swap' })
  const rows = ready.getByRole('listitem')
  await expect(rows.first()).toBeVisible()
  const n = await rows.count()
  await rows.first().getByRole('button', { name: /^Listen to the old copy/ }).click()
  await expect(rows.first().getByRole('button', { name: /^Pause the old copy/ })).toBeVisible()
  await rows.first().getByRole('button', { name: /^Listen to the new copy/ }).click()
  await expect(rows.first().getByRole('button', { name: /^Pause the new copy/ })).toBeVisible()
  // Only the first one: the box for all takes the others off.
  const all = ready.getByRole('checkbox', { name: /^All/ })
  await expect(all).toBeChecked()
  await all.click()
  await expect(page.getByRole('button', { name: 'Tick what to swap' })).toBeDisabled()
  await rows.first().getByRole('checkbox').check()
  await page.getByRole('button', { name: /^Swap 1 song/ }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('Upgraded 1 song')).toBeVisible()
  await dialog.getByRole('button', { name: /^Move/ }).click()
  await expect(rows).toHaveCount(n - 1)
  await expect(page.getByText('replaced by a better copy so far')).toBeVisible()
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(rows).toHaveCount(n)
  await expect(page.getByText('replaced by a better copy so far')).toHaveCount(0)
})

test('poor quality goes on the shopping list for a better copy, and off again', async ({ page }) => {
  await page.goto('/#/issues?kind=low_bitrate')
  await page.getByRole('button', { name: 'Get better copies' }).click()
  await expect(page.getByText(/songs on the shopping list/)).toBeVisible()
  await page.goto('/#/upgrades')
  await page.getByRole('link', { name: /^Shopping list/ }).click()
  const list = page.getByRole('list', { name: 'Better copies to get' })
  await expect(list.getByRole('link', { name: 'A better copy is here' }).first()).toBeVisible()
  const songs = list.getByRole('listitem')
  const n = await songs.count()
  await songs.first().getByRole('button', { name: /off the list$/ }).click()
  await expect(songs).toHaveCount(n - 1)
  await page.getByRole('button', { name: 'Undo' }).last().click()
  await expect(songs).toHaveCount(n)
  await expect(page.getByRole('link', { name: 'Upgrades', exact: true }).first()).toBeVisible()
  // Leave the list as it was.
  const ids = (await (await page.request.get('/api/upgrades/wanted')).json()).map((w: { id: number }) => w.id)
  await page.request.put('/api/upgrades/wanted', { data: { track_ids: ids, wanted: false }, headers: { 'X-Cratewise': '1' } })
})

test('similar moments: hear one at its place, narrow down, and come back to the own song', async ({ page }) => {
  await openLibrary(page)
  await openCues(page)
  const title = (await page.getByRole('heading', { level: 1 }).textContent())!.trim()
  await page.keyboard.press('f')
  const dialog = page.getByRole('dialog', { name: 'Similar moments' })
  const rows = dialog.getByRole('list', { name: 'Songs with a similar moment' }).getByRole('listitem')
  await expect(rows.first()).toBeVisible()
  const all = await rows.count()
  await rows.first().getByRole('button', { name: /^Listen to / }).click()
  await expect(rows.first().getByRole('button', { name: /^Pause / })).toBeVisible()
  await dialog.getByRole('checkbox', { name: 'Key fits' }).check()
  await expect.poll(() => rows.count()).toBeLessThan(all)
  const looking = dialog.getByRole('group', { name: 'What to look for' })
  await looking.getByRole('button', { name: /^8 bars from here/ }).click()
  await expect(looking.getByRole('button', { name: /^8 bars from here/ })).toHaveAttribute('aria-pressed', 'true')
  await dialog.getByRole('button', { name: 'Listen to my moment' }).click()
  await expect(dialog.getByRole('button', { name: 'Pause', exact: true })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
  await page.getByRole('button', { name: 'Play', exact: true }).click() // the page still plays its own song
  await expect(page.getByRole('button', { name: 'Pause', exact: true })).toBeVisible()
})

test('samples: add a folder, find by ear and by likeness, correct a kind', async ({ page }) => {
  // A second try starts from the beginning as well.
  const headers = { 'X-Cratewise': '1' }
  const known = (await (await page.request.get('/api/samples/folders', { headers })).json()) as { folders: { id: number }[] }
  for (const f of known.folders) await page.request.delete(`/api/samples/folders/${f.id}`, { headers })
  await page.goto('/#/samples')
  await page.getByRole('main').getByRole('button', { name: 'Add', exact: true }).click()
  const list = page.getByRole('listbox', { name: 'Samples' })
  const chips = page.getByRole('group', { name: 'Kind' })
  await expect(chips.getByRole('button', { name: /^All/ })).toHaveText(/213/, { timeout: 45000 })

  // The keyboard goes through the list, and every step is heard.
  const heard: string[] = []
  page.on('request', (r) => /samples\/\d+\/audio/.test(r.url()) && heard.push(r.url()))
  await chips.getByRole('button', { name: /^Kicks/ }).click()
  await expect(chips.getByRole('button', { name: /^Kicks/ })).toHaveText(/31/)
  await list.focus()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await expect(page.getByRole('region', { name: 'Chosen sample' })).toContainText('Kick 12')
  await expect.poll(() => heard.length).toBe(2)

  await page.getByRole('button', { name: 'More like this' }).click()
  await expect(page.getByText('Sounds like Kick 12')).toBeVisible()
  await expect(list.getByRole('option').nth(1)).toContainText('Kick')
  await page.getByRole('button', { name: 'Back to all' }).click()

  // A kick like in a song: the demo songs have one on every beat.
  await page.getByRole('button', { name: 'A kick like in a song…' }).click()
  await page.getByRole('searchbox', { name: 'Search the library' }).fill('Hollow Bloom')
  await page.getByRole('list', { name: 'Songs' }).getByRole('button', { name: /^Hollow Bloom/ }).first().click()
  await expect(page.getByText(/^Kicks like in/)).toBeVisible({ timeout: 45000 })
  await expect(list.getByRole('option').first()).toContainText('Kick')
  await page.getByRole('button', { name: 'Back to all' }).click()

  await page.getByRole('button', { name: 'What fits a song…' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'My library' }).click()
  await page.getByRole('searchbox', { name: 'Search the library' }).fill('Hollow Bloom')
  await page.getByRole('list', { name: 'Songs' }).getByRole('button', { name: /^Hollow Bloom/ }).first().click()
  await expect(page.getByText(/^Fits/)).toBeVisible()
  await chips.getByRole('button', { name: /^Bass/ }).click() // of that, only the bass
  await expect(list.getByRole('option').first()).toContainText(/Bass.*(root|fifth|in the key)/)
  await expect(page.getByText(/^Fits/)).toBeVisible()
  await page.getByRole('button', { name: 'Back to all' }).click()

  await chips.getByRole('button', { name: /^Same sound twice/ }).click()
  await expect(list.getByRole('option')).toHaveCount(2)
  await list.getByRole('option').last().click()
  await expect(page.getByRole('region', { name: 'Chosen sample' })).toContainText('Kick from Harbour')

  const kind = page.getByRole('combobox', { name: /^Kind/ })
  await kind.click()
  await page.getByRole('option', { name: 'Hand drum', exact: true }).click()
  await expect(chips.getByRole('button', { name: /^Hand drums/ })).toHaveText(/1/)
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(kind).toHaveText(/Kick/)

  await page.getByRole('button', { name: 'Folders' }).click()
  await page.getByRole('button', { name: /^Take out/ }).click()
  await page.getByRole('button', { name: 'Take out', exact: true }).last().click()
  await expect(page.getByRole('dialog', { name: 'Sample folders' }).getByRole('button', { name: 'Add', exact: true })).toBeVisible()
})

test('samples: point at a star to hear it, click to choose it', async ({ page }) => {
  await page.goto('http://127.0.0.1:8802/#/samples')
  const map = page.locator('.galaxy canvas')
  await expect(page.getByRole('option').first()).toBeVisible()
  await page.waitForTimeout(1200) // the stars have come out
  const box = (await map.boundingBox())!
  const heard = page.waitForRequest(/samples\/\d+\/audio/)
  let found = false
  for (let y = 60; y < box.height - 40 && !found; y += 14)
    for (let x = 60; x < box.width - 40 && !found; x += 22) {
      await page.mouse.move(box.x + x, box.y + y)
      found = await page.locator('.galaxy .tip').isVisible()
    }
  expect(found).toBe(true)
  await heard
  const name = await page.locator('.galaxy .tip b').innerText()
  await page.mouse.down()
  await page.mouse.up()
  await expect(page.getByRole('region', { name: 'Chosen sample' })).toContainText(name)
})

test('your ear: answer by key, take one back, a result after enough, and use it', async ({ page }) => {
  test.slow()
  await page.goto('/#/judge')
  await expect(page.getByRole('region', { name: 'What helps most right now' }).getByRole('button')).toBeVisible()
  await page.getByRole('link', { name: 'Teach', exact: true }).first().click()
  await page.getByRole('link', { name: /^Peak time/ }).click()
  await expect(page.getByRole('heading', { name: 'Which one is more peak time?' })).toBeVisible()
  const titles = () => page.locator('.pair b').allTextContents()
  const bar = page.getByRole('progressbar', { name: 'Answers', exact: true })
  const before = Number(await bar.getAttribute('aria-valuenow'))
  const first = await titles()
  await page.keyboard.press('1')
  await expect(page.getByRole('region', { name: 'Song 1' }).getByRole('button', { name: /^Pause/ })).toBeVisible()
  await page.keyboard.press('ArrowRight')
  await expect(bar).toHaveAttribute('aria-valuenow', String(before + 1))
  await expect.poll(titles).not.toEqual(first)
  // The next pair starts by itself while listening.
  await expect(page.getByRole('region', { name: 'Song 1' }).getByRole('button', { name: /^Pause/ })).toBeVisible()
  await page.getByRole('button', { name: /^Undo/ }).click()
  await expect(bar).toHaveAttribute('aria-valuenow', String(before))
  expect(await titles()).toEqual(first)

  for (let n = 1; n <= 34; n++) {
    const [a, b] = await Promise.all(['Song 1', 'Song 2'].map((name) => page.getByRole('region', { name }).locator('b').innerText()))
    // This ear goes by tempo, so there is something to learn.
    const [x, y] = await Promise.all([a, b].map(async (q) => (await (await page.request.get('/api/tracks', { params: { q: q.replace(/ \(.*/, '') } })).json()).items[0].bpm))
    await page.getByRole('region', { name: x > y ? 'Song 1' : 'Song 2' }).getByRole('button', { name: /^This one/ }).click()
    await expect(bar).toHaveAttribute('aria-valuenow', String(before + n))
    await expect(page.getByRole('button', { name: /^This one/ }).first()).toBeEnabled()
  }
  const result = page.getByRole('region', { name: 'Result' })
  await page.reload()
  await expect(result.getByText('Learned from your answers')).toBeVisible()
  // Songs whose rhythm was never measured: measured from here, and the hint goes.
  const measure = page.getByRole('button', { name: /^Measur(e|ing)/ })
  if (await measure.isVisible()) {
    await measure.click()
    await expect(measure).toBeHidden({ timeout: 60_000 })
  }
  await result.getByRole('button', { name: 'Use it for all my songs' }).click()
  await result.getByRole('button', { name: 'Show the top tenth in the Library' }).click()
  await expect(page).toHaveURL(/library\?dims=peak_time/)
  await expect(page.getByRole('grid')).toHaveAttribute('aria-rowcount', /^([1-9]|1\d|2\d)$/)
  await page.goto('/#/ear?for=peak')
  await result.getByRole('button', { name: 'Stop using it' }).click()
  await expect(result.getByRole('button', { name: 'Use it for all my songs' })).toBeVisible()
})

test('a dialog lies above the edge of the menu, also while the page still fades in', async ({ page }) => {
  await page.goto('/#/overview')
  await page.getByRole('button', { name: 'Share', exact: true }).click()
  await expect(page.getByRole('dialog', { name: 'Share your landscape' })).toBeVisible()
  const hit = await page.evaluate(() => {
    document.querySelector<HTMLElement>('main > .fade')!.style.opacity = '0.99' // as in the middle of the fade
    const edge = document.querySelector('[aria-label="Width of the menu"][role="separator"]')!.getBoundingClientRect()
    return document.elementFromPoint(edge.x + edge.width / 2, 300)?.closest('[aria-label="Width of the menu"]') !== null
  })
  expect(hit).toBe(false)
})

test('share the landscape: a page that works without Cratewise and without the internet, and an image', async ({ page, browser }, info) => {
  test.slow() // two pages draw the landscape; without a graphics card that alone takes 15 s
  await page.goto('/#/overview')
  await page.getByRole('button', { name: 'Share', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Share your landscape' })
  await dialog.getByRole('textbox', { name: 'Title' }).fill('Nächte & <b>Tage</b>')
  await expect(dialog.getByRole('heading', { name: 'Nächte & <b>Tage</b>' })).toBeVisible()
  await dialog.getByRole('checkbox', { name: 'Through the years' }).uncheck()
  await expect(dialog.getByRole('button', { name: 'Through the years' })).toHaveCount(0)

  const [image] = await Promise.all([page.waitForEvent('download'), dialog.getByRole('button', { name: 'Tall image' }).click()])
  const png = readFileSync(await image.path())
  expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1080, 1350])
  await image.saveAs(info.outputPath('tall.png'))

  const [file] = await Promise.all([page.waitForEvent('download'), dialog.getByRole('button', { name: 'Interactive page' }).click()])
  expect(file.suggestedFilename()).toBe('cratewise-nachte-b-tage-b.html')
  const saved = info.outputPath('shared.html')
  await file.saveAs(saved)
  const context = await browser.newContext({ viewport: { width: 390, height: 780 }, hasTouch: true, offline: true })
  const other = await context.newPage()
  const wrong: string[] = []
  other.on('console', (m) => m.type() === 'error' && wrong.push(m.text()))
  other.on('pageerror', (e) => wrong.push(String(e)))
  other.on('request', (r) => /^(file|data):/.test(r.url()) || wrong.push(r.url()))
  await other.goto(pathToFileURL(saved).href)
  await expect(other.getByRole('heading', { name: 'Nächte & <b>Tage</b>' })).toBeVisible()
  await other.getByRole('group', { name: 'Which music' }).getByRole('button').nth(1).click()
  const land = other.getByRole('img', { name: /^Landscape/ })
  const said = await land.getAttribute('aria-label')
  await other.getByRole('group', { name: 'View' }).getByRole('button').nth(1).click()
  await expect(land).not.toHaveAttribute('aria-label', said!)
  await land.tap()
  await expect(other.locator('.tip')).toBeVisible()
  // Nothing sticks out on a phone.
  expect(await other.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await other.screenshot({ path: info.outputPath('phone.png') })
  await other.setViewportSize({ width: 1440, height: 900 })
  await other.getByRole('button', { name: 'All music' }).click()
  await other.waitForTimeout(1200)
  await other.screenshot({ path: info.outputPath('wide.png') })
  expect(wrong).toEqual([])
  await context.close()
})

test('an attribute as a column: add it, the most first, and it stays', async ({ page }) => {
  await openLibrary(page)
  await page.getByRole('button', { name: 'Columns' }).click()
  await page.getByRole('combobox', { name: 'Add an attribute' }).click()
  await page.keyboard.type('Dark')
  await page.keyboard.press('Enter')
  await page.keyboard.press('Escape')
  const head = page.getByRole('columnheader', { name: /^Dark/ })
  await head.getByRole('button', { name: 'Dark' }).click()
  await expect(head).toHaveAttribute('aria-sort', 'descending')
  const shown = async () => (await page.locator('.cell.dim_dark .place').allTextContents()).map(Number)
  await expect.poll(async () => (await shown()).length).toBeGreaterThan(5)
  // The heading changes at once, the sorted songs arrive a moment later.
  await expect(async () => {
    const values = await shown()
    expect(values.length).toBeGreaterThan(5)
    expect(values).toEqual([...values].sort((a, b) => b - a))
  }).toPass({ timeout: 15_000 })
  // Hidden again, it still stands there while the list is sorted by it.
  await head.click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Hide this column' }).click()
  await expect(head).toBeVisible()
  await page.getByRole('columnheader', { name: /^BPM/ }).getByRole('button').click()
  await expect(head).toHaveCount(0)
})

test('columns and views changed before the kept ones have arrived: nothing is lost', async ({ page }) => {
  const kept = async () => (await page.request.get('/api/ui-settings')).json()
  const put = (key: string, data: unknown) => page.request.put(`/api/ui-settings/${key}`, { headers: { 'X-Cratewise': '1' }, data })
  const before = await kept()
  await put('library_columns', { visible: ['song', 'bpm', 'year'], widths: { bpm: 90 }, v: 4 })
  await put('saved_filters', [{ name: 'Older', query: 'bpm_min=100' }])
  let answer = () => {}
  const late = new Promise<void>((done) => (answer = done))
  await page.route('**/api/ui-settings', async (route) => {
    await late
    await route.continue()
  })
  await openLibrary(page, '?bpm_min=90')
  await page.getByRole('columnheader', { name: /^Key/ }).click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Hide this column' }).click()
  await expect(page.getByRole('columnheader', { name: /^Key/ })).toHaveCount(0)
  await page.getByRole('button', { name: 'Columns' }).click()
  await page.getByRole('checkbox', { name: 'Label', exact: true }).check()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Saved views' }).click()
  await page.getByRole('button', { name: 'Save the current filters…' }).click()
  await page.getByRole('dialog').getByRole('textbox', { name: 'Name' }).fill('Newer')
  await page.getByRole('dialog').getByRole('button', { name: 'Save view' }).click()
  answer()
  await expect.poll(async () => (await kept()).saved_filters.map((v: { name: string }) => v.name)).toEqual(['Older', 'Newer'])
  await expect.poll(async () => (await kept()).library_columns).toEqual({ visible: ['song', 'bpm', 'year', 'label'], widths: { bpm: 90 }, v: 4 })
  await expect(page.getByRole('columnheader', { name: /^Year/ })).toBeVisible()
  await put('library_columns', before.library_columns ?? { visible: ['art', 'song', 'bpm', 'key', 'energy', 'genre', 'duration'], widths: {}, v: 4 })
  await put('saved_filters', before.saved_filters ?? [])
})

test('your ear: a question of my own, and away with it again', async ({ page }) => {
  await page.goto('/#/ear')
  await page.getByRole('textbox', { name: 'Name' }).fill('Sunrise')
  await page.getByRole('button', { name: 'Start' }).click()
  await expect(page.getByRole('heading', { name: 'Which one is more “Sunrise”?' })).toBeVisible()
  await page.keyboard.press('ArrowLeft')
  await expect(page.getByRole('progressbar', { name: 'Answers', exact: true })).toHaveAttribute('aria-valuenow', '1')
  await page.getByRole('button', { name: 'Back' }).click()
  await expect(page.getByRole('link', { name: /^Sunrise .*1 · 29 more/ })).toBeVisible()
  // The same name again is refused, and says why.
  await page.getByRole('textbox', { name: 'Name' }).fill('sunrise')
  await page.getByRole('button', { name: 'Start' }).click()
  await expect(page.getByText('There is already “sunrise”.')).toBeVisible()
  await page.getByRole('button', { name: 'Delete Sunrise' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click()
  await expect(page.getByRole('link', { name: /^Sunrise/ })).toHaveCount(0)
})

test('protect my files: nothing can be moved, and the pages say why', async ({ page }) => {
  await page.goto('/#/settings?to=protect')
  const box = page.getByRole('checkbox', { name: 'Protect my files' })
  await expect(box).not.toBeChecked() // a run from source
  await box.check()
  await expect(page.getByText('Your files are protected.')).toBeVisible()
  try {
    await page.goto('/#/library')
    await page.locator('[role=row][aria-rowindex="2"]').click({ button: 'right' })
    await page.getByRole('menuitem', { name: /^Move to quarantine/ }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog.getByText('Your files are protected: nothing is moved.')).toBeVisible()
    await expect(dialog.getByRole('button', { name: /^Move / })).toHaveCount(0)
    await dialog.getByRole('link', { name: 'Change this in Settings' }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    // Off again only after a question, which can be refused.
    await box.click()
    await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
    await expect(box).toBeChecked()
    await box.click()
    await page.getByRole('button', { name: 'Switch protection off' }).click()
    await expect(box).not.toBeChecked()
  } finally {
    await page.request.put('/api/protection', { headers: { 'X-Cratewise': '1' }, data: { on: false } })
  }
})

test('your answers: save them as a file and take the file in again', async ({ page }) => {
  await page.goto('/#/ear')
  await page.getByRole('link', { name: 'Save my answers…' }).click()
  await expect(page.getByRole('heading', { name: 'Your answers' })).toBeVisible()
  const saving = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Save as a file' }).click()
  const saved = await saving
  expect(saved.suggestedFilename()).toMatch(/^cratewise-answers-.*\.json$/)
  await page.getByLabel('A file with answers').setInputFiles(await saved.path())
  await expect(page.getByText(/^Taken in/)).toBeVisible({ timeout: 30_000 })
  await page.getByLabel('A file with answers').setInputFiles({ name: 'x.json', mimeType: 'application/json', buffer: Buffer.from('{}') })
  await expect(page.getByText('This is not a file with Cratewise answers.')).toBeVisible({ timeout: 30_000 })
})

test('genre games: play, undo an answer, decide, and take it all back', async ({ page }) => {
  await page.goto('/#/games')
  await page.locator('section').filter({ has: page.getByRole('heading', { name: 'Odd one out' }) }).getByRole('button', { name: /^House / }).click()
  const at = page.getByRole('progressbar', { name: 'Rounds' })
  await expect(at).toHaveAttribute('aria-valuenow', '0')
  await expect(page.getByRole('button', { name: /^Next ↵/ })).toBeDisabled()
  // By keys: they all belong, and back again.
  await page.keyboard.press('ArrowUp')
  await expect(at).toHaveAttribute('aria-valuenow', '1')
  await page.keyboard.press('z')
  await expect(at).toHaveAttribute('aria-valuenow', '0')
  // By mouse: one doesn't belong.
  await page.getByRole('button', { name: /^Take out ⇧2$/ }).click()
  await page.getByRole('button', { name: /^Next ↵/ }).click()
  await expect(at).toHaveAttribute('aria-valuenow', '1')
  await page.getByRole('button', { name: 'That’s enough' }).click()
  await expect(page.getByRole('heading', { name: 'What your answers come to' })).toBeVisible()
  await page.getByRole('button', { name: 'Change 1 song', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Changed' })).toBeVisible()
  await expect(page.getByText(/^\d+ → \d+ songs$/)).toBeVisible()
  await expect(page.getByText('No longer here')).toBeVisible()
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('heading', { name: 'Done' })).toBeVisible()
  // What helps most now is one click away, and starts a new game.
  const was = page.url()
  await page.getByRole('region', { name: 'What helps most now' }).getByRole('button').click()
  await expect(page).not.toHaveURL(was)
  await expect(at).toHaveAttribute('aria-valuenow', '0')
})

test('something’s off: from a genre and from a song to the right game', async ({ page }) => {
  await page.goto('/#/genres')
  const tree = await (await page.request.get('/api/genres')).json()
  const house = tree.nodes.find((n: { name: string }) => n.name === 'House').id
  await page.goto(`/#/genres?g=${house}`)
  await page.getByRole('button', { name: 'Something’s off' }).click()
  await page.getByRole('menuitem', { name: 'Some songs don’t belong here' }).click()
  await expect(page.getByRole('heading', { name: 'Which one isn’t House?' })).toBeVisible()
  // One song of this game, asked about on its own.
  const id = Number(new URL(page.url().replace('#/', '')).searchParams.get('id'))
  const song = (await (await page.request.get(`/api/games/${id}`)).json()).round.songs[0]
  await page.goto(`/#/library?track=${song.id}`)
  await page.getByRole('button', { name: 'Something’s off' }).click()
  const which = page.getByRole('menuitem', { name: /^It isn’t/ })
  const ask = page.getByRole('heading', { name: 'Where does it live?' })
  await expect(which.first().or(ask)).toBeVisible()
  if (await which.count()) await which.first().click()
  await expect(ask).toBeVisible()
  await page.keyboard.press('Shift+Digit1')
  await page.getByRole('button', { name: /^It lives here/ }).click()
  // Decided at once, or first asked about another song that sounds the same.
  const changed = page.getByRole('heading', { name: 'Changed' })
  const decide = page.getByRole('button', { name: 'Change 1 song', exact: true })
  await expect(changed.or(decide)).toBeVisible()
  if (await decide.isVisible()) await decide.click()
  await expect(changed).toBeVisible()
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await page.getByRole('button', { name: 'Back to where you were' }).click()
  await expect(page).toHaveURL(new RegExp(`track=${song.id}`))
})

test('genre games: can you tell them apart, blind, and what follows', async ({ page }) => {
  await page.goto('/#/games')
  await openGame(page, 'check')
  // No name anywhere while it is asked.
  await expect(page.getByRole('button', { name: /^Song 1: (play|pause)$/ })).toBeVisible()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^.+ or .+\?$/)
  await page.keyboard.press('ArrowUp')
  await expect(page.getByText('2 of 10')).toBeVisible()
  await page.keyboard.press('z')
  await expect(page.getByText('1 of 10')).toBeVisible()
  await playCheck(page)
  // Always the same side: half of it is right.
  await expect(page.getByRole('heading', { name: 'They sound much the same to you' })).toBeVisible()
  await expect(page.getByText('5 of 10 right.')).toBeVisible()
  await expect(page.getByRole('button', { name: /^Make it one genre/ })).toHaveCount(2)
  await expect(page.getByRole('checkbox', { checked: true })).toHaveCount(5)
  await expect(page.getByText(/^Song \d+$/)).toHaveCount(0) // the player names it again
  await page.getByRole('checkbox', { checked: false }).first().check()
  await page.getByRole('button', { name: 'Use 6 answers' }).click()
  await expect(page.getByRole('heading', { name: 'Changed' })).toBeVisible()
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('heading', { name: 'Done' })).toBeVisible()
})

test('genre games: two things in here, sorted by keys, named and taken back', async ({ page }) => {
  await page.goto('/#/games')
  await openSplit(page)
  await page.getByRole('button', { name: /^Another pair/ }).click()
  await expect(page.getByText('2 of 4')).toBeVisible()
  await sortSplit(page)
  const make = page.getByRole('button', { name: /^Make / })
  await expect(make).toBeDisabled()
  // A title longer than a genre's name may be: the suggested name still has to be accepted.
  await page.route('**/api/games/*/proposal', async (r) => {
    const got = await r.fetch()
    const p = await got.json()
    for (const side of p.sides) side.songs[0].title = 'A very long title that goes on '.repeat(5)
    await r.fulfill({ response: got, json: p })
  })
  await page.reload()
  await page.getByLabel('What would you call this?').first().fill('Night Bus')
  await page.getByRole('button', { name: /^No word yet/ }).click()
  await expect(page.getByLabel('What would you call this?').nth(1)).toHaveValue(/^Like A very long title.*…$/)
  await page.getByRole('button', { name: /^Make both genres inside/ }).click()
  await expect(page.getByRole('heading', { name: 'Changed' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Night Bus' })).toBeVisible()
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('heading', { name: 'Done' })).toBeVisible()
  const names = (await (await page.request.get('/api/genres')).json()).nodes.map((n: { name: string }) => n.name)
  expect(names).not.toContain('Night Bus')
  await undoSplit(page)
})

test('genre games: collect a feeling without a word, and make it a genre', async ({ page }) => {
  await page.goto('/#/games')
  await openVibe(page)
  const at = page.getByRole('progressbar', { name: 'Rounds' })
  await page.getByRole('button', { name: /^Same feeling/ }).first().click()
  await page.getByRole('button', { name: /^Take 1, next six/ }).click()
  await expect(at).toHaveAttribute('aria-valuenow', '1')
  await page.keyboard.press('z')
  await expect(at).toHaveAttribute('aria-valuenow', '0')
  await page.keyboard.press('Shift+Digit1')
  await page.keyboard.press('Shift+Digit3')
  await page.getByRole('button', { name: /^Take 2, next six/ }).click()
  await expect(at).toHaveAttribute('aria-valuenow', '1')
  await page.getByRole('button', { name: /^None of these/ }).click()
  await expect(at).toHaveAttribute('aria-valuenow', '2')
  await page.getByRole('button', { name: 'That’s enough' }).click()
  await expect(page.getByRole('heading', { name: '3 songs with this feeling' })).toBeVisible()
  await expect(page.getByText('The song you started from, and 2 of the 12 you heard')).toBeVisible()
  await page.getByLabel('Has it a word now?').fill('Night Bus')
  await page.getByRole('button', { name: 'Make a genre of 3' }).click()
  await expect(page.getByRole('link', { name: 'Night Bus' })).toBeVisible()
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('heading', { name: 'Done' })).toBeVisible()
})

test('surprise me: clicked before the songs have arrived, it still plays one', async ({ page }) => {
  await page.route('**/api/genre-universe*', async (route) => {
    await new Promise((r) => setTimeout(r, 3000))
    await route.continue()
  })
  await page.goto('/#/genres?view=space')
  await page.getByRole('button', { name: 'Surprise me' }).click()
  await expect(page.getByRole('region', { name: 'Picked song' })).toBeVisible()
})

test('something’s off: from what is selected on the map', async ({ page }) => {
  await page.goto('/#/genres?view=space')
  await page.getByRole('navigation', { name: 'Top-level genres' }).getByRole('button').first().click()
  await page.getByRole('button', { name: 'Something’s off' }).click()
  await page.getByRole('menuitem', { name: 'I can’t say what it is' }).click()
  await expect(page.getByRole('heading', { name: /^Does it fit in/ })).toBeVisible()
  await page.goBack()
  await page.getByRole('button', { name: 'Surprise me' }).click()
  const song = page.getByRole('region', { name: 'Picked song' })
  await song.getByRole('button', { name: 'Something’s off' }).click()
  await expect(page.getByRole('menuitem', { name: /^It (isn’t|has no genre)/ }).first()).toBeVisible()
  await expect(page.getByRole('menuitem', { name: 'There is no word for this feeling' })).toBeVisible()
})

test('genre games: wander through doubtful songs, and on to the game that finds out', async ({ page }) => {
  await page.goto('/#/games')
  await page.getByRole('button', { name: 'Start: Wander' }).click()
  await expect(page.getByRole('heading', { name: /^Does it fit in/ })).toBeVisible()
  const at = page.getByRole('progressbar', { name: 'Rounds' })
  await page.getByRole('button', { name: /^Something’s off/ }).click()
  await expect(at).toHaveAttribute('aria-valuenow', '1')
  await page.keyboard.press('z')
  await expect(at).toHaveAttribute('aria-valuenow', '0')
  await page.keyboard.press('o')
  await expect(at).toHaveAttribute('aria-valuenow', '1')
  await page.getByRole('button', { name: /^It fits/ }).click()
  await expect(at).toHaveAttribute('aria-valuenow', '2')
  await page.getByRole('button', { name: 'That’s enough' }).click()
  await expect(page.getByRole('heading', { name: '1 of 2 felt off' })).toBeVisible()
  // To another game and back: nothing is lost.
  await page.getByRole('region', { name: 'Felt off' }).getByRole('button', { name: /^Find its place/ }).click()
  await page.getByRole('menuitem', { name: 'There is no word for this feeling' }).click()
  await expect(page.getByRole('heading', { name: 'Which of these have the same feeling?' })).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('heading', { name: '1 of 2 felt off' })).toBeVisible()
  // Its place found in another game: here it is done.
  await page.getByRole('region', { name: 'Felt off' }).getByRole('button', { name: /^Find its place/ }).click()
  await page.getByRole('menuitem', { name: /^It isn’t/ }).click()
  await expect(page.getByRole('heading', { name: 'Where does it live?' })).toBeVisible()
  await page.keyboard.press('Shift+Digit1')
  await page.getByRole('button', { name: /^It lives here/ }).click()
  // Decided at once, or first asked about another song that sounds the same.
  const changed = page.getByRole('heading', { name: 'Changed' })
  const decide = page.getByRole('button', { name: 'Change 1 song', exact: true })
  await expect(changed.or(decide)).toBeVisible()
  if (await decide.isVisible()) await decide.click()
  await expect(changed).toBeVisible()
  await page.getByRole('button', { name: 'Back to where you were' }).click()
  await expect(page.getByText('Sorted out')).toBeVisible()
  await expect(page.getByText('You have found a place for all of them.')).toBeVisible()
  await page.getByRole('button', { name: 'Finish and keep the one that fits' }).click()
  await expect(page.getByRole('heading', { name: 'Changed' })).toBeVisible()
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('heading', { name: 'Done' })).toBeVisible()
})

test('genre games: drag a song to where it lives', async ({ page }) => {
  await page.goto('/#/games')
  await page.locator('section').filter({ has: page.getByRole('heading', { name: 'Where does it live?' }) }).getByRole('button').first().click()
  const name = page.locator('.home .name').first()
  const song = page.locator('.record')
  await expect(name).toHaveAttribute('aria-pressed', 'false')
  const to = (await name.boundingBox())!
  const from = (await song.boundingBox())!
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(to.x + to.width / 2, to.y - 20, { steps: 8 })
  await page.mouse.up()
  await expect(name).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: /^Next ↵/ })).toBeEnabled()
  await expect(page.getByRole('button', { name: /^Only just/ })).toHaveAttribute('aria-pressed', 'false')
  // Near the rim: only just.
  const rim = (await page.locator('circle.halo').first().boundingBox())!
  const now = (await song.boundingBox())!
  await page.mouse.move(now.x + now.width / 2, now.y + now.height / 2)
  await page.mouse.down()
  await page.mouse.move(rim.x + rim.width / 2, rim.y + 12, { steps: 8 })
  await page.mouse.up()
  await expect(name).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: /^Only just/ })).toHaveAttribute('aria-pressed', 'true')
})

test('genre games: a place between two genres, by drag, keys and slider', async ({ page }) => {
  await page.goto('/#/games')
  await page.locator('section').filter({ has: page.getByRole('heading', { name: 'Where does it live?' }) }).getByRole('button').first().click()
  const names = page.locator('.home .name')
  await expect(names.first()).toBeVisible()
  const [a, b] = await Promise.all([0, 1].map(async (n) => (await names.nth(n).innerText()).replace(/\s*⇧\d$/, '')))
  const song = page.locator('.record')
  const rings = page.locator('circle.halo')
  const verdict = page.locator('.verdict')
  const [left, right] = await Promise.all([rings.nth(0).boundingBox(), rings.nth(1).boundingBox()])
  const y = left!.y + left!.height / 2
  const over = left!.x + left!.width - right!.x // how wide the two overlap
  const put = async (part: number) => {
    const now = (await song.boundingBox())!
    await page.mouse.move(now.x + now.width / 2, now.y + now.height / 2)
    await page.mouse.down()
    await page.mouse.move(right!.x + over * part, y, { steps: 8 })
    await page.mouse.up()
  }
  await put(0.25)
  await expect(verdict).toHaveText(`Mostly ${a}, some ${b}`)
  await expect(page.getByRole('button', { name: /^Only just/ })).toBeDisabled()
  await put(0.5)
  await expect(verdict).toHaveText(`${a} and ${b}, equally`)
  const slider = page.getByRole('slider', { name: `Between ${a} and ${b}` })
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await expect(verdict).toHaveText(`Mostly ${b}, some ${a}`)
  await slider.fill('0.9')
  await expect(verdict).toHaveText(`${b}, with a touch of ${a}`)
  await slider.fill('0.7')
  // What is kept, and what is proposed from it.
  const sent = page.waitForRequest((r) => r.method() === 'PUT' && r.url().includes('/rounds/'))
  await page.getByRole('button', { name: /^Next ↵/ }).click()
  expect(await (await sent).postDataJSON()).toMatchObject({ what: 'home', share: 0.3, fit: null })
  await page.getByRole('button', { name: 'That’s enough' }).click()
  await expect(page.getByText(`Mostly ${b}, some ${a}`)).toBeVisible()
  await page.getByRole('button', { name: 'Change 1 song', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Changed' })).toBeVisible()
  await page.getByRole('button', { name: 'Undo it all' }).click()
  await expect(page.getByRole('heading', { name: 'Done' })).toBeVisible()
})

test('genre games: a second genre further away moves next to the first', async ({ page }) => {
  await page.goto('/#/games')
  await page.locator('section').filter({ has: page.getByRole('heading', { name: 'Where does it live?' }) }).getByRole('button').first().click()
  const names = page.locator('.home .name')
  await expect(names.first()).toBeVisible()
  const n = await names.count()
  test.skip(n < 3, 'the demo library offers only two genres here')
  await names.nth(0).click()
  await names.nth(n - 1).click()
  await expect(names.nth(0)).toHaveAttribute('aria-pressed', 'true')
  await expect(names.nth(n - 1)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.verdict')).toContainText('equally')
  const x = async (i: number) => (await names.nth(i).boundingBox())!.x + (await names.nth(i).boundingBox())!.width / 2
  await expect.poll(async () => (await x(n - 1)) < (await x(1))).toBe(true)
})

test('did your view change: answer, skip, undo, and the last word is kept', async ({ page }) => {
  await page.goto('/#/review')
  const link = page.getByRole('link', { name: /^\d+ pairs to look at$/ })
  await link.click()
  const ask = page.getByRole('heading', { name: /^Are these both .+\?$/ })
  await expect(ask).toBeVisible()
  // The next pair can be about the same genre: the songs tell which one it is.
  const asked = async () => (await page.locator('.ask h1, .pair .text').allInnerTexts()).join('\n')
  await expect(page.locator('.pair .text')).toHaveCount(2)
  const first = await asked()
  await page.getByRole('button', { name: /^Skip/ }).click()
  await expect.poll(asked).not.toBe(first)
  await page.keyboard.press('z')
  await expect.poll(asked).toBe(first)
  // Both are: this pair is settled, also for the next visit. One of its songs may now be in another pair, so the number
  // of questions can stay the same.
  await page.keyboard.press('y')
  await expect.poll(asked).not.toBe(first)
  await page.reload()
  const place = page.getByText(/^1 of \d+$/)
  await expect(place).toBeVisible()
  const left = parseInt((await place.textContent())!.split(' of ')[1])
  await expect.poll(asked).not.toBe(first)
  for (let n = 2; n <= left; n++) {
    await page.getByRole('button', { name: /^Skip/ }).click()
    await expect(page.getByText(`${n} of ${left}`)).toBeVisible()
    await expect.poll(asked).not.toBe(first)
  }
  await page.getByRole('button', { name: /^Both answers are right/ }).click()
  await expect(page.getByRole('heading', { name: 'That’s all' })).toBeVisible()
  await page.getByRole('button', { name: /^Undo/ }).click()
  await expect(ask).toBeVisible()
})

test('an assistant is let in, and its playlist becomes one only by a yes', async ({ page }) => {
  await page.goto('/#/settings?to=assistants')
  const door = page.getByLabel('Let assistants in')
  await expect(door).not.toBeChecked()
  await expect(page.getByText('mcpServers')).toBeHidden()
  await door.check()
  await expect(page.getByText('mcpServers')).toBeVisible()
  expect((await (await page.request.get('/api/assistants')).json()).on).toBe(true)
  await door.uncheck()
  await expect(page.getByText('mcpServers')).toBeHidden()

  const own = async () => ((await (await page.request.get('/api/playlists')).json()) as { name: string }[]).map((p) => p.name)
  const before = await own()
  await page.goto('/#/review')
  const draft = page.getByRole('article', { name: 'Warm-up for a small room' })
  await expect(draft.getByRole('listitem')).toHaveCount(5)
  await draft.getByRole('button', { name: 'Show all 8' }).click()
  await expect(draft.getByRole('listitem')).toHaveCount(8)
  await draft.getByRole('button', { name: 'Listen', exact: true }).click()
  await expect(draft.locator('li.sounds')).toHaveCount(1)
  await draft.getByRole('button', { name: 'Make it a playlist' }).click()
  await expect(page.getByRole('link', { name: 'Open “Warm-up for a small room”' })).toBeVisible()
  expect(await own()).toHaveLength(before.length + 1)
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(draft).toBeVisible()
  expect(await own()).toEqual(before)
})

test('two layers: my own genre, where the world finds it, and where we part ways', async ({ page }) => {
  const headers = { 'X-Cratewise': '1' }
  const get = async <T,>(url: string) => (await (await page.request.get(url)).json()) as T
  const before = (await get<{ id: number }[]>('/api/genres/history'))[0]?.id ?? 0
  const nodes = (await get<{ nodes: { id: number; name: string }[] }>('/api/genres')).nodes
  const id = (name: string) => nodes.find((n) => n.name === name)!.id
  const songs = async (q: string) => (await get<{ items: { id: number; title: string; genre_own: number }[] }>(`/api/tracks?${q}&limit=20`)).items.filter((t) => !t.genre_own)
  const mine = (await songs(`genre_only=${id('Tech House')}`)).slice(0, 5)
  expect(mine).toHaveLength(5)
  const fog = (await (await page.request.post('/api/genres', { headers, data: { name: 'Morning Fog', parents: [id('Techno')] } })).json()).id as number
  try {
    await page.request.put('/api/tracks/genres', { headers, data: { track_ids: mine.map((t) => t.id), genre_id: fog, verdict: 'accepted' } })

    // The details show both: my word goes first, the world's stays.
    await page.goto(`/#/library?track=${mine[0].id}`)
    const word = page.getByRole('link', { name: 'Morning Fog' })
    await expect(word.first()).toBeVisible()
    await expect(page.getByText('The world says:')).toContainText('Tech House')

    // Where we part ways: one ribbon, and its songs to listen to.
    await page.goto('/#/genres')
    await page.getByRole('button', { name: 'Compare', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'What you call Morning Fog, the world calls Tech House.' })).toBeVisible()
    const ribbon = page.getByRole('button', { name: 'I say Morning Fog, the world says Tech House: 5 songs' })
    await ribbon.focus()
    await page.keyboard.press('Enter')
    await expect(ribbon).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByRole('region', { name: 'Songs of this ribbon' }).getByRole('listitem')).toHaveCount(5)
    await page.getByRole('button', { name: 'The world', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Universe' })).toBeVisible()

    // Its address: suggested from its songs, confirmed by a click, taken back again.
    await page.goto(`/#/genres?g=${fog}`)
    const place = page.getByRole('region', { name: 'In the world’s words' })
    await expect(place).toContainText('5 of 5 of your songs are sold there')
    await place.getByRole('button', { name: 'A kind of Tech House' }).click()
    await expect(place).toContainText('A kind of Tech House.')
    await page.getByRole('button', { name: 'Undo', exact: true }).click()
    await expect(place).toContainText('is your own word')
    // Or a mix I choose myself: only names others know are offered.
    await place.getByRole('button', { name: 'Something else' }).click()
    await place.getByRole('button', { name: 'A mix of two' }).click()
    const field = place.getByRole('combobox')
    await field.fill('Morning Fog')
    await expect(page.getByRole('option', { name: /Morning Fog/ })).toHaveCount(0)
    await field.fill('Tech House')
    await page.keyboard.press('Enter')
    await expect(place).toContainText('Between Tech House and …')
    await field.fill('Downtempo')
    await page.keyboard.press('Enter')
    await expect(place).toContainText('Between Tech House and Downtempo.')
  } finally {
    await page.request.post(`/api/genres/history/${before}/return`, { headers })
  }
  expect((await get<{ flows: { mine: { name: string } }[] }>('/api/genres-compare')).flows.some((f) => f.mine.name === 'Morning Fog')).toBe(false)
})

test('leaving Spotify: what goes is said first, and my own playlists can stay', async ({ page }) => {
  // No real Spotify here: the page is told it is connected, and what it asks for is caught.
  let connected = true
  const sent: unknown[] = []
  await page.route('**/api/spotify/status', (r) => r.fulfill({ json: { connected, client_id: 'x'.repeat(32), user: 'Test', needs_reconnect: false, redirect_uri: 'http://127.0.0.1/' } }))
  await page.route('**/api/spotify/playlists', (r) => r.fulfill({ json: { items: [] } }))
  await page.route('**/api/playlists', async (r) => {
    const own = await (await r.fetch()).json()
    await r.fulfill({ json: [...own, ...(connected ? [{ ...own[0], id: 9001, source: 'spotify', source_id: 'a', name: 'Friday' }] : [])] })
  })
  await page.route('**/api/spotify/disconnect', (r) => {
    sent.push(r.request().postDataJSON())
    connected = false
    return r.fulfill({ json: { removed: true, deleted: 1, made: 1 } })
  })
  await page.goto('/#/settings?to=spotify')
  const leave = page.getByRole('button', { name: 'Disconnect', exact: true })
  await leave.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('The playlist you imported from Spotify is deleted from Cratewise too')
  const keep = dialog.getByRole('checkbox', { name: 'First make my own playlists of the songs I have' })
  await expect(keep).toBeChecked()
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  expect(sent).toEqual([])
  await leave.click()
  await dialog.getByRole('button', { name: 'Disconnect' }).click()
  await expect(page.getByText('One playlist is now your own.')).toBeVisible()
  expect(sent).toEqual([{ keep: true }])
  await expect(page.getByRole('button', { name: 'Connect Spotify' })).toBeVisible()
  await page.unrouteAll({ behavior: 'ignoreErrors' }) // a list may still be on its way
})

test('attributes: hear both ends, and check one by ear', async ({ page }) => {
  await page.goto('/#/info')
  await page.getByRole('link', { name: 'Look and listen' }).click()
  await expect(page.getByRole('heading', { name: 'How good are the attributes?', level: 1 })).toBeVisible()
  const button = page.getByRole('button', { name: 'Hear both ends of Dark', exact: true })
  await button.click()
  const row = page.locator('.list > li').filter({ has: button })
  await expect(row.getByText('Towards “light”')).toBeVisible()
  await row.getByRole('button', { name: /^Listen to/ }).first().click()
  await expect(row.getByRole('button', { name: /^Pause/ })).toBeVisible()
  await button.click()
  await expect(row.getByText('Towards “light”')).toBeHidden()
  await row.getByRole('link', { name: 'Test it by ear: Dark' }).click()
  await expect(page.getByRole('heading', { name: 'Which one is darker?' })).toBeVisible()
})

// Last: its songs are taken out of the games from then on, and it draws them by chance.
test('yardstick: choose by typing and clicking, borderline, can’t tell, undo, and go on later', async ({ page }) => {
  await page.goto('/#/yardstick')
  const start = page.getByRole('button', { name: 'Start listening' })
  const genre = page.getByLabel('Genre', { exact: true })
  await start.or(genre).first().waitFor()
  if (await start.isVisible()) await start.click()
  const at = async () => Number(await page.getByRole('progressbar', { name: 'Songs' }).getAttribute('aria-valuenow'))
  await genre.waitFor()
  const from = await at()
  const title = page.locator('section[aria-label="Song"] h1')
  const first = await title.textContent()
  // Typing, Enter for the first match, Enter for the next song.
  await page.keyboard.type('techn')
  await page.keyboard.press('Enter')
  await expect(page.locator('.chosen')).toContainText('Techn')
  await page.keyboard.press('ArrowUp')
  await expect(page.locator('.chosen')).toContainText('borderline')
  await page.keyboard.press('Enter')
  await expect.poll(at).toBe(from + 1)
  // Back to the same song.
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect.poll(at).toBe(from)
  await expect(title).toHaveText(first!)
  // By mouse, with a second genre and a word of my own.
  await page.getByRole('button', { name: 'House', exact: true }).click()
  await genre.fill('Kitchen Fog')
  await page.getByRole('button', { name: 'My own word: “Kitchen Fog”' }).click()
  await expect(page.locator('.chosen')).toHaveText('House, also Kitchen Fog')
  await page.getByRole('button', { name: /^Next ↵/ }).click()
  await expect.poll(at).toBe(from + 1)
  await page.keyboard.press('ArrowDown')
  await expect.poll(at).toBe(from + 2)
  await page.reload()
  await expect.poll(at).toBe(from + 2)
})

test('genres over time: watch what changed, go back, and undo that', async ({ page }) => {
  test.setTimeout(120_000) // many flights of the map, on test computers without a graphics chip
  await page.request.post('/api/genres', { data: { name: 'Night Bus' }, headers: { 'X-Cratewise': '1' } })
  await page.goto('/#/genres?view=glow')
  await page.getByRole('button', { name: 'Over time' }).click()
  const slider = page.getByRole('slider', { name: 'Moment' })
  await expect(slider).toHaveAttribute('aria-valuetext', /Night Bus/)
  await expect(page.getByRole('button', { name: 'Restore these genres' })).toBeHidden() // it is today
  await page.getByRole('button', { name: 'One change back' }).click()
  await expect(slider).not.toHaveAttribute('aria-valuetext', /Night Bus/)
  await slider.press('Home')
  await expect(slider).toHaveAttribute('aria-valuetext', /As your songs came/)
  await expect(page.getByRole('heading', { name: 'Your genres then' })).toBeVisible()
  await page.getByRole('button', { name: 'Watch it grow' }).click()
  await expect.poll(() => slider.inputValue()).not.toBe('0')
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  await slider.press('End')
  await page.getByRole('button', { name: 'One change back' }).click()
  await page.getByRole('button', { name: 'Restore these genres' }).click()
  await expect(page.getByText('Your genres are as they were then.')).toBeVisible()
  const names = async () => ((await (await page.request.get('/api/genres')).json()).nodes as { name: string }[]).map((n) => n.name)
  expect(await names()).not.toContain('Night Bus')
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect.poll(names).toContain('Night Bus')
})

test('beat grid: two moments set the tempo, a second tempo, cues move along, undo', async ({ page }) => {
  test.setTimeout(180_000)
  await page.goto('/#/library')
  await page.getByRole('row').nth(2).click()
  await openCues(page)
  const id = Number(new URL(page.url()).hash.match(/of=(\d+)/)![1])
  type Beats = { sections: number[][]; beats: number[][]; grid: string; bpm: number; seconds: number }
  const read = async (): Promise<Beats> => (await page.request.get(`/api/tracks/${id}/beats`)).json()
  const head = { 'X-Cratewise': '1' }
  const found = await read()
  const put = (data: object) => page.request.put(`/api/tracks/${id}/grid`, { headers: head, data })
  await put({ sections: [[100, 120, 1]], was: null })
  // A cue on a beat of that grid.
  await page.request.put(`/api/tracks/${id}/cues`, { headers: head, data: { cues: [{ kind: 'hot', slot: 0, time_ms: 2100, end_ms: null, beats: null, color: 'green', name: '' }] } })
  await page.reload()
  await page.getByRole('button', { name: 'Beat grid' }).click()
  const editor = page.getByRole('region', { name: 'Beat grid' })
  await expect(editor.getByText('Set by you')).toBeVisible()
  const tempo = editor.getByRole('textbox', { name: 'Tempo in BPM' })
  await expect(tempo).toHaveValue('120')

  // The one a little later, with the mouse; then by keyboard back and forth.
  await editor.getByRole('button', { name: '+10 ms', exact: true }).click()
  await page.keyboard.press('.')
  await page.keyboard.press(',')
  await expect.poll(async () => (await read()).sections[0][0]).toBe(110)
  await editor.getByRole('button', { name: 'Double' }).click()
  await expect(tempo).toHaveValue('240')
  await page.keyboard.press('z')
  await expect(tempo).toHaveValue('120')
  await tempo.fill('5')
  await tempo.press('Enter')
  await expect(page.getByText('The tempo has to be between 20 and 400 BPM.')).toBeVisible()
  await expect(tempo).toHaveValue('120')

  // Start and end: the tempo follows.
  await editor.getByRole('button', { name: 'Go to the start' }).click()
  await page.keyboard.press('o')
  await editor.getByRole('button', { name: /Fit the tempo to this beat/ }).click()
  await expect(page.getByText(/Go further away first/)).toBeVisible()
  await editor.getByRole('button', { name: 'Go to the end' }).click()
  for (let i = 0; i < 12; i++) await page.keyboard.press('Shift+ArrowRight')
  await page.keyboard.press('f')
  await expect.poll(async () => Number(await tempo.inputValue())).toBeLessThan(120)
  await expect.poll(async () => Number(await tempo.inputValue())).toBeGreaterThan(117)

  // A second tempo from the middle on, and away again.
  await page.getByRole('slider').first().press('Home')
  // At its end a paused song stays there. (It went back to 0:00, while the sound was at the end.)
  await page.keyboard.press('End')
  await expect(page.getByText('0:48.000')).toBeVisible()
  await page.waitForTimeout(300)
  await expect(page.getByText('0:48.000')).toBeVisible()
  await page.keyboard.press('Home')
  for (let i = 0; i < 2; i++) await page.keyboard.press('ArrowRight')
  await expect(page.getByText('0:20.000')).toBeVisible()
  await editor.getByRole('button', { name: /New tempo from here/ }).click()
  await expect(editor.getByText('Tempo 2 of 2')).toBeVisible()
  await tempo.fill('90,5')
  await tempo.press('Enter')
  await expect.poll(async () => (await read()).sections.map((s) => s[1])[1]).toBe(90.5)
  const now = await read()
  expect(now.grid).toBe('hand')
  await editor.getByRole('button', { name: /Remove the change/ }).click()
  await expect(editor.getByText(/Tempo \d of 2/)).toBeHidden()

  await editor.getByRole('button', { name: 'Done' }).click()
  await page.getByRole('button', { name: 'Move it to the new ones' }).click()
  const cue = async () => (await (await page.request.get(`/api/tracks/${id}/cues`)).json()).cues[0].time_ms as number
  await expect.poll(async () => { const c = await cue(); return (await read()).beats.some((b) => b[0] === c) }).toBe(true)
  expect(await cue()).not.toBe(2100)

  // Back to what Cratewise found.
  await page.keyboard.press('g')
  await editor.getByRole('button', { name: 'Back to the automatic grid' }).click()
  await expect(editor.getByText('Found by Cratewise')).toBeVisible({ timeout: 60_000 })
  expect((await read()).beats).toEqual(found.beats)
})

test('teach: name a song that is it for sure, hear it, take it away and back', async ({ page }) => {
  await page.goto('/#/ear?for=groovy')
  const mine = page.getByRole('region', { name: 'Your examples' })
  await mine.getByRole('button', { name: 'Add a song…' }).click()
  await page.getByRole('dialog').getByRole('list', { name: 'Songs' }).getByRole('button').last().click()
  const away = mine.getByRole('button', { name: /is no example$/ })
  await expect(away).toHaveCount(1)
  await expect(mine).toContainText('Every second question')
  await away.click()
  await expect(away).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await expect(away).toHaveCount(1)
  await away.click()
  await expect(away).toHaveCount(0)
})
