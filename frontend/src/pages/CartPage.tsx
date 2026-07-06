// ============================================================
// CART PAGE
//
// Halaman ini adalah "transisi" antara browsing (pure frontend state)
// dan checkout (backend terlibat).
//
// Di sini user bisa:
// - Review item yang sudah dipilih (dari CartContext)
// - Ubah quantity (update CartContext)
// - Hapus item (update CartContext)
// - Lanjut ke checkout (navigate ke /checkout)
//
// SEMUA operasi di halaman ini murni frontend state (CartContext).
// Backend belum dipanggil sama sekali.
// ============================================================

import { Trash2, Plus, Minus, ShoppingBag, ArrowLeft } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useCart } from '../contexts/CartContext'

export function CartPage() {
  const { items, totalPrice, totalItems, updateQuantity, removeItem } = useCart()
  const navigate = useNavigate()

  // Empty cart state
  if (items.length === 0) {
    return (
      <div className="page">
        <div className="empty-cart">
          <ShoppingBag size={64} className="empty-cart-icon" />
          <h2>Keranjang Kosong</h2>
          <p>Belum ada produk yang ditambahkan.</p>
          <button className="btn btn-primary" onClick={() => navigate('/')}>
            <ArrowLeft size={16} /> Lihat Produk
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Keranjang Belanja</h1>
          <p className="page-subtitle">{totalItems} item</p>
        </div>
        <button className="btn btn-ghost" onClick={() => navigate('/')}>
          <ArrowLeft size={16} /> Lanjut Belanja
        </button>
      </div>

      <div className="cart-layout">
        {/* ============================================================
            CART ITEMS LIST
            Semua ini adalah state frontend - belum ada API call
        ============================================================ */}
        <div className="cart-items">
          {items.map((item) => (
            <div key={item.product_id} className="cart-item">
              <div className="cart-item-info">
                <h3>{item.product_name}</h3>
                <p className="cart-item-price">
                  Rp {item.unit_price.toLocaleString('id-ID')} / item
                </p>
              </div>

              <div className="cart-item-controls">
                {/* Quantity stepper - update CartContext */}
                <div className="quantity-stepper">
                  <button
                    className="stepper-btn"
                    onClick={() =>
                      updateQuantity(item.product_id, item.quantity - 1)
                    }
                  >
                    <Minus size={14} />
                  </button>
                  <span className="quantity-display">{item.quantity}</span>
                  <button
                    className="stepper-btn"
                    onClick={() =>
                      updateQuantity(item.product_id, item.quantity + 1)
                    }
                  >
                    <Plus size={14} />
                  </button>
                </div>

                {/* Subtotal per item */}
                <span className="cart-item-subtotal">
                  Rp {(item.unit_price * item.quantity).toLocaleString('id-ID')}
                </span>

                {/* Hapus item */}
                <button
                  className="remove-btn"
                  onClick={() => removeItem(item.product_id)}
                >
                  <Trash2 size={16} />
                </button>
              </div>
            </div>
          ))}
        </div>

        {/* ============================================================
            ORDER SUMMARY SIDEBAR
        ============================================================ */}
        <div className="cart-summary">
          <h2>Ringkasan</h2>

          <div className="summary-rows">
            {items.map((item) => (
              <div key={item.product_id} className="summary-row">
                <span>
                  {item.product_name} × {item.quantity}
                </span>
                <span>Rp {(item.unit_price * item.quantity).toLocaleString('id-ID')}</span>
              </div>
            ))}
          </div>

          <div className="summary-divider" />

          <div className="summary-total">
            <span>Total</span>
            <span className="total-amount">
              Rp {totalPrice.toLocaleString('id-ID')}
            </span>
          </div>

          {/* 
            Tombol ini adalah TITIK TRANSISI frontend → backend.
            Setelah klik ini, user masuk ke checkout page dan
            backend akan mulai dipanggil.
          */}
          <button
            className="btn btn-primary btn-full"
            onClick={() => navigate('/checkout')}
          >
            Lanjut ke Checkout
          </button>

          <p className="cart-note">
            Harga akhir akan diverifikasi oleh server saat checkout.
          </p>
        </div>
      </div>
    </div>
  )
}