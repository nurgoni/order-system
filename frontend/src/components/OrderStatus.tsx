// ============================================================
// ORDER STATUS COMPONENT
//
// Komponen visual untuk menampilkan status order sebagai timeline.
// Mendemonstrasikan conditional rendering berdasarkan data dari backend.
// ============================================================

import { Check, Clock, Package, Truck, XCircle, AlertCircle } from 'lucide-react'
import type { Order, OrderStatus } from '../types'

interface OrderStatusBadgeProps {
  status: OrderStatus
}

// Map status → label Indonesia + warna CSS class
const STATUS_CONFIG: Record<
  OrderStatus,
  { label: string; className: string; icon: React.ReactNode }
> = {
  pending: {
    label: 'Menunggu Pembayaran',
    className: 'status-pending',
    icon: <Clock size={14} />,
  },
  paid: {
    label: 'Sudah Dibayar',
    className: 'status-paid',
    icon: <Check size={14} />,
  },
  shipped: {
    label: 'Dalam Pengiriman',
    className: 'status-shipped',
    icon: <Truck size={14} />,
  },
  delivered: {
    label: 'Terkirim',
    className: 'status-delivered',
    icon: <Package size={14} />,
  },
  cancelled: {
    label: 'Dibatalkan',
    className: 'status-cancelled',
    icon: <XCircle size={14} />,
  },
  expired: {
    label: 'Kedaluwarsa',
    className: 'status-expired',
    icon: <AlertCircle size={14} />,
  },
}

export function OrderStatusBadge({ status }: OrderStatusBadgeProps) {
  const config = STATUS_CONFIG[status]
  return (
    <span className={`status-badge ${config.className}`}>
      {config.icon}
      {config.label}
    </span>
  )
}

// ============================================================
// ORDER TIMELINE: visualisasi perjalanan order
// ============================================================

const TIMELINE_STEPS: { status: OrderStatus; label: string; icon: React.ReactNode }[] = [
  { status: 'pending', label: 'Order Dibuat', icon: <Clock size={16} /> },
  { status: 'paid', label: 'Pembayaran', icon: <Check size={16} /> },
  { status: 'shipped', label: 'Pengiriman', icon: <Truck size={16} /> },
  { status: 'delivered', label: 'Terkirim', icon: <Package size={16} /> },
]

const STATUS_ORDER: OrderStatus[] = ['pending', 'paid', 'shipped', 'delivered']

interface OrderTimelineProps {
  order: Order
}

export function OrderTimeline({ order }: OrderTimelineProps) {
  const isTerminalBad = order.status === 'cancelled' || order.status === 'expired'

  if (isTerminalBad) {
    return (
      <div className="timeline-cancelled">
        <XCircle size={20} />
        <span>
          Order {order.status === 'cancelled' ? 'dibatalkan' : 'kedaluwarsa'}
        </span>
      </div>
    )
  }

  const currentIndex = STATUS_ORDER.indexOf(order.status)

  return (
    <div className="timeline">
      {TIMELINE_STEPS.map((step, index) => {
        const isCompleted = index <= currentIndex
        const isCurrent = index === currentIndex

        return (
          <div key={step.status} className="timeline-step">
            <div
              className={`timeline-dot ${
                isCompleted
                  ? isCurrent
                    ? 'timeline-dot--current'
                    : 'timeline-dot--done'
                  : 'timeline-dot--future'
              }`}
            >
              {step.icon}
            </div>
            <span
              className={`timeline-label ${
                isCompleted ? 'timeline-label--active' : 'timeline-label--inactive'
              }`}
            >
              {step.label}
            </span>
            {/* Connector line antar step */}
            {index < TIMELINE_STEPS.length - 1 && (
              <div
                className={`timeline-connector ${
                  index < currentIndex ? 'timeline-connector--done' : ''
                }`}
              />
            )}
          </div>
        )
      })}
    </div>
  )
}