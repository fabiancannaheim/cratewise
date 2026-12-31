import { mount } from 'svelte'
import '@fontsource-variable/archivo/wdth.css' // bundled: works offline (SIL OFL)
import './app.css'
import App from './App.svelte'

const app = mount(App, {
  target: document.getElementById('app')!,
})

export default app
