// ============================================================
// ORDER DETAIL PAGE
//
// Halaman ini ditampilkan setelah order berhasil dibuat.
// Data order diambil dari backend berdasarkan order_number di URL.
//
// Konsep penting di halaman ini:
// 1. useParams: ambil parameter dari URL (/orders/:orderNumber)
// 2. Countdown timer untuk payment deadline
// 3. Polling: refresh data order setiap beberapa detik
// ============================================================

import { useState, useEffect, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { RefreshCw, Copy, CheckCheck, AlertCircle } from 'lucide-react'
import { orderApi } from '../services/api'
import { OrderStatusBadge, OrderTimeline } from '../components/OrderStatus'
import type { Order } from '../types'

// Helper: format tanggal ke bahasa Indonesia
function formatDate(dateStr: string | null): string {
  if (!dateStr) return '—'
  return new Date(dateStr).toLocaleString('id-ID', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

// ============================================================
// COUNTDOWN TIMER HOOK
// Custom hook untuk hitung mundur ke payment deadline
// ============================================================

function useCountdown(deadline: string | null) {
  const [timeLeft, setTimeLeft] = useState<string>('')
  const [isExpired, setIsExpired] = useState(false)

  useEffect(() => {
    if (!deadline) return

    const tick = () => {
      const now = new Date().getTime()
      const target = new Date(deadline).getTime()
      const diff = target - now

      if (diff <= 0) {
        setTimeLeft('00:00')
        setIsExpired(true)
        return
      }

      const minutes = Math.floor(diff / 60000)
      const seconds = Math.floor((diff % 60000) / 1000)
      setTimeLeft(`${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`)
    }

    tick()
    // setInterval: jalankan tick() setiap 1 detik
    const interval = setInterval(tick, 1000)

    // Cleanup: hapus interval saat komponen unmount untuk mencegah memory leak
    return () => clearInterval(interval)
  }, [deadline])

  return { timeLeft, isExpired }
}

// ============================================================
// MAIN COMPONENT
// ============================================================

export function OrderDetailPage() {
  // useParams: ambil :orderNumber dari URL path
  const { orderNumber } = useParams<{ orderNumber: string }>()
  const navigate = useNavigate()

  const [order, setOrder] = useState<Order | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)

  const { timeLeft, isExpired } = useCountdown(
    order?.status === 'pending' ? order.payment_deadline : null
  )

  const fetchOrder = useCallback(async () => {
    if (!orderNumber) return
    try {
      const data = await orderApi.getByNumber(orderNumber)
      setOrder(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Gagal memuat order')
    } finally {
      setIsLoading(false)
    }
  }, [orderNumber])

  useEffect(() => {
    fetchOrder()
  }, [fetchOrder])

  // ============================================================
  // POLLING: refresh data order secara berkala
  //
  // Kenapa polling? Karena status order bisa berubah dari backend
  // (misal: webhook payment masuk → status jadi PAID).
  // Frontend perlu tahu perubahan ini tanpa user harus refresh manual.
  //
  // Alternatif yang lebih efisien: WebSocket atau Server-Sent Events,
  // tapi polling lebih sederhana untuk implementasi awal.
  // ============================================================
  useEffect(() => {
    if (!order) return

    // Hanya poll kalau status masih "in progress" (bukan terminal state)
    const shouldPoll = ['pending', 'paid', 'shipped'].includes(order.status)
    if (!shouldPoll) return

    const interval = setInterval(fetchOrder, 10000) // poll setiap 10 detik
    return () => clearInterval(interval)
  }, [order, fetchOrder])

  // Copy order number ke clipboard
  const copyOrderNumber = () => {
    if (!orderNumber) return
    navigator.clipboard.writeText(orderNumber)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const handleCancel = async () => {
    if (!orderNumber || !confirm('Yakin ingin membatalkan order ini?')) return
    setIsCancelling(true)
    try {
      const updatedOrder = await orderApi.cancel(orderNumber, 'Dibatalkan oleh customer')
      setOrder(updatedOrder)
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Gagal membatalkan order')
    } finally {
      setIsCancelling(false)
    }
  }

  if (isLoading) {
    return (
      <div className="page">
        <div className="loading-state">
          <RefreshCw size={32} className="spin" />
          <p>Memuat detail order...</p>
        </div>
      </div>
    )
  }

  if (error || !order) {
    return (
      <div className="page">
        <div className="error-state">
          <AlertCircle size={32} />
          <p>{error || 'Order tidak ditemukan'}</p>
          <button className="btn btn-secondary" onClick={() => navigate('/')}>
            Kembali ke Beranda
          </button>
        </div>
      </div>
    )
  }

  const canCancel = ['pending', 'paid'].includes(order.status)

  return (
    <div className="page">
      {/* ============================================================
          HEADER
      ============================================================ */}
      <div className="order-header">
        <div>
          <p className="order-label">Nomor Order</p>
          <div className="order-number-row">
            <code className="order-number">{order.order_number}</code>
            <button className="copy-btn" onClick={copyOrderNumber}>
              {copied ? <CheckCheck size={16} /> : <Copy size={16} />}
            </button>
          </div>
          <p className="order-email">{order.customer_email}</p>
        </div>

        <OrderStatusBadge status={order.status} />
      </div>

      {/* ============================================================
          PAYMENT COUNTDOWN - hanya tampil kalau status PENDING
      ============================================================ */}
      {order.status === 'pending' && (
        <div className={`countdown-box ${isExpired ? 'countdown-expired' : ''}`}>
          {isExpired ? (
            <p>⏰ Waktu pembayaran habis. Order akan segera expired.</p>
          ) : (
            <>
              <p>Selesaikan pembayaran dalam</p>
              <span className="countdown-timer">{timeLeft}</span>
            </>
          )}
        </div>
      )}

      {/* ============================================================
          TIMELINE
      ============================================================ */}
      <div className="order-section">
        <OrderTimeline order={order} />
      </div>

      {/* ============================================================
          ORDER ITEMS - Data ini datang dari backend (snapshot harga)
          Bukan dari CartContext. Ini penting: kalau harga produk
          berubah setelah order dibuat, harga di sini tetap sama.
      ============================================================ */}
      <div className="order-section">
        <h2>Item Pesanan</h2>
        <div className="order-items">
          {order.items.map((item) => (
            <div key={item.product_id} className="order-item">
              <div>
                <p className="order-item-name">{item.product_name}</p>
                <p className="order-item-meta">
                  Rp {item.unit_price.toLocaleString('id-ID')} × {item.quantity}
                </p>
              </div>
              <span className="order-item-subtotal">
                Rp {item.subtotal.toLocaleString('id-ID')}
              </span>
            </div>
          ))}

          <div className="order-total-row">
            <span>Total</span>
            <span className="order-total-amount">
              Rp {order.total_amount.toLocaleString('id-ID')}
            </span>
          </div>
        </div>
      </div>

      {/* ============================================================
          TIMESTAMPS - Audit trail dari backend
      ============================================================ */}
      <div className="order-section">
        <h2>Riwayat</h2>
        <div className="timestamps">
          <div className="timestamp-row">
            <span>Order Dibuat</span>
            <span>{formatDate(order.created_at)}</span>
          </div>
          {order.paid_at && (
            <div className="timestamp-row">
              <span>Dibayar</span>
              <span>{formatDate(order.paid_at)}</span>
            </div>
          )}
          {order.shipped_at && (
            <div className="timestamp-row">
              <span>Dikirim</span>
              <span>{formatDate(order.shipped_at)}</span>
            </div>
          )}
          {order.delivered_at && (
            <div className="timestamp-row">
              <span>Diterima</span>
              <span>{formatDate(order.delivered_at)}</span>
            </div>
          )}
          {order.cancelled_at && (
            <div className="timestamp-row cancelled">
              <span>Dibatalkan</span>
              <span>{formatDate(order.cancelled_at)}</span>
            </div>
          )}
        </div>
      </div>

      {/* ============================================================
          ACTIONS
      ============================================================ */}
      <div className="order-actions">
        <button className="btn btn-secondary" onClick={() => navigate('/')}>
          Belanja Lagi
        </button>

        {canCancel && (
          <button
            className="btn btn-danger"
            onClick={handleCancel}
            disabled={isCancelling}
          >
            {isCancelling ? 'Membatalkan...' : 'Batalkan Order'}
          </button>
        )}
      </div>
    </div>
  )
}