import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.tsx'

// StrictMode: mode development yang mendeteksi bug umum
// Di StrictMode, setiap komponen di-render 2x untuk mendeteksi side effects yang tidak aman
// StrictMode TIDAK berjalan di production build
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
