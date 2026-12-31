// Every page worth a look: for the accessibility tests and the screenshots.
/** @typedef {import('@playwright/test').Page} Page */

/** The page as it is when the database can't be opened. The server is fine; its answers are changed here.
 *  @param {Page} page */
export async function brokenDatabase(page) {
  const got = await (await page.request.get('/api/backups')).json()
  await page.route('**/api/**', (r) => r.fulfill({ status: 503, json: { detail: 'The database is damaged.', code: 'resting' } }))
  await page.route('**/api/backups', (r) => r.fulfill({ json: { ...got, damaged: true, closed: true } }))
  await page.reload()
  await page.getByText('They are in').waitFor()
}

/** A made-up export from Rekordbox: songs of the demo library, one that isn't there, folders, cues, a
 *  loop, two tempos.
 *  @param {Page} page */
export async function openRekordbox(page) {
  const { items } = await (await page.request.get('/api/tracks?limit=4')).json()
  const uri = (/** @type {string} */ p) => 'file://localhost/' + encodeURI(p.replaceAll('\\', '/').replace(/^\//, '')).replaceAll('&', '&amp;').replaceAll('#', '%23')
  const track = (/** @type {number} */ id, /** @type {string} */ path, inner = '') => `<TRACK TrackID="${id}" Name="x" TotalTime="10" Location="${uri(path)}">${inner}</TRACK>`
  const marks = '<TEMPO Inizio="0.1" Bpm="124.00" Metro="4/4" Battito="1"/><TEMPO Inizio="8.1" Bpm="100.00" Metro="4/4" Battito="1"/><POSITION_MARK Name="Drop" Type="0" Start="2.5" Num="0"/><POSITION_MARK Name="" Type="4" Start="4" End="6" Num="1"/>'
  const list = (/** @type {string} */ name, /** @type {number[]} */ ...keys) => `<NODE Name="${name}" Type="1" KeyType="0" Entries="${keys.length}">${keys.map((k) => `<TRACK Key="${k}"/>`).join('')}</NODE>`
  const songs = items.map((/** @type {{ path: string }} */ t, /** @type {number} */ i) => track(i, t.path, i < 3 ? marks : '')).join('') + track(99, '/gone/Lost forever.mp3')
  const text = `<?xml version="1.0" encoding="UTF-8"?><DJ_PLAYLISTS Version="1.0.0"><COLLECTION Entries="5">${songs}</COLLECTION><PLAYLISTS><NODE Type="0" Name="ROOT" Count="3">${list('Peak', 0, 1, 2)}<NODE Type="0" Name="Sommer" Count="1">${list('Nacht am See', 3, 99)}</NODE>${list('Empty')}</NODE></PLAYLISTS></DJ_PLAYLISTS>`
  await page.getByLabel('The file from Rekordbox').setInputFiles({ name: 'rekordbox.xml', mimeType: 'text/xml', buffer: Buffer.from(text) })
  await page.getByText('songs in the file are in your library').waitFor({ timeout: 60_000 })
}

/** @type {Record<string, { hash: string, view?: string, ready?: (page: Page) => Promise<unknown> }>} */
export const PAGES = {
  library: { hash: 'library' },
  filtered: { hash: 'library?bpm_min=117.5&bpm_max=126.49&key=8B,6A,12A' },
  list: { hash: 'library', view: 'list' },
  explore: { hash: 'library', view: 'explore' },
  soundmap: {
    hash: 'library', view: 'explore',
    ready: (page) => page.getByRole('button', { name: 'Sounds alike' }).click(),
  },
  alike: { hash: 'library?like=3&sort=like' },
  judge: { hash: 'judge', ready: (page) => page.getByRole('region', { name: 'What helps most right now' }).waitFor() },
  trust: { hash: 'trust', ready: async (page) => { await page.getByRole('button', { name: /^Hear both ends of Dark/ }).click(); await page.getByText('Towards “light”').waitFor() } },
  info: { hash: 'info' },
  soundmodels: { hash: 'info', ready: (page) => page.getByRole('listitem').filter({ hasText: 'How it sounds' }).getByRole('button', { name: 'Details' }).click() },
  discogs: { hash: 'info', ready: (page) => page.getByRole('listitem').filter({ hasText: 'Discogs' }).first().getByRole('button', { name: 'Details' }).click() },
  setup: { hash: 'setup?step=folder' },
  setuplisten: { hash: 'setup?step=listen' },
  setuplookup: { hash: 'setup?step=lookup', ready: (page) => page.getByRole('listitem').filter({ hasText: 'MusicBrainz' }).first().getByRole('button', { name: 'Details' }).click() },
  setupplaylists: { hash: 'setup?step=playlists' },
  setupgenres: { hash: 'setup?step=genres' },
  setupend: { hash: 'setup?step=end' },
  bags: { hash: 'bags', ready: (page) => page.getByRole('list', { name: 'Your bags' }).waitFor() },
  bagmenu: { hash: 'bags', ready: (page) => page.getByRole('button', { name: /^Change the bag/ }).first().click() },
  bagnew: { hash: 'bags', ready: (page) => page.getByRole('button', { name: /New bag/ }).click() },
  labels: { hash: 'settings?to=labels' },
  mood: { hash: 'library', view: 'list', ready: (page) => openDeck(page, false, 'Mood and moment') },
  moods: { hash: 'library', view: 'explore', ready: (page) => page.getByRole('group', { name: 'Moods' }).scrollIntoViewIfNeeded() },
  moodfilter: { hash: 'library', ready: (page) => openFilter(page, 'Any mood or tag') },
  askai: { hash: 'library', view: 'list', ready: (page) => openAskAi(page) },
  ai: { hash: 'settings?to=ai' },
  assistants: { hash: 'settings?to=assistants', ready: (page) => page.getByLabel('Let assistants in').check() },
  assistantsoff: { hash: 'settings?to=assistants', ready: (page) => page.getByLabel('Let assistants in').uncheck() },
  drawer: { hash: 'library', ready: (page) => openDeck(page) },
  deck: { hash: 'library', view: 'list', ready: (page) => openDeck(page, true) },
  details: { hash: 'library', view: 'list', ready: (page) => openDeck(page, true, 'Details') },
  sound: { hash: 'library', view: 'list', ready: (page) => openDeck(page, false, 'Sound quality') },
  proof: { hash: 'library', view: 'list', ready: (page) => openProof(page) },
  compare: { hash: 'duplicates', ready: (page) => openCompare(page) },
  file: { hash: 'library', view: 'list', ready: (page) => openDeck(page, false, 'File') },
  keyfilter: { hash: 'library', ready: (page) => openFilter(page, 'Any key') },
  soundfilter: { hash: 'library', ready: (page) => openFilter(page, 'Any sound') },
  character: { hash: 'library', ready: async (page) => { await openFilter(page, 'Any character'); await page.locator('summary', { hasText: 'Groove' }).click() } },
  axes: { hash: 'overview', ready: async (page) => { await page.getByRole('combobox', { name: /^Across/ }).click(); await page.getByRole('listbox').waitFor() } },
  genrefilter: { hash: 'library', ready: (page) => openFilter(page, 'Any genre') },
  nothing: { hash: 'library?q=zzzz' },
  overview: { hash: 'overview' },
  everysong: { hash: 'overview', ready: (page) => page.getByRole('button', { name: 'Every song' }).click() },
  numbers: { hash: 'overview', ready: (page) => page.getByRole('button', { name: 'Show numbers' }).click() },
  playlists: { hash: 'playlists' },
  compact: { hash: 'playlists', ready: (page) => page.getByRole('button', { name: 'List', exact: true }).click() },
  playlist: { hash: 'playlists?id=1' },
  imports: { hash: 'playlists?import=1' },
  rekordbox: { hash: 'playlists?import=rekordbox' },
  rekordboxfile: { hash: 'playlists?import=rekordbox', ready: (page) => openRekordbox(page) },
  playlistsong: { hash: 'playlists?id=1', ready: (page) => openSong(page) },
  ownsong: { hash: 'playlists?id=2', ready: (page) => openSong(page) },
  ownlist: { hash: 'playlists?id=2' },
  set: { hash: 'set?playlist=1', ready: (page) => page.getByRole('list', { name: 'The set' }).waitFor() },
  transitions: { hash: 'set?playlist=1', ready: async (page) => { await page.getByRole('button', { name: 'Hear the transitions' }).click(); await page.getByRole('dialog').getByRole('button', { name: 'Pause' }).click({ timeout: 90_000 }) } },
  setswap: { hash: 'set', ready: async (page) => { await page.getByRole('button', { name: /^Another song instead/ }).nth(1).click(); await page.getByRole('list', { name: 'Other songs for this place' }).or(page.getByText('No other song fits')).first().waitFor(); await page.getByText(/^Left out:/).click() } },
  setall: { hash: 'set', ready: (page) => page.getByRole('list', { name: 'The set' }).waitFor() },
  suggestorder: { hash: 'playlists?id=2', ready: (page) => openSuggestOrder(page) },
  clubcheck: { hash: 'playlists?id=1', ready: (page) => openClubCheck(page) },
  manysongs: { hash: 'library', view: 'list', ready: (page) => selectSome(page) },
  nopanel: { hash: 'library', view: 'list', ready: (page) => page.getByRole('button', { name: 'Song panel' }).click() },
  addto: { hash: 'library', ready: (page) => openAddTo(page) },
  usb: { hash: 'usb', ready: (page) => openUsb(page) },
  genres: { hash: 'genres' },
  genremine: { hash: 'genres?ears=mine' },
  genreworld: { hash: 'genres?ears=world' },
  genrecompare: { hash: 'genres?ears=compare', ready: async (page) => { await page.getByRole('button', { name: /^I say / }).first().click(); await page.getByRole('region', { name: 'Songs of this ribbon' }).getByRole('listitem').first().waitFor() } },
  genreglow: { hash: 'genres?view=glow' },
  genrespace: { hash: 'genres?view=space' },
  genretime: { hash: 'genres?view=glow&over=1' },
  genreislands: { hash: 'genres?view=islands' },
  genretree: { hash: 'genres?tab=tree' },
  genre: { hash: 'genres?g=2' },
  unmapped: { hash: 'genres?tab=unmapped' },
  genrechanges: { hash: 'genres?tab=history' },
  clash: { hash: 'review', ready: async (page) => {
    await page.getByRole('button', { name: 'See all as a list' }).click()
    await page.getByRole('button', { name: /^Afro House or Deep House/ }).click()
    await page.getByRole('heading', { name: 'Afro House or Deep House?' }).waitFor()
  } },
  duplicates: { hash: 'duplicates' },
  issues: { hash: 'issues' },
  review: { hash: 'review' },
  reviewlist: { hash: 'review', ready: (page) => page.getByRole('button', { name: 'See all as a list' }).click() },
  reviewask: { hash: 'review?kind=genre' },
  reviewwall: { hash: 'review?kind=genre', ready: (page) => page.getByRole('button', { name: /^Take some out/ }).click() },
  reviewdetail: { hash: 'review?kind=detail' },
  album: { hash: 'library', ready: (page) => openAlbum(page) },
  cues: { hash: 'library', ready: (page) => openCues(page) },
  beatgrid: { hash: 'library', ready: async (page) => { await openCues(page); await page.getByRole('button', { name: 'Beat grid' }).click(); await page.getByRole('region', { name: 'Beat grid' }).waitFor() } },
  earstart: { hash: 'ear' },
  yardstart: { hash: 'yardstick' },
  games: { hash: 'games', ready: (page) => page.getByRole('heading', { name: 'Odd one out' }).waitFor() },
  gameodd: { hash: 'games', ready: async (page) => { await openGame(page, 'House'); await page.keyboard.press('Shift+Digit2') } },
  gamehome: { hash: 'games', ready: (page) => openGame(page, 'home') },
  gamebetween: { hash: 'games', ready: async (page) => { await openGame(page, 'home'); await page.keyboard.press('Shift+Digit1'); await page.keyboard.press('Shift+Digit2'); await page.keyboard.press('ArrowLeft'); await page.keyboard.press('ArrowLeft') } },
  gameproposal: { hash: 'games', ready: (page) => playGame(page) },
  gamedone: { hash: 'games', ready: async (page) => { await playGame(page); await page.getByRole('button', { name: /^Change \d+ songs?$/ }).click(); await page.getByRole('link', { name: 'See the map' }).waitFor(); await undoGame(page) } },
  gamecheck: { hash: 'games', ready: (page) => openGame(page, 'check') },
  gamechecked: { hash: 'games', ready: async (page) => { await openGame(page, 'check'); await playCheck(page) } },
  gamepair: { hash: 'games', ready: (page) => openSplit(page) },
  gamesort: { hash: 'games', ready: async (page) => { await openSplit(page); await page.keyboard.press('Enter'); await page.getByRole('heading', { name: 'Which one is it more like?' }).waitFor(); await undoSplit(page) } },
  gamesplit: { hash: 'games', ready: async (page) => { await openSplit(page); await sortSplit(page); await undoSplit(page) } },
  gamevibe: { hash: 'games', ready: async (page) => { await openVibe(page); await page.keyboard.press('Shift+Digit2') } },
  gamevibeend: { hash: 'games', ready: async (page) => { await openVibe(page); await page.keyboard.press('Shift+Digit1'); await page.keyboard.press('Enter'); await page.getByRole('button', { name: 'That’s enough' }).click(); await page.getByLabel('Has it a word now?').waitFor() } },
  gamewander: { hash: 'games', ready: async (page) => { await page.getByRole('button', { name: 'Start: Wander' }).click(); await page.getByRole('heading', { name: /^Does it fit in/ }).waitFor() } },
  gamewanderend: { hash: 'games', ready: async (page) => { await page.getByRole('button', { name: 'Start: Wander' }).click(); await page.getByRole('heading', { name: /^Does it fit in/ }).waitFor(); const at = page.getByRole('progressbar', { name: 'Rounds' }); await page.keyboard.press('o'); await page.waitForFunction(() => document.querySelector('[role=progressbar][aria-label=Rounds]')?.getAttribute('aria-valuenow') === '1'); await page.keyboard.press('Enter'); await page.waitForFunction(() => document.querySelector('[role=progressbar][aria-label=Rounds]')?.getAttribute('aria-valuenow') === '2'); await page.getByRole('button', { name: 'That’s enough' }).click(); await at.waitFor({ state: 'detached' }); await page.getByRole('heading', { name: '1 of 2 felt off' }).waitFor() } },
  views: { hash: 'views', ready: (page) => page.getByRole('heading', { name: /^Are these both/ }).waitFor() },
  yardstick: { hash: 'yardstick', ready: async (page) => { const start = page.getByRole('button', { name: 'Start listening' }); await start.or(page.getByLabel('Genre', { exact: true })).first().waitFor(); if (await start.isVisible()) await start.click(); await page.getByLabel('Genre', { exact: true }).waitFor() } },
  ear: { hash: 'ear?for=peak' },
  attributes: { hash: 'library?sort=dim_dark&desc=true', view: 'list', ready: (page) => page.locator('.cell.dim_dark .place').first().waitFor() },
  sharepicture: { hash: 'overview?share=1', ready: (page) => page.getByRole('dialog').getByRole('img', { name: /^Landscape/ }).waitFor() },
  earresult: { hash: 'ear?for=peak', ready: openEar },
  anatomy: { hash: 'anatomy?song=3', ready: (page) => page.getByRole('heading', { name: 'What stands out' }).waitFor() },
  landscape: { hash: 'library', ready: (page) => openSound(page) },
  flight: { hash: 'playlists', ready: (page) => openFlight(page) },
  parts: { hash: 'library', ready: (page) => openParts(page) },
  saveloop: { hash: 'library', ready: async (page) => { await openCues(page); await page.getByRole('button', { name: /^A .*play hot cue/ }).click(); await page.getByRole('button', { name: '4 beats', exact: true }).click(); await page.getByRole('button', { name: 'Save loop as WAV…' }).click(); await page.getByRole('dialog').waitFor() } },
  friends: { hash: 'friends' },
  friendunsure: { hash: 'friend?id=1&have=unsure', ready: (page) => page.getByRole('button', { name: /^Same song/ }).first().waitFor() },
  friendfit: { hash: 'friend?id=1&have=theirs', ready: (page) => page.getByText(/^You have/).first().waitFor() },
  friend: { hash: 'friend?id=1', ready: (page) => page.getByRole('table').getByRole('row').nth(3).waitFor() },
  moments: { hash: 'library', ready: async (page) => { await openCues(page); await page.getByRole('button', { name: 'Similar moments' }).click(); await page.getByRole('list', { name: 'Songs with a similar moment' }).waitFor() } },
  shopping: { hash: 'shopping', ready: (page) => page.getByRole('list', { name: 'To get' }).waitFor() },
  samples: { hash: 'samples', ready: (page) => page.getByRole('option').nth(5).click() },
  // The chosen sample while it plays: held there, a sound is over too soon to look at.
  samplesounding: { hash: 'samples?kind=kick', ready: async (page) => { await page.getByRole('option').first().click(); await page.getByRole('option').first().evaluate((row) => row.classList.add('sounding')) } },
  samplesalike: { hash: 'samples?kind=kick', ready: async (page) => { await page.getByRole('option').first().click(); await page.getByRole('button', { name: 'More like this' }).click(); await page.getByText('Sounds like').waitFor() } },
  samplefits: { hash: 'samples', ready: async (page) => { await page.getByRole('button', { name: 'What fits a song…' }).click(); await page.getByRole('dialog').getByRole('button', { name: 'My library' }).click(); await page.getByRole('searchbox', { name: 'Search the library' }).fill('Hollow Bloom'); await page.getByRole('list', { name: 'Songs' }).getByRole('button', { name: /^Hollow Bloom|^Salt Rain|^Slow Mirror/ }).first().click(); await page.getByText(/^Fits/).waitFor() } },
  samplefolders: { hash: 'samples', ready: (page) => page.getByRole('button', { name: 'Folders' }).click() },
  studio: { hash: 'studio', ready: (page) => openStudio(page) },
  studioempty: { hash: 'studio' },
  versions: { hash: 'studio?view=versions', ready: (page) => openVersions(page) },
  versionsempty: { hash: 'studio?view=versions' },
  songpicker: { hash: 'studio', ready: async (page) => { await page.getByRole('button', { name: 'Add a reference…' }).click(); await page.getByRole('list', { name: 'Songs' }).waitFor() } },
  share: { hash: 'share', ready: (page) => page.getByRole('table', { name: 'Songs in the file' }).getByRole('row').nth(3).waitFor() },
  upgrades: { hash: 'upgrades', ready: (page) => page.getByRole('region', { name: 'Ready to swap' }).waitFor() },
  tidy: { hash: 'tidy', ready: (page) => openTidy(page) },
  history: { hash: 'history' },
  jobs: { hash: 'jobs' },
  settings: { hash: 'settings' },
  protect: { hash: 'settings?to=protect' },
  answers: { hash: 'settings?to=answers' },
  backups: { hash: 'settings?to=backups', ready: (page) => page.getByText('They are in').waitFor() },
  rescue: { hash: 'library', ready: (page) => brokenDatabase(page) },
  switchfolder: { hash: 'settings', ready: (page) => page.getByRole('button', { name: 'Switch…' }).first().click() },
  advanced: { hash: 'settings?to=advanced-part' },
  display: { hash: 'settings?to=display' },
  copies: { hash: 'settings?to=copies' },
  online: { hash: 'settings?to=online' },
  spotify: { hash: 'settings?to=spotify' },
}

/** The song panel beside a playlist. @param {Page} page */
async function openSong(page) {
  await page.locator('ol a[href*="track="]').nth(1).click()
  await page.getByRole('region', { name: 'Track', exact: true }).getByRole('button', { name: /^Mixes well with/ }).waitFor()
}

/** @param {Page} page */
async function openSuggestOrder(page) {
  await page.getByRole('button', { name: 'Suggest an order…' }).click()
  await page.getByRole('list', { name: 'Suggested order' }).waitFor()
}

/** Only in the big library (`npm run demo:big`): lists with hundreds of rows. */
/** @type {typeof PAGES} */
export const BIG_PAGES = {
  bigreview: { hash: 'review' },
  bigreviewlist: { hash: 'review', ready: (page) => page.getByRole('button', { name: 'See all as a list' }).click() },
  biggenres: { hash: 'review?kind=genre', ready: (page) => page.getByRole('button', { name: /^Take some out/ }).click() },
  bigrecordings: { hash: 'review?kind=recording' },
  bigplaylists: { hash: 'playlists' },
  bigcompact: { hash: 'playlists', ready: (page) => page.getByRole('button', { name: 'List', exact: true }).click() },
  biglist: { hash: 'playlists?id=3', ready: (page) => scrollDown(page) },
  bigown: { hash: 'playlists?id=4', ready: (page) => scrollDown(page) },
  bigusb: { hash: 'usb' },
  bighistory: { hash: 'history' },
  bigjobs: { hash: 'jobs' },
  bigfriend: { hash: 'friend?id=2', ready: (page) => page.getByRole('table').getByRole('row').nth(3).waitFor() },
}

/** @param {Page} page */
async function scrollDown(page) {
  await page.locator('ol li').nth(20).waitFor()
  await page.locator('.page').evaluate((el) => el.scrollTo(0, 3000))
}

/** @param {Page} page */
async function openAskAi(page) {
  await page.evaluate(() =>
    fetch('/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', 'X-Cratewise': '1' },
      body: JSON.stringify({ online: { anthropic: true } }),
    }),
  )
  await page.getByRole('grid').getByRole('gridcell').nth(3).click({ button: 'right' })
  await page.getByRole('menuitem', { name: /^Ask AI/ }).click()
  await page.getByText('Will cost about').waitFor()
}

