// ============================================================
// CART CONTEXT
//
// Konsep: React Context adalah cara untuk share state ke banyak
// komponen tanpa harus "prop drilling" (passing props berlapis-lapis).
//
// Analogi: Context seperti "variabel global" yang bisa diakses
// oleh komponen manapun di dalam tree, tapi lebih terstruktur.
//
// Kenapa cart ada di Context, bukan di komponen?
// - Navbar perlu tahu jumlah item (untuk badge)
// - ProductList perlu bisa tambah item
// - CartPage perlu tampilkan & edit item
// - CheckoutPage perlu baca item untuk submit
// Kalau tidak pakai Context, kita harus pass cart lewat props ke semua komponen ini.
// ============================================================

import { createContext, useContext, useReducer, type ReactNode } from 'react'
import type { CartItem, Product } from '../types'

// ============================================================
// STATE SHAPE
// Definisikan bentuk state cart
// ============================================================

interface CartState {
  items: CartItem[]
}

// ============================================================
// ACTIONS
//
// Konsep: "Action" dalam pattern Reducer adalah objek yang
// mendeskripsikan APA yang terjadi, bukan BAGAIMANA mengubah state.
//
// Pattern ini disebut "Flux" / "Redux pattern":
// UI → dispatch(action) → reducer(state, action) → new state → UI update
// ============================================================

type CartAction =
  | { type: 'ADD_ITEM'; product: Product }
  | { type: 'REMOVE_ITEM'; productId: number }
  | { type: 'UPDATE_QUANTITY'; productId: number; quantity: number }
  | { type: 'CLEAR_CART' }

// ============================================================
// REDUCER
//
// Reducer = fungsi PURE yang menerima state lama + action,
// lalu return state baru. TIDAK BOLEH mutate state langsung.
//
// Kenapa harus immutable?
// React mendeteksi perubahan dengan membandingkan referensi objek.
// Kalau kita mutate state langsung (state.items.push(...)),
// React tidak tahu bahwa state berubah dan tidak akan re-render.
// ============================================================

function cartReducer(state: CartState, action: CartAction): CartState {
  switch (action.type) {
    case 'ADD_ITEM': {
      const existingIndex = state.items.findIndex(
        (item) => item.product_id === action.product.id
      )

      if (existingIndex >= 0) {
        // Produk sudah ada di cart → tambah quantity
        // Spread operator [...array] membuat array BARU (immutable)
        const updatedItems = [...state.items]
        updatedItems[existingIndex] = {
          ...updatedItems[existingIndex],
          quantity: updatedItems[existingIndex].quantity + 1,
        }
        return { ...state, items: updatedItems }
      }

      // Produk belum ada → tambah item baru
      return {
        ...state,
        items: [
          ...state.items,
          {
            product_id: action.product.id,
            quantity: 1,
            product_name: action.product.name,
            unit_price: action.product.price,
          },
        ],
      }
    }

    case 'REMOVE_ITEM':
      return {
        ...state,
        items: state.items.filter((item) => item.product_id !== action.productId),
      }

    case 'UPDATE_QUANTITY': {
      if (action.quantity <= 0) {
        // Quantity 0 atau negatif = hapus item
        return {
          ...state,
          items: state.items.filter((item) => item.product_id !== action.productId),
        }
      }
      return {
        ...state,
        items: state.items.map((item) =>
          item.product_id === action.productId
            ? { ...item, quantity: action.quantity }
            : item
        ),
      }
    }

    case 'CLEAR_CART':
      return { ...state, items: [] }

    default:
      return state
  }
}

// ============================================================
// CONTEXT
//
// createContext membuat "channel" yang bisa diakses oleh semua
// komponen yang ada di dalam Provider-nya.
// ============================================================

interface CartContextValue {
  items: CartItem[]
  totalItems: number
  totalPrice: number
  addItem: (product: Product) => void
  removeItem: (productId: number) => void
  updateQuantity: (productId: number, quantity: number) => void
  clearCart: () => void
}

const CartContext = createContext<CartContextValue | null>(null)

// ============================================================
// PROVIDER
//
// Provider adalah komponen yang "menyediakan" nilai context
// ke semua komponen di dalamnya.
// Letakkan Provider di root app supaya semua komponen bisa akses.
// ============================================================

export function CartProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(cartReducer, { items: [] })

  // Derived values: dihitung dari state, bukan disimpan terpisah
  // Ini mencegah state yang tidak sinkron
  const totalItems = state.items.reduce((sum, item) => sum + item.quantity, 0)
  const totalPrice = state.items.reduce(
    (sum, item) => sum + item.unit_price * item.quantity,
    0
  )

  const value: CartContextValue = {
    items: state.items,
    totalItems,
    totalPrice,
    addItem: (product) => dispatch({ type: 'ADD_ITEM', product }),
    removeItem: (productId) => dispatch({ type: 'REMOVE_ITEM', productId }),
    updateQuantity: (productId, quantity) =>
      dispatch({ type: 'UPDATE_QUANTITY', productId, quantity }),
    clearCart: () => dispatch({ type: 'CLEAR_CART' }),
  }

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>
}

// ============================================================
// CUSTOM HOOK
//
// Custom hook = fungsi yang menggunakan hook React lain.
// Naming convention: selalu mulai dengan "use".
//
// Kenapa buat custom hook daripada pakai useContext langsung?
// 1. Encapsulation: komponen tidak perlu tahu bahwa kita pakai Context
// 2. Error handling: bisa throw error jika dipakai di luar Provider
// 3. Readability: `useCart()` lebih ekspresif dari `useContext(CartContext)`
// ============================================================

export function useCart(): CartContextValue {
  const context = useContext(CartContext)
  if (!context) {
    throw new Error('useCart harus digunakan di dalam CartProvider')
  }
  return context
}
