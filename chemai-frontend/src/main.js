import { createApp } from 'vue'
import './style.css'
const entry=/^\/student(?:\/|$)|^\/family\/connect$/.test(location.pathname)?import('./StudentApp.vue'):import('./App.vue')
entry.then(({default:App})=>createApp(App).mount('#app'))
