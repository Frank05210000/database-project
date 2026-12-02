import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { ReactionPreview } from '../components/Pet/ReactionPreview';
import { useLanguage } from '../i18n';
import { useAuth } from '../contexts/AuthContext';
import { useCart } from '../hooks';
import { ApiError, errorMessage, formatMoney } from '../api/client';
import type { Product } from '../api/types';
import { getProduct } from '../services/productService';
import { readFavorites, toggleFavorite } from '../utils/favorites';
import { eventBadge, imageFallback, productImage, reactionFor } from '../utils/product';
import './ProductDetail.css';

export const ProductDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const { t, language } = useLanguage();
  const { user, hasRole } = useAuth();
  const { addToCart } = useCart();

  const [product, setProduct] = useState<Product | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [quantity, setQuantity] = useState(1);
  const [adding, setAdding] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [isFavorited, setIsFavorited] = useState(false);

  useEffect(() => {
    const pid = Number(id);
    if (!Number.isInteger(pid)) {
      setLoading(false);
      setLoadError(t.product.notFound);
      return;
    }
    setLoading(true);
    setLoadError(null);
    setMessage(null);
    setQuantity(1);
    getProduct(pid)
      .then((p) => {
        setProduct(p);
        setIsFavorited(readFavorites().includes(p.product_id));
      })
      .catch((e) => {
        setProduct(null);
        setLoadError(e instanceof ApiError && e.status === 404 ? t.product.notFound : errorMessage(e));
      })
      .finally(() => setLoading(false));
    window.scrollTo(0, 0);
  }, [id]);

  if (loading) {
    return (
      <div className="product-detail">
        <div className="product-detail__loading">{t.product.loading}</div>
      </div>
    );
  }

  if (!product) {
    return (
      <div className="product-detail">
        <button type="button" className="product-detail__back-btn" onClick={() => navigate('/')}>
          {t.product.back}
        </button>
        <div className="fw-error">{loadError ?? t.product.notFound}</div>
      </div>
    );
  }

  const outOfStock = product.stock <= 0;
  const maxQty = Math.max(product.stock, 0);
  const badge = eventBadge(product.event_discount, language);
  const categoryLabel =
    t.product.categoryDescriptions[product.category as keyof typeof t.product.categoryDescriptions] ??
    product.category;
  const setQty = (n: number) => setQuantity(Math.max(1, Math.min(maxQty || 1, Math.floor(n) || 1)));

  const submitAdd = async (goToCartAfter: boolean) => {
    if (outOfStock) return;
    if (!user) {
      navigate('/login', { state: { from: location.pathname } });
      return;
    }
    if (!hasRole('customer')) {
      setMessage({ ok: false, text: t.cart.customerOnly });
      return;
    }
    setAdding(true);
    setMessage(null);
    try {
      await addToCart(product.product_id, quantity);
      if (goToCartAfter) {
        navigate('/cart');
        return;
      }
      setMessage({ ok: true, text: `${product.name} × ${quantity} ${t.messages.addedToCart}` });
    } catch (e) {
      setMessage({ ok: false, text: errorMessage(e) || t.messages.addToCartFailed });
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="product-detail">
      <button type="button" className="product-detail__back-btn" onClick={() => navigate(-1)}>
        {t.product.back}
      </button>

      {/* 主要資訊區：桌面兩欄（左圖右文），手機上下堆疊 */}
      <div className="product-detail__main">
        <div className="product-detail__media">
          <div className="product-detail__image-container">
            <img
              src={productImage(product)}
              alt={product.name}
              className="product-detail__image"
              onError={imageFallback(product.category)}
            />
          </div>
        </div>

        <div className="product-detail__buy-panel">
          {categoryLabel && <span className="product-detail__category-badge">{categoryLabel}</span>}

          <h1 className="product-detail__title">{product.name}</h1>

          <p className="product-detail__store">
            {t.product.store}：
            <Link to={`/stores/${product.store_id}`} className="product-detail__store-link">
              {product.store_name}
            </Link>
          </p>

          <p className="product-detail__price">{formatMoney(product.price)}</p>

          {product.event_discount && (
            <div className="product-detail__event">
              {badge && <span className="fw-event-badge">{badge}</span>}
              <span>
                {t.product.eventDiscount}：{product.event_discount.description}（{product.event_discount.start_date} ~{' '}
                {product.event_discount.end_date}）
              </span>
            </div>
          )}

          <div className={`product-detail__stock${outOfStock ? ' product-detail__stock--out' : ''}`}>
            {t.product.stock}：{outOfStock ? t.product.outOfStock : `${product.stock}${t.product.pieces}`}
          </div>

          {!outOfStock && (
            <div className="product-detail__qty-row">
              <span className="product-detail__qty-label">{t.product.quantity}</span>
              <div className="fw-qty">
                <button
                  type="button"
                  onClick={() => setQty(quantity - 1)}
                  disabled={quantity <= 1 || adding}
                  aria-label="-"
                >
                  −
                </button>
                <input
                  type="number"
                  min={1}
                  max={maxQty}
                  value={quantity}
                  onChange={(e) => setQty(Number(e.target.value))}
                  aria-label={t.product.quantity}
                />
                <button
                  type="button"
                  onClick={() => setQty(quantity + 1)}
                  disabled={quantity >= maxQty || adding}
                  aria-label="+"
                >
                  +
                </button>
              </div>
            </div>
          )}

          <div className="product-detail__actions">
            <button
              type="button"
              className="fw-btn product-detail__action-primary"
              onClick={() => submitAdd(false)}
              disabled={outOfStock || adding}
            >
              {outOfStock ? t.product.outOfStock : t.product.addToCart}
            </button>

            <button
              type="button"
              className="fw-btn fw-btn--ghost product-detail__action-secondary"
              onClick={() => submitAdd(true)}
              disabled={outOfStock || adding}
            >
              {outOfStock ? t.product.outOfStock : t.product.buyNow}
            </button>

            <button
              type="button"
              className={`product-detail__favorite-btn${isFavorited ? ' is-favorited' : ''}`}
              aria-pressed={isFavorited}
              onClick={() => setIsFavorited(toggleFavorite(product.product_id))}
            >
              {isFavorited ? `♥ ${t.product.favorited}` : `♡ ${t.product.favorite}`}
            </button>
          </div>

          {message && (
            <div className={`${message.ok ? 'fw-success' : 'fw-error'} product-detail__feedback`}>
              <span>{message.text}</span>
              {message.ok && (
                <Link to="/cart" className="product-detail__goto-cart">
                  {t.product.goToCart}
                </Link>
              )}
            </div>
          )}
        </div>
      </div>

      {/* 商品說明 */}
      <section className="product-detail__section">
        <h2 className="product-detail__section-title">{t.product.description}</h2>
        <p className="product-detail__description-text">{product.description}</p>
      </section>

      {/* 寵物反應預覽（精簡顯示在說明下方） */}
      <div className="product-detail__reaction">
        <ReactionPreview reactionType={reactionFor(product.category)} />
      </div>

      {/* 買了這個商品的人也買了 */}
      {product.also_bought && product.also_bought.length > 0 && (
        <section className="product-detail__section">
          <h2 className="product-detail__section-title">{t.product.alsoBought}</h2>
          <div className="fw-also-bought">
            {product.also_bought.map((p) => (
              <Link
                key={p.product_id}
                to={`/product/${p.product_id}`}
                className="fw-mini-card product-detail__mini-card"
              >
                <img src={productImage(p)} alt={p.name} onError={imageFallback(p.category)} />
                <div className="product-detail__mini-name">{p.name}</div>
                <div className="product-detail__mini-price">{formatMoney(p.price)}</div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};
