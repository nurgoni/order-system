// ============================================================
// NAVBAR COMPONENT
//
// Komponen ini mendemonstrasikan:
// 1. Mengakses Context (useCart) dari komponen yang jauh dari Provider
// 2. useNavigate untuk navigasi programmatic
// 3. NavLink untuk active state styling
// ============================================================

import { ShoppingCart, Package } from 'lucide-react'
import { NavLink, useNavigate } from 'react-router-dom'
import { useCart } from '../contexts/CartContext'

export function Navbar() {
  const { totalItems } = useCart()   // ambil totalItems dari global cart state
  const navigate = useNavigate()

  return (
    <nav className="navbar">
      <div className="navbar-inner">
        {/* Brand */}
        <NavLink to="/" className="navbar-brand">
          <Package size={22} />
          <span>OrderSys</span>
        </NavLink>

        {/* Links */}
        <div className="navbar-links">
          <NavLink
            to="/"
            className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
          >
            Produk
          </NavLink>

          {/* Cart button dengan badge */}
          <button className="cart-btn" onClick={() => navigate('/cart')}>
            <ShoppingCart size={20} />
            {/* Badge hanya muncul jika ada item */}
            {totalItems > 0 && (
              <span className="cart-badge">{totalItems}</span>
            )}
          </button>
        </div>
      </div>
    </nav>
  )
}