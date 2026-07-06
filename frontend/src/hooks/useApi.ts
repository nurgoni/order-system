// ============================================================
// CUSTOM HOOKS
//
// Custom hooks adalah cara untuk mengekstrak logic yang reusable
// dari komponen. Hook ini mengelola:
// - State loading (isLoading)
// - State error (error)
// - State data (data)
// - Side effects (fetch data saat mount)
//
// Pattern ini disebut "Data Fetching Hook" - sangat umum di React modern.
// ============================================================

import { useState, useEffect, useCallback } from 'react'
import { productApi, orderApi } from '../services/api'
import type { Product, Order } from '../types'

// ============================================================
// useProducts: Fetch semua produk dari backend
// ============================================================

interface UseProductsReturn {
  products: Product[]
  isLoading: boolean
  error: string | null
  refetch: () => void
}

export function useProducts(): UseProductsReturn {
  const [products, setProducts] = useState<Product[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // useCallback: memoize fungsi supaya referensinya stabil
  // tanpa ini, fungsi ini akan dibuat ulang setiap render,
  // dan jika dimasukkan ke useEffect dependency array, akan infinite loop
  const fetchProducts = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      const data = await productApi.getAll()
      setProducts(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Gagal memuat produk')
    } finally {
      // finally: selalu jalan, baik sukses maupun error
      setIsLoading(false)
    }
  }, [])

  // useEffect: "side effect" - kode yang berjalan SETELAH render
  // Dependency array kosong [] berarti hanya jalan sekali saat komponen mount
  useEffect(() => {
    fetchProducts()
  }, [fetchProducts])

  return { products, isLoading, error, refetch: fetchProducts }
}

// ============================================================
// useOrder: Fetch satu order berdasarkan order number
// ============================================================

interface UseOrderReturn {
  order: Order | null
  isLoading: boolean
  error: string | null
  refetch: () => void
}

export function useOrder(orderNumber: string): UseOrderReturn {
  const [order, setOrder] = useState<Order | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchOrder = useCallback(async () => {
    if (!orderNumber) return
    setIsLoading(true)
    setError(null)
    try {
      const data = await orderApi.getByNumber(orderNumber)
      setOrder(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Order tidak ditemukan')
    } finally {
      setIsLoading(false)
    }
  }, [orderNumber])

  useEffect(() => {
    fetchOrder()
  }, [fetchOrder])

  return { order, isLoading, error, refetch: fetchOrder }
}
