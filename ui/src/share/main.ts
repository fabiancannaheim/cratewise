// The page others get (D-109): built as one script (vite.share.config.ts), put together with the
// data by core/picture.py.
import './safe'
import { mount } from 'svelte'
import '../app.css'
import './share.css'
import SharedLand, { type Picture } from '../components/charts/SharedLand.svelte'

const data = JSON.parse(document.getElementById('data')!.textContent!) as Picture
mount(SharedLand, { target: document.getElementById('app')!, props: { data, page: true } })
