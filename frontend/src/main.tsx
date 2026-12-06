import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { detectSameOriginGateway } from './session/settings'
import './theme/theme.css'
import './styles/app.css'

void detectSameOriginGateway()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
