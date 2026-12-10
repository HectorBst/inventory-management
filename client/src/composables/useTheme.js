import { ref, computed } from 'vue'

const STORAGE_KEY = 'app-theme'
const THEMES = ['light', 'dark']

const systemQuery = window.matchMedia('(prefers-color-scheme: dark)')

// Shared theme state (singleton pattern)
// savedTheme is null until the user clicks the toggle: until then we follow the OS setting
let savedTheme = localStorage.getItem(STORAGE_KEY)
if (!THEMES.includes(savedTheme)) {
  savedTheme = null
}

const getSystemTheme = () => (systemQuery.matches ? 'dark' : 'light')
const currentTheme = ref(savedTheme || getSystemTheme())

// The CSS variables in App.vue switch on this attribute:
// :root holds the light palette, [data-theme="dark"] overrides it
const applyTheme = (theme) => {
  document.documentElement.setAttribute('data-theme', theme)
}

// Applied when this module is first imported (before the app mounts)
// so the first render already uses the right palette
applyTheme(currentTheme.value)

// Follow live changes of the OS setting, but only while the user has made no explicit choice
systemQuery.addEventListener('change', () => {
  if (savedTheme === null) {
    currentTheme.value = getSystemTheme()
    applyTheme(currentTheme.value)
  }
})

export function useTheme() {
  const isDark = computed(() => currentTheme.value === 'dark')

  // Set the theme explicitly, remember it and update the <html> attribute
  const setTheme = (theme) => {
    if (!THEMES.includes(theme)) return
    currentTheme.value = theme
    savedTheme = theme
    localStorage.setItem(STORAGE_KEY, theme)
    applyTheme(theme)
  }

  const toggleTheme = () => {
    setTheme(isDark.value ? 'light' : 'dark')
  }

  return {
    // State
    currentTheme,

    // Computed
    isDark,

    // Methods
    setTheme,
    toggleTheme
  }
}