/** @param {Page} page */
async function openAddTo(page) {
  await page.getByRole('grid').getByRole('gridcell').nth(3).click()
  await page.keyboard.press('p')
  await page.getByRole('dialog').getByText('Warm-up').waitFor()
}

/** @param {Page} page */
async function openTidy(page) {
  await page.getByRole('button', { name: 'Show what would move' }).click()
  await page.getByRole('heading', { name: /would move/ }).waitFor()
}

/** @param {Page} page */
async function openClubCheck(page) {
  await page.getByRole('button', { name: 'Check for the club' }).click()
  await page.getByRole('region', { name: 'Club check' }).waitFor()
}

/** @param {Page} page */
async function openUsb(page) {
  await page.getByRole('checkbox', { name: /^(Friday night|Warm-up Berlin 2018)/ }).first().check()
  await page.getByText(/to copy \(/).waitFor()
}

/** @param {Page} page @param {boolean} [playing] @param {string} [tab] */
async function openDeck(page, playing = false, tab) {
  await page.getByRole('grid').getByRole('gridcell').nth(3).click()
  const deck = page.getByRole('region', { name: 'Track' })
  await deck.getByRole('heading', { level: 2 }).waitFor()
  if (playing) {
    await deck.getByRole('button', { name: 'Play', exact: true }).click()
    await deck.getByRole('slider', { name: 'Position' }).click()
    await deck.getByRole('button', { name: 'Pause' }).click()
  }
  if (tab) await openPart(page, tab)
}

/** Unfold a part of the song panel. @param {Page} page @param {string} name */
export async function openPart(page, name) {
  const part = page.getByRole('region', { name: 'Track' }).getByRole('button', { name, exact: true })
  if ((await part.getAttribute('aria-expanded')) === 'false') await part.click()
}

/** @param {Page} page @param {string} name */
export async function openFilter(page, name) {
  const filters = page.getByRole('button', { name: 'Filters', exact: true })
  await filters.or(page.getByRole('button', { name, exact: true })).first().waitFor() // the page may still be loading
  if ((await filters.count()) && (await filters.getAttribute('aria-expanded')) === 'false') await filters.click()
  await page.getByRole('button', { name, exact: true }).click()
}

/** @param {Page} page */
async function selectSome(page) {
  await page.getByRole('grid').getByRole('gridcell').nth(3).click()
  for (let i = 0; i < 5; i++) await page.keyboard.press('Shift+ArrowDown')
  await page.getByRole('heading', { name: '6 songs selected' }).waitFor()
}
export const THEMES = /** @type {const} */ (['dark', 'light'])

/**
 * Open a page in a theme and wait until its data is there.
 * @param {Page} page @param {string} base @param {string} name @param {string} theme
 */
export async function openPage(page, base, name, theme) {
  const { hash, ready, view = 'split' } = PAGES[name] ?? BIG_PAGES[name]
  await page.addInitScript(
    ([t, v]) => {
      localStorage.setItem('cratewise.theme', t)
      localStorage.setItem('cratewise.library-view', v)
    },
    [theme, view],
  )
  // Not "networkidle": the job stream stays open. Quiet = nothing under way for 400 ms.
  const quiet = watch(page)
  await page.goto(`${base}/#/${hash}`)
  await quiet()
  if (ready) {
    await ready(page)
    await quiet()
  }
}

/** @param {Page} page */
function watch(page) {
  let last = Date.now()
  const open = new Set()
  page.on('request', (r) => {
    // The player holds on to a song it has loaded: that request stays open too.
    if (['eventsource', 'media'].includes(r.resourceType())) return
    open.add(r)
    last = Date.now()
  })
  /** @param {import('@playwright/test').Request} r */
  const done = (r) => {
    open.delete(r)
    last = Date.now()
  }
  page.on('requestfinished', done)
  page.on('requestfailed', done)
  return async () => {
    const start = Date.now()
    last = start
    // Sound files may stay open while they play: don't wait for those forever.
    while (Date.now() - last < 400 || (open.size && Date.now() - start < 15_000)) await page.waitForTimeout(100)
  }
}

/** @param {Page} page */
async function openProof(page) {
  await openDeck(page, false, 'Sound quality')
  await page.getByRole('button', { name: 'Show the proof' }).click()
  await page.getByRole('button', { name: /^Only above/ }).waitFor({ timeout: 90_000 })
}

/** @param {Page} page */
async function openCompare(page) {
  await page.getByRole('button', { name: 'Hear the difference' }).first().click()
  await page.getByRole('button', { name: /^Only above/ }).nth(1).waitFor({ timeout: 90_000 })
}

/** The demo's one real album, found the way a user finds it. @param {Page} page */
export async function openAlbum(page) {
  await page.locator('#search').fill('Night Ferry')
  await page.getByRole('region', { name: 'Track' }).getByRole('link', { name: 'Night Ferry' }).click()
  await page.getByRole('heading', { level: 1, name: 'Night Ferry' }).waitFor()
}

/** The cue page of the song that is long enough to have parts, without cues. @param {Page} page */
async function openParts(page) {
  await page.evaluate(async () => {
    const id = (await (await fetch('/api/tracks?q=Wisłą')).json()).items[0].id
    await fetch(`/api/tracks/${id}/cues`, { method: 'PUT', headers: { 'Content-Type': 'application/json', 'X-Cratewise': '1' }, body: '{"cues":[]}' })
    location.hash = `/cues?of=${id}`
  })
  await page.getByRole('group', { name: 'Parts of the song' }).waitFor({ timeout: 90_000 })
}

/** Enough answers for a result, always the same ones. @param {Page} page */
async function openEar(page) {
  await page.evaluate(async () => {
    const headers = { 'Content-Type': 'application/json', 'X-Cratewise': '1' }
    const land = async (/** @type {number} */ id) => ((t) => t.bpm + 8 * (t.energy ?? 0))(await (await fetch(`/api/tracks/${id}`)).json())
    let now = await (await fetch('/api/ear/peak')).json()
    while (now.answers < 45) {
      const [a, b] = now.pair
      const answer = (await land(a.id)) > (await land(b.id)) ? 'left' : 'right'
      now = await (await fetch('/api/ear/peak', { method: 'POST', headers, body: JSON.stringify({ left: a.id, right: b.id, answer }) })).json()
    }
  })
  await page.reload()
  await page.getByRole('region', { name: 'Result' }).waitFor({ timeout: 90_000 })
}

/** A song as a landscape, with its parts. @param {Page} page */
export async function openSound(page) {
  await page.getByRole('region', { name: 'Track' }).getByRole('button', { name: 'Landscape' }).click()
  await page.getByRole('slider', { name: /^Place in/ }).waitFor({ timeout: 90_000 })
}

/** The first playlist with songs of the library, as a flight. @param {Page} page */
export async function openFlight(page) {
  await page.evaluate(async () => {
    for (const p of await (await fetch('/api/playlists')).json()) {
      const d = await (await fetch(`/api/playlists/${p.id}`)).json()
      if (d.items.filter((/** @type {any} */ i) => i.match.track).length > 3) return void (location.hash = `/flight?playlist=${p.id}`)
    }
  })
  await page.getByRole('list', { name: 'The songs in their order' }).waitFor()
}

/** The cue page of the first song, with a hot cue A. @param {Page} page */
export async function openCues(page) {
  await page.getByRole('region', { name: 'Track' }).getByRole('button', { name: 'Set cues' }).click()
  await page.getByRole('region', { name: 'Hot cues' }).waitFor({ timeout: 90_000 })
  const a = page.getByRole('button', { name: 'A Set hot cue here' })
  if (await a.isVisible()) await a.click()
}

/** A track with three versions; the list and the comparison are made up, the files are the demo's.
 * @param {import('@playwright/test').Page} page */
async function openVersions(page) {
  const song = await page.evaluate(async () => (await (await fetch('/api/tracks?q=Wisłą')).json()).items[0].path)
  const at = (/** @type {number} */ day) => `2026-12-${day}T21:14:00Z`
  const version = (/** @type {string} */ name, /** @type {number} */ day) => ({ path: song, name, folder: '', at: at(day) })
  await page.route('**/api/versions?folder=**', (r) => r.fulfill({ json: { more: false, songs: [
    { key: 'night bus', title: 'Night Bus', notes: 2, versions: [version('Night Bus v3.wav', 27), { ...version('Night Bus v2.wav', 20), path: song + '#2' }, { ...version('Night Bus v1.wav', 12), path: song + '#1' }] },
    { key: '夜', title: '夜のバス, a very long working title that nobody has shortened yet', notes: 0, versions: [version('夜のバス v1.wav', 10)] },
  ] } }))
  await page.route('**/api/versions/measure', (r) => r.fulfill({ json: { ok: true } }))
  const drawn = Array.from({ length: 480 }, (_, i) => (i < 60 || i > 420 ? 45 : i > 200 && i < 260 ? 30 : 80) + ((i * 7) % 11))
  const numbers = { lufs: -9, loudest: -7, peak_db: -0.5, range_lu: 5, punch: 7, curve: [], ranges: [], loudness: [], excerpt: { start_s: 70, lufs: -7 }, capped: false }
  const same = { mine: 0, low: 0, high: 0, off: 0 }
  await page.route('**/api/versions/compare', (r) => r.fulfill({ json: {
    new: { ...numbers, seconds: 240, drawn }, old: { ...numbers, seconds: 225, drawn: [...drawn.slice(0, 60), ...drawn.slice(90)] }, same: true,
    sound: { whole: { lufs: { mine: -9, low: -10.2, high: -10.2, off: 1.2 }, loudest: same, peak_db: same, range_lu: same, punch: same }, narrow: [], hz: [], low: [], high: [], ranges: [{ name: 'sub', level: { mine: -8, low: -9.4, high: -9.4, off: 1.4 }, width: same }] },
    pieces: [{ from: 0, to: 30, shift: 0 }, { from: 45, to: 240, shift: 15 }],
    moved: [{ kind: 'added', at: 30, seconds: 15, where: '' }],
    changes: [{ band: 'bass', from: 130, to: 210, db: 2.8, whole: false }, { band: 'highs', from: 60, to: 98, db: -1.9, whole: false }],
  } }))
  await page.route('**/api/versions/notes?**', (r) => r.fulfill({ json: [
    { id: 1, song: 'night bus', version: 'Night Bus v2.wav', at_ms: 64000, text: 'Clap is too loud', done: true },
    { id: 2, song: 'night bus', version: 'Night Bus v3.wav', at_ms: 98000, text: 'Break needs four more bars', done: false },
    { id: 3, song: 'night bus', version: 'Night Bus v3.wav', at_ms: 180000, text: 'Hats a little to the left?', done: false },
  ] }))
  const button = page.getByRole('button', { name: /^(Choose the folder|Change…)/ })
  await button.click()
  await page.getByRole('dialog').getByLabel('Folder').fill('D:\\Bounces')
  await page.getByRole('button', { name: 'Show my tracks' }).click()
  await page.getByRole('button', { name: /^Night Bus/ }).click()
  await page.getByRole('heading', { name: 'What changed' }).waitFor()
}

/** One song of the library as the own track, two others as references.
 * @param {import('@playwright/test').Page} page */
async function openStudio(page) {
  for (const song of [0, 1, 2]) {
    await page.getByRole('button', { name: song ? 'Add a reference…' : 'Choose my track…' }).click()
    await page.getByRole('button', { name: 'My library' }).click()
    if (!song) {
      await page.getByRole('searchbox', { name: 'Search the library' }).fill('Wisłą') // long enough for every kind of part
      await page.getByRole('list', { name: 'Songs' }).locator('.row').filter({ hasText: 'Wisłą' }).first().click()
    } else await page.getByRole('list', { name: 'Songs' }).locator('.row').nth(song).click()
  }
  await page.getByRole('heading', { name: 'What differs' }).waitFor({ timeout: 90_000 })
  await page.getByText('Finding the beats…').first().waitFor({ state: 'detached', timeout: 90_000 })
}

/** A genre game: "Where does it live?" (home) or "Odd one out" with a genre.
 * @param {Page} page @param {string} which */
export async function openGame(page, which) {
  const section = page.locator('section').filter({ has: page.getByRole('heading', { name: { home: 'Where does it live?', check: 'Can you tell them apart?' }[which] ?? 'Odd one out' }) })
  const place = which === 'home' || which === 'check' ? section.getByRole('button').first() : section.getByRole('button', { name: new RegExp(`^${which} `) })
  await place.click()
  await page.getByRole('progressbar', { name: 'Rounds' }).waitFor()
}

/** Played to the end: always the first song.
 * @param {Page} page */
export async function playGame(page) {
  await openGame(page, 'House')
  const at = page.getByRole('progressbar', { name: 'Rounds' })
  for (let n = 0; n < 20 && (await at.isVisible()); n++) {
    await page.keyboard.press('Shift+Digit1')
    await page.getByRole('button', { name: /^Next ↵/ }).click()
    await page.waitForFunction((was) => document.querySelector('[role=progressbar][aria-label=Rounds]')?.getAttribute('aria-valuenow') !== was, String(n))
  }
  await page.getByRole('heading', { name: 'What your answers come to' }).waitFor()
}

/** Every song is said to be from the genre on the left.
 * @param {Page} page */
export async function playCheck(page) {
  const at = page.getByRole('progressbar', { name: 'Rounds' })
  for (let n = 0; n < 10; n++) {
    await page.waitForFunction((was) => document.querySelector('[role=progressbar][aria-label=Rounds]')?.getAttribute('aria-valuenow') === was, String(n))
    await page.keyboard.press('ArrowLeft')
  }
  await at.waitFor({ state: 'detached' })
  await page.getByRole('heading', { name: 'What you could do' }).waitFor()
}

/** "Two things in here?" about Techno. The demo library has too few songs of one genre, so 60 songs become Techno first.
 * @param {Page} page */
export async function openSplit(page) {
  await page.evaluate(async () => {
    const get = async (/** @type {string} */ url) => (await fetch(url)).json()
    const techno = (await get('/api/genres')).nodes.find((/** @type {{ name: string }} */ n) => n.name === 'Techno').id
    const some = (await get('/api/tracks?limit=60&sort=title')).items.map((/** @type {{ id: number }} */ t) => t.id)
    await fetch('/api/tracks/genres', { method: 'PUT', headers: { 'Content-Type': 'application/json', 'X-Cratewise': '1' }, body: JSON.stringify({ track_ids: some, genre_id: techno, verdict: 'accepted' }) })
    const game = await (await fetch('/api/games', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Cratewise': '1' }, body: JSON.stringify({ kind: 'split', genre_id: techno }) })).json()
    location.hash = `#/games?id=${game.id}`
  })
  await page.getByRole('heading', { name: 'Do these two differ in the way you mean?' }).waitFor()
}

/** "Collect the vibe" from the first song of a list that can be asked about.
 * @param {Page} page */
export async function openVibe(page) {
  await page.getByRole('button', { name: 'Choose a song' }).click()
  await page.getByRole('list', { name: 'Songs' }).getByRole('button', { name: /^(?!Listen|Pause)/ }).first().click()
  await page.getByRole('heading', { name: 'Which of these have the same feeling?' }).waitFor()
}

/** Every other song to the other side.
 * @param {Page} page */
export async function sortSplit(page) {
  await page.getByRole('button', { name: /^Yes, sort by this/ }).click()
  for (let n = 1; n < 11; n++) {
    await page.waitForFunction((was) => document.querySelector('[role=progressbar][aria-label=Rounds]')?.getAttribute('aria-valuenow') === was, String(n))
    await page.keyboard.press(n % 2 ? 'ArrowLeft' : 'ArrowRight')
  }
  await page.getByLabel('What would you call this?').first().waitFor()
}

/** The 60 songs go back to where they were.
 * @param {Page} page */
export async function undoSplit(page) {
  await page.evaluate(async () => {
    const get = async (/** @type {string} */ url) => (await fetch(url)).json()
    const techno = (await get('/api/genres')).nodes.find((/** @type {{ name: string }} */ n) => n.name === 'Techno').id
    const some = (await get('/api/tracks?limit=60&sort=title')).items.map((/** @type {{ id: number }} */ t) => t.id)
    await fetch('/api/tracks/genres', { method: 'PUT', headers: { 'Content-Type': 'application/json', 'X-Cratewise': '1' }, body: JSON.stringify({ track_ids: some, genre_id: techno, verdict: null }) })
  })
}

/** Take the game back behind the page's back: the picture stays, and the next page finds the same library.
 * @param {Page} page */
async function undoGame(page) {
  await page.evaluate(async () => {
    const steps = await (await fetch('/api/genres/history')).json()
    const r = await fetch(`/api/genres/history/${steps[0].id}/undo`, { method: 'POST', headers: { 'X-Cratewise': '1', 'Content-Type': 'application/json' }, body: '{}' })
    if (!r.ok) throw new Error(`undo: ${r.status}`)
  })
}
