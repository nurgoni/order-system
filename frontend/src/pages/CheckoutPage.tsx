// ============================================================
// CHECKOUT PAGE
//
// Ini adalah titik TRANSISI antara frontend state dan backend.
// Di sinilah CartContext → API call → Order terjadi.
//
// Flow:
// 1. User isi email
// 2. User klik "Buat Order"
// 3. Generate idempotency key (UUID)
// 4. Call POST /orders dengan data dari CartContext
// 5. Kalau sukses → navigate ke /orders/:orderNumber
// 6. Kalau gagal (stok habis, dll) → tampilkan error
//
// Konsep penting: IDEMPOTENCY KEY
// Kalau user klik 2x atau internet putus lalu retry,
// backend akan return order yang sama (bukan bikin baru).
// ============================================================

import { useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertCircle, ShieldCheck, Loader } from 'lucide-react'
import { useCart } from '../contexts/CartContext'
import { orderApi } from '../services/api'

// Fungsi generate UUID v4 sederhana untuk idempotency key
function generateUUID(): string {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

export function CheckoutPage() {
  const { items, totalPrice, clearCart } = useCart()
  const navigate = useNavigate()

  const [email, setEmail] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // useRef: menyimpan nilai yang TIDAK menyebabkan re-render saat berubah.
  // Berbeda dengan useState yang trigger re-render.
  // Idempotency key harus stabil (tidak berubah) selama satu sesi checkout,
  // bahkan kalau komponen re-render. Itulah kenapa pakai useRef bukan useState.
  const idempotencyKeyRef = useRef<string>(generateUUID())

  const handleSubmit = async () => {
    // Validasi email sederhana di frontend sebelum kirim ke backend
    if (!email || !email.includes('@')) {
      setError('Masukkan email yang valid')
      return
    }

    if (items.length === 0) {
      setError('Keranjang kosong')
      return
    }

    setIsSubmitting(true)
    setError(null)

    try {
      // ============================================================
      // INI MOMEN TRANSISI: Frontend state → Backend API call
      //
      // Data yang dikirim ke backend:
      // - customer_email: dari input form
      // - items: dari CartContext, tapi HANYA product_id & quantity
      //   (harga TIDAK kita kirim, backend hitung sendiri dari DB)
      // ============================================================
      const order = await orderApi.create(
        {
          customer_email: email,
          // Transformasi CartItem → OrderItemCreate
          // Perhatikan: hanya kirim product_id dan quantity, bukan harga
          items: items.map((item) => ({
            product_id: item.product_id,
            quantity: item.quantity,
          })),
        },
        idempotencyKeyRef.current  // Idempotency key untuk prevent double order
      )

      // Order berhasil dibuat → bersihkan cart → navigate ke halaman order
      clearCart()
      navigate(`/orders/${order.order_number}`)
    } catch (err) {
      // Error dari backend (stok habis, produk tidak ditemukan, dll)
      setError(err instanceof Error ? err.message : 'Gagal membuat order')
      setIsSubmitting(false)
    }
  }

  // Guard: kalau cart kosong dan user akses checkout langsung
  if (items.length === 0) {
    return (
      <div className="page">
        <div className="empty-state">
          <p>Keranjang kosong. Silakan tambahkan produk terlebih dahulu.</p>
          <button className="btn btn-primary" onClick={() => navigate('/')}>
            Lihat Produk
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-header">
        <h1>Checkout</h1>
      </div>

      <div className="checkout-layout">
        {/* ============================================================
            FORM SECTION
        ============================================================ */}
        <div className="checkout-form">
          <section className="form-section">
            <h2>Informasi Kontak</h2>

            <div className="form-group">
              <label htmlFor="email">Email</label>
              <input
                id="email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="nama@email.com"
                className="form-input"
                disabled={isSubmitting}
              />
              <p className="form-hint">
                Konfirmasi order akan dikirim ke email ini.
              </p>
            </div>
          </section>

          {/* Error message dari backend */}
          {error && (
            <div className="error-alert">
              <AlertCircle size={18} />
              <span>{error}</span>
            </div>
          )}

          {/* ============================================================
              SUBMIT BUTTON
              Titik di mana API call terjadi
          ============================================================ */}
          <button
            className="btn btn-primary btn-full btn-lg"
            onClick={handleSubmit}
            disabled={isSubmitting || !email}
          >
            {isSubmitting ? (
              <>
                <Loader size={18} className="spin" />
                Memproses Order...
              </>
            ) : (
              <>
                <ShieldCheck size={18} />
                Buat Order — Rp {totalPrice.toLocaleString('id-ID')}
              </>
            )}
          </button>

          <p className="checkout-note">
            Harga final dihitung oleh server. Stok akan dikonfirmasi saat order dibuat.
          </p>
        </div>

        {/* ============================================================
            ORDER SUMMARY
        ============================================================ */}
        <div className="checkout-summary">
          <h2>Ringkasan Order</h2>

          <div className="summary-items">
            {items.map((item) => (
              <div key={item.product_id} className="summary-item">
                <div>
                  <p className="summary-item-name">{item.product_name}</p>
                  <p className="summary-item-qty">× {item.quantity}</p>
                </div>
                <span>
                  Rp {(item.unit_price * item.quantity).toLocaleString('id-ID')}
                </span>
              </div>
            ))}
          </div>

          <div className="summary-divider" />

          <div className="summary-total">
            <span>Total Estimasi</span>
            <span className="total-amount">
              Rp {totalPrice.toLocaleString('id-ID')}
            </span>
          </div>

          <div className="checkout-info-box">
            <p>⏱ Setelah order dibuat, Anda punya 15 menit untuk melakukan pembayaran sebelum order kedaluwarsa.</p>
          </div>
        </div>
      </div>
    </div>
  )
}