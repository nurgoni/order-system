// ============================================================
// APP.TSX - Root Component
//
// Komponen ini mengatur:
// 1. Provider wrapper (CartProvider membungkus semua halaman)
// 2. React Router setup
// 3. Layout struktur (Navbar + halaman)
//
// Konsep ROUTING:
// React Router memungkinkan SPA (Single Page Application) -
// URL berubah TANPA reload halaman. React mengganti komponen
// yang ditampilkan berdasarkan URL saat ini.
// ============================================================

import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { CartProvider } from './contexts/CartContext'
import { Navbar } from './components/Navbar'
import { ProductListPage } from './pages/ProductListPage'
import { CartPage } from './pages/CartPage'
import { CheckoutPage } from './pages/CheckoutPage'
import { OrderDetailPage } from './pages/OrderDetailPage'
import './index.css'

function App() {
  return (
    // BrowserRouter: menggunakan HTML5 History API untuk navigasi
    <BrowserRouter>
      {/* CartProvider: wrap seluruh app agar Context tersedia di mana saja */}
      <CartProvider>
        <div className="app-shell">
          {/* Navbar ada di luar Routes → tampil di semua halaman */}
          <Navbar />

          {/* Routes: hanya salah satu Route yang render pada satu waktu */}
          <Routes>
            <Route path="/" element={<ProductListPage />} />
            <Route path="/cart" element={<CartPage />} />
            <Route path="/checkout" element={<CheckoutPage />} />

            {/* :orderNumber adalah URL parameter - bisa diakses dengan useParams() */}
            <Route path="/orders/:orderNumber" element={<OrderDetailPage />} />
          </Routes>
        </div>
      </CartProvider>
    </BrowserRouter>
  )
}

export default App