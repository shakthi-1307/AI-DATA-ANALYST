export type Theme = 'light' | 'dark'

/** Light is the default. The choice is remembered in this browser. */
export function readTheme(): Theme {
  try {
    return localStorage.getItem('theme') === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
  try {
    localStorage.setItem('theme', theme)
  } catch {
    // The browser storage is turned off. The theme still changes for this visit.
  }
}
