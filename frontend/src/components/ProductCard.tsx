// ============================================================
// PRODUCT CARD COMPONENT
//
// Komponen "presentational" - tugasnya hanya menampilkan data
// dan memanggil callback yang diterima dari parent via props.
//
// Perbedaan presentational vs container component:
// - Presentational: tidak fetch data, tidak punya business logic
// - Container: fetch data, manage state, koordinasi komponen lain
// ============================================================

import { ShoppingCart, Package } from 'lucide-react'
import type { Product } from '../types'
import { useCart } from '../contexts/CartContext'

interface ProductCardProps {
  product: Product
}

export function ProductCard({ product }: ProductCardProps) {
  const { addItem, items } = useCart()

  // Cek apakah produk sudah ada di cart dan berapa jumlahnya
  const cartItem = items.find((item) => item.product_id === product.id)
  const cartQuantity = cartItem?.quantity ?? 0

  // Stok yang tersisa untuk ditambahkan (stok tersedia - yg sudah di cart)
  // Ini mencegah user menambah lebih dari stok yang ada
  const remainingStock = product.available_stock - cartQuantity

  const isOutOfStock = product.available_stock === 0
  const isMaxedOut = remainingStock <= 0 && !isOutOfStock

  return (
    <div className={`product-card ${isOutOfStock ? 'out-of-stock' : ''}`}>
      {/* Product icon placeholder */}
      <div className="product-icon">
        <Package size={32} />
      </div>

      <div className="product-info">
        <h3 className="product-name">{product.name}</h3>

        {/* Stock indicator */}
        <div className="stock-info">
          {isOutOfStock ? (
            <span className="stock-badge empty">Stok Habis</span>
          ) : product.available_stock <= 5 ? (
            <span className="stock-badge low">Sisa {product.available_stock}</span>
          ) : (
            <span className="stock-badge ok">Tersedia {product.available_stock}</span>
          )}
        </div>

        <div className="product-footer">
          <span className="product-price">
            Rp {product.price.toLocaleString('id-ID')}
          </span>

          {/* Cart quantity indicator */}
          {cartQuantity > 0 && (
            <span className="in-cart-badge">{cartQuantity} di keranjang</span>
          )}

          <button
            className="add-to-cart-btn"
            onClick={() => addItem(product)}
            disabled={isOutOfStock || isMaxedOut}
          >
            <ShoppingCart size={16} />
            {isOutOfStock
              ? 'Stok Habis'
              : isMaxedOut
              ? 'Stok Penuh'
              : 'Tambah'}
          </button>
        </div>
      </div>
    </div>
  )
}