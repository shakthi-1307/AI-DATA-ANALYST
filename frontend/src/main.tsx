import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/besley/wght.css'
import '@fontsource-variable/public-sans/wght.css'
import './index.css'
import './App.css'
import App from './App.tsx'
import { applyTheme, readTheme } from './theme'

// Before the first paint, so the page never flashes in the wrong theme
applyTheme(readTheme())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
