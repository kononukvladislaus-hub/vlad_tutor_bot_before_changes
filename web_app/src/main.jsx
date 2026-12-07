import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import { ThemeProvider } from './theme/ThemeContext.jsx'
import { applyTheme, getStoredTheme } from './utils/theme.js'

applyTheme(getStoredTheme())

try {
  console.log('[TG:main] window.Telegram.WebApp.initData =', window?.Telegram?.WebApp?.initData)
  console.log('[TG:main] WebApp =', window?.Telegram?.WebApp)
} catch (error) {
  console.warn('[TG:main] initData log failed', error)
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <ThemeProvider>
        <App />
      </ThemeProvider>
    </ErrorBoundary>
  </StrictMode>,
)
