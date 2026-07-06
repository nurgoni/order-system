// ============================================================
// TYPES - Cerminan dari Pydantic schemas di backend
// Setiap type di sini harus match dengan schema response backend
// ============================================================

// Mirror dari ProductResponse schema backend
export interface Product {
  id: number
  name: string
  price: number
  stock: number
  available_stock: number
}

// Mirror dari OrderItemCreate schema backend
export interface CartItem {
  product_id: number
  quantity: number
  // Data tambahan untuk display di UI (tidak dikirim ke backend)
  product_name: string
  unit_price: number
}

// Mirror dari OrderItemCreate untuk request body
export interface OrderItemCreate {
  product_id: number
  quantity: number
}

// Mirror dari OrderCreate schema backend
export interface OrderCreate {
  customer_email: string
  items: OrderItemCreate[]
}

// Mirror dari OrderItemResponse schema backend
export interface OrderItem {
  product_id: number
  product_name: string
  unit_price: number
  quantity: number
  subtotal: number
}

// Mirror dari OrderStatus enum backend
export type OrderStatus =
  | 'pending'
  | 'paid'
  | 'shipped'
  | 'delivered'
  | 'cancelled'
  | 'expired'

// Mirror dari OrderResponse schema backend
export interface Order {
  order_number: string
  customer_email: string
  status: OrderStatus
  total_amount: number
  items: OrderItem[]
  created_at: string
  payment_deadline: string
  paid_at: string | null
  shipped_at: string | null
  delivered_at: string | null
  cancelled_at: string | null
}

// Type untuk error response dari FastAPI
export interface ApiError {
  detail: string
}
