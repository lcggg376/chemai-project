import { createApp } from 'vue'
import './style.css'
import 'katex/dist/katex.min.css'
const entry=/^\/parent(?:\/|$)/.test(location.pathname)?import('./ParentApp.vue'):/^\/student(?:\/|$)|^\/family\/connect$/.test(location.pathname)?import('./StudentApp.vue'):import('./App.vue')
entry.then(({default:App})=>createApp(App).mount('#app'))
