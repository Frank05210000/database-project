import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import type { Product, Store } from '../../api/types';
import { errorMessage, formatDateTime } from '../../api/client';
import { CATEGORIES, Category } from '../../types';
import { useLanguage } from '../../i18n';
import { listProducts, ProductSort } from '../../services/productService';
import { getStore, listStores } from '../../services/storeService';
import { readFavorites } from '../../utils/favorites';
import { Stars } from '../Common/Stars';
import { ProductCard } from './ProductCard';
import './ShopGrid.css';

interface ShopGridProps {
  onProductClick?: (product: Product) => void;
  /** 標題列下方的額外內容（例如優惠橫幅） */
  banner?: React.ReactNode;
}

type CategoryFilter = 'all' | Category | 'favorites';
const FILTERS: CategoryFilter[] = ['all', ...CATEGORIES, 'favorites'];

/** 商品列表：關鍵字搜尋（US-01）、分類、商店、排序全部交給後端 GET /api/products */
export const ShopGrid: React.FC<ShopGridProps> = ({ onProductClick, banner }) => {
  const { t, language } = useLanguage();
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const storeId = params.get('store') ?? '';
  const sort = (params.get('sort') as ProductSort) || 'newest';
  const selectedCategory = (params.get('category') as CategoryFilter) || 'all';

  const [keyword, setKeyword] = useState(q);
  const [products, setProducts] = useState<Product[]>([]);
  const [stores, setStores] = useState<Store[]>([]);
  const [activeStore, setActiveStore] = useState<Store | null>(null);
  const [reviewsOpen, setReviewsOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => setKeyword(q), [q]);

  useEffect(() => {
    listStores().then(setStores).catch(() => setStores([]));
  }, []);

  // 當 URL 有 store 篩選時載入該商店資訊與評價；失敗時靜默不顯示卡片
  useEffect(() => {
    setReviewsOpen(false);
    const id = Number(storeId);
    if (!storeId || !Number.isInteger(id) || id <= 0) {
      setActiveStore(null);
      return;
    }
    let cancelled = false;
    setActiveStore(null);
    getStore(id)
      .then((s) => {
        if (!cancelled) setActiveStore(s);
      })
      .catch(() => {
        if (!cancelled) setActiveStore(null);
      });
    return () => {
      cancelled = true;
    };
  }, [storeId]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listProducts({
      q: q || undefined,
      category: selectedCategory !== 'all' && selectedCategory !== 'favorites' ? selectedCategory : undefined,
      store_id: storeId ? Number(storeId) : undefined,
      sort,
    })
      .then((list) => {
        if (cancelled) return;
        setProducts(selectedCategory === 'favorites' ? list.filter((p) => readFavorites().includes(p.product_id)) : list);
      })
      .catch((e) => !cancelled && setError(errorMessage(e)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [q, storeId, sort, selectedCategory]);

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value && !(key === 'category' && value === 'all') && !(key === 'sort' && value === 'newest')) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };

  const storeReviews = activeStore?.reviews ?? [];
  const storeReviewTotal = activeStore ? activeStore.reviews?.length ?? activeStore.review_count : 0;
  const storeRatingText =
    activeStore?.avg_rating != null ? Number(activeStore.avg_rating).toFixed(1) : '—';
  const reviewsToggleLabel =
    language === 'en'
      ? `${t.store.reviews} (${storeReviewTotal}) ${reviewsOpen ? '▴' : '▾'}`
      : `${t.store.reviews}（${storeReviewTotal}）${reviewsOpen ? '▴' : '▾'}`;

  return (
    <section className="shop-grid">
      <div className="shop-grid__header">
        <h1 className="shop-grid__title">{t.shop.heading}</h1>
        {!loading && !error && (
          <span className="fw-muted shop-grid__count">
            {products.length} {t.shop.resultCount}
          </span>
        )}
      </div>

      {banner}

      {activeStore && (
        <div className="shop-grid__store-card">
          <div className="shop-grid__store-top">
            <div className="shop-grid__store-title-group">
              <h2 className="shop-grid__store-name">🏪 {activeStore.name}</h2>
              <div className="shop-grid__store-rating">
                <Stars value={activeStore.avg_rating} />
                <strong>{storeRatingText}</strong>
                <span className="fw-muted">
                  ({activeStore.review_count} {t.store.reviewCount})
                </span>
              </div>
            </div>
            <button
              type="button"
              className="shop-grid__store-clear"
              onClick={() => setParam('store', '')}
            >
              ✕ {t.store.showAllStores}
            </button>
          </div>

          <div className="shop-grid__store-meta">
            <span>📍 {activeStore.address}</span>
            <span>☎ {activeStore.phone}</span>
          </div>

          <div className="shop-grid__store-reviews-wrap">
            <button
              type="button"
              className="shop-grid__reviews-toggle"
              aria-expanded={reviewsOpen}
              onClick={() => setReviewsOpen((prev) => !prev)}
            >
              {reviewsToggleLabel}
            </button>

            {reviewsOpen && (
              <div className="shop-grid__reviews-panel">
                {storeReviews.length === 0 ? (
                  <p className="fw-muted">{t.store.noReviews}</p>
                ) : (
                  <ul className="shop-grid__reviews-list">
                    {storeReviews.map((r) => (
                      <li key={r.order_id} className="shop-grid__review-item">
                        <div className="shop-grid__review-head">
                          <strong>{r.customer_name}</strong>
                          <Stars value={r.rating} />
                          <span className="fw-muted">{formatDateTime(r.reviewed_at)}</span>
                        </div>
                        {r.comment && <p className="shop-grid__review-comment">{r.comment}</p>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="shop-grid__filters" role="group" aria-label={t.shop.heading}>
        {FILTERS.map((category) => {
          const active = selectedCategory === category;
          return (
            <button
              key={category}
              type="button"
              aria-pressed={active}
              className={`shop-grid__filter-chip${active ? ' shop-grid__filter-chip--active' : ''}`}
              onClick={() => setParam('category', category)}
            >
              <img
                src={`/images/${t.product.categories[category]}`}
                alt=""
                aria-hidden="true"
                className="shop-grid__filter-icon"
              />
              <span className="shop-grid__filter-label">{t.product.categoryDescriptions[category]}</span>
            </button>
          );
        })}
      </div>

      <div className="fw-toolbar shop-grid__toolbar">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setParam('q', keyword.trim());
          }}
        >
          <input
            className="fw-input"
            type="search"
            placeholder={t.shop.searchPlaceholder}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
          <button className="fw-btn" type="submit">
            🔍 {t.shop.search}
          </button>
        </form>
        <div className="shop-grid__selects">
          <select className="fw-select" value={storeId} onChange={(e) => setParam('store', e.target.value)}>
            <option value="">{t.shop.allStores}</option>
            {stores.map((s) => (
              <option key={s.store_id} value={s.store_id}>
                {s.name}
              </option>
            ))}
          </select>
          <select className="fw-select" value={sort} onChange={(e) => setParam('sort', e.target.value)}>
            <option value="newest">{t.shop.sortNewest}</option>
            <option value="price_asc">{t.shop.sortPriceAsc}</option>
            <option value="price_desc">{t.shop.sortPriceDesc}</option>
          </select>
        </div>
      </div>

      {error && <div className="fw-error">{t.shop.loadFailed}：{error}</div>}

      <div className="shop-grid__products">
        {loading ? (
          <div className="shop-grid__empty">
            <p>{t.product.loading}</p>
          </div>
        ) : products.length > 0 ? (
          products.map((product) => (
            <ProductCard key={product.product_id} product={product} onClick={onProductClick} />
          ))
        ) : (
          <div className="shop-grid__empty">
            <p>{t.product.categoryDescriptions[selectedCategory] ?? ''}</p>
            <p>{t.shop.empty}</p>
          </div>
        )}
      </div>
    </section>
  );
};
