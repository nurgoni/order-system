// ============================================================
// PRODUCT LIST PAGE
//
// Ini adalah "container component" - tugasnya:
// 1. Fetch data dari backend via custom hook
// 2. Kelola loading & error state
// 3. Render child components dengan data yang sudah di-fetch
//
// Pola ini memisahkan "business logic" dari "presentation":
// - useProducts() = logic (fetch, loading, error)
// - ProductCard = presentation (tampilkan satu produk)
// ============================================================

import { Search, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { ProductCard } from '../components/ProductCard'
import { useProducts } from '../hooks/useApi'

export function ProductListPage() {
  const { products, isLoading, error, refetch } = useProducts()
  const [searchQuery, setSearchQuery] = useState('')

  // Filter produk di FRONTEND berdasarkan search query
  // Ini berbeda dengan search yang dikirim ke backend (lihat penjelasan sebelumnya).
  // Untuk katalog kecil (<100 produk), filter di frontend lebih cepat.
  // Untuk katalog besar, harusnya search dikirim ke backend.
  const filteredProducts = products.filter((p) =>
    p.name.toLowerCase().includes(searchQuery.toLowerCase())
  )

  // ============================================================
  // LOADING STATE
  // Saat fetch sedang berjalan, tampilkan skeleton atau spinner
  // ============================================================
  if (isLoading) {
    return (
      <div className="page">
        <div className="page-header">
          <h1>Katalog Produk</h1>
        </div>
        <div className="skeleton-grid">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="skeleton-card" />
          ))}
        </div>
      </div>
    )
  }

  // ============================================================
  // ERROR STATE
  // Kalau fetch gagal, tampilkan pesan error + opsi retry
  // ============================================================
  if (error) {
    return (
      <div className="page">
        <div className="error-state">
          <p className="error-message">{error}</p>
          <button className="btn btn-secondary" onClick={refetch}>
            <RefreshCw size={16} /> Coba Lagi
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Katalog Produk</h1>
          <p className="page-subtitle">{products.length} produk tersedia</p>
        </div>

        {/* Search bar - filter di frontend, bukan kirim ke backend */}
        <div className="search-bar">
          <Search size={18} className="search-icon" />
          <input
            type="text"
            placeholder="Cari produk..."
            value={searchQuery}
            // Setiap keystroke → update state → component re-render → filteredProducts dihitung ulang
            onChange={(e) => setSearchQuery(e.target.value)}
            className="search-input"
          />
        </div>
      </div>

      {/* Empty search result */}
      {filteredProducts.length === 0 ? (
        <div className="empty-state">
          <p>Tidak ada produk yang cocok dengan "{searchQuery}"</p>
        </div>
      ) : (
        // Map array → JSX elements. Setiap item HARUS punya key unik
        // key membantu React mengidentifikasi elemen mana yang berubah saat re-render
        <div className="product-grid">
          {filteredProducts.map((product) => (
            <ProductCard key={product.id} product={product} />
          ))}
        </div>
      )}
    </div>
  )
}