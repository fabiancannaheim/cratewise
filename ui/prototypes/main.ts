import { mount } from 'svelte'
import '@fontsource-variable/archivo/wdth.css'
import '../src/app.css'
import './proto.css'
import App from './App.svelte'
mount(App, { target: document.getElementById('app')! })
