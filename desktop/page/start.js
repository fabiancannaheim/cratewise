// The shell says how the start is going; it opens Cratewise itself when it's ready.
const call = window.__TAURI_INTERNALS__.invoke
const $ = (id) => document.getElementById(id)
const began = Date.now()

async function look() {
  const { error } = await call('startup')
  $('starting').hidden = !!error
  $('failed').hidden = !error
  $('message').textContent = error ?? ''
  if (Date.now() - began > 12000) $('note').textContent = 'Still working. After an update this can take a moment.'
  if (!error) setTimeout(look, 250)
}

$('retry').onclick = async () => {
  await call('retry')
  look()
}
$('logs').onclick = () => call('open_logs')
look()
