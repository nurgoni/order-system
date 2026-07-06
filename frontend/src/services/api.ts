// ============================================================
// API SERVICE LAYER
//
// Konsep: "Service Layer" di frontend adalah file yang bertanggung
// jawab untuk SEMUA komunikasi dengan backend API.
//
// Kenapa dipisah dari komponen?
// - Single Responsibility: komponen hanya urus UI, service urus HTTP
// - Reusability: banyak komponen bisa pakai fungsi yang sama
// - Testability: mudah di-mock saat testing
// - Maintainability: kalau URL berubah, cukup ganti di satu tempat
// ============================================================

import axios from 'axios'
import type { Product, Order, OrderCreate } from '../types'

// Axios instance dengan base config
// Semua request akan pakai config ini sebagai default
const api = axios.create({
  baseURL: '/api',   // Vite proxy akan forward ke http://localhost:8000
  headers: {
    'Content-Type': 'application/json',
  },
})

// ============================================================
// INTERCEPTORS
//
// Interceptor = "middleware" untuk request/response axios.
// Berjalan secara otomatis SEBELUM request dikirim atau
// SETELAH response diterima.
// ============================================================

// Response interceptor: tangkap error secara global
api.interceptors.response.use(
  (response) => response,  // kalau sukses, langsung return
  (error) => {
    // Axios menyimpan response error di error.response
    const message = error.response?.data?.detail || 'Terjadi kesalahan'
    return Promise.reject(new Error(message))
  }
)

// ============================================================
// PRODUCT API
// ============================================================

export const productApi = {
  // GET /products - ambil semua produk
  getAll: async (): Promise<Product[]> => {
    const response = await api.get<Product[]>('/products')
    return response.data
  },

  // GET /products/:id - ambil satu produk
  getById: async (id: number): Promise<Product> => {
    const response = await api.get<Product>(`/products/${id}`)
    return response.data
  },
}

// ============================================================
// ORDER API
// ============================================================

export const orderApi = {
  // POST /orders - buat order baru
  // idempotencyKey: UUID unik per "sesi checkout" untuk mencegah
  // double submit (user klik 2x, atau request timeout lalu retry)
  create: async (data: OrderCreate, idempotencyKey: string): Promise<Order> => {
    const response = await api.post<Order>('/orders', data, {
      headers: {
        'Idempotency-Key': idempotencyKey,
      },
    })
    return response.data
  },

  // GET /orders/:orderNumber - ambil detail order
  getByNumber: async (orderNumber: string): Promise<Order> => {
    const response = await api.get<Order>(`/orders/${orderNumber}`)
    return response.data
  },

  // POST /orders/:orderNumber/cancel - batalkan order
  cancel: async (orderNumber: string, reason: string): Promise<Order> => {
    const response = await api.post<Order>(
      `/orders/${orderNumber}/cancel`,
      null,
      { params: { reason } }
    )
    return response.data
  },
}
