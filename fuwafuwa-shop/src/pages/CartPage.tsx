import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { BasketVisualizer } from '../components/Cart/BasketVisualizer';
import { AmountBreakdown, amountsFromQuote } from '../components/Cart/AmountBreakdown';
import { useLanguage } from '../i18n';
import { useCart } from '../hooks';
import { useAuth } from '../contexts/AuthContext';
import { errorMessage, formatMoney } from '../api/client';
import { imageFallback, productImage } from '../utils/product';
import './CartPage.css';

export const CartPage: React.FC = () => {
  const navigate = useNavigate();
  const { t, language } = useLanguage();
  const { user, loading: authLoading } = useAuth();
  const { cart, enabled, loading, updateQuantity, removeItem } = useCart();
  const [lineErrors, setLineErrors] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState<number | null>(null);

  const run = async (productId: number, fn: () => Promise<void>) => {
    setBusy(productId);
    setLineErrors((e) => ({ ...e, [productId]: '' }));
    try {
      await fn();
    } catch (err) {
      // 例如 409 BR-06：數量超過庫存
      setLineErrors((e) => ({ ...e, [productId]: errorMessage(err) }));
    } finally {
      setBusy(null);
    }
  };

  const header = (
    <div className="cart-page__header">
      <h1 className="cart-page__title">{t.cart.title}</h1>
      <Link to="/" className="cart-page__continue-link">
        ← {t.cart.continueShopping}
      </Link>
    </div>
  );

  if (!authLoading && (!user || !enabled)) {
    return (
      <div className="cart-page">
        {header}
        <div className="cart-page__empty">
          <p>{user ? t.cart.customerOnly : t.cart.loginFirst}</p>
          {!user && (
            <button
              type="button"
              className="fw-btn"
              onClick={() => navigate('/login', { state: { from: '/cart' } })}
            >
              {t.nav.login}
            </button>
          )}
        </div>
      </div>
    );
  }

  const items = cart?.items ?? [];
  const lineInfo = new Map((cart?.quote.lines ?? []).map((l) => [l.product_id, l]));
  const totalLabel = cart ? formatMoney(cart.quote.total) : '';
  const checkoutLabel =
    language === 'en'
      ? `${t.cart.proceedToCheckout} (${totalLabel})`
      : `${t.cart.proceedToCheckout}（${totalLabel}）`;

  return (
    <div className="cart-page">
      {header}

      {items.length === 0 ? (
        <div className="cart-page__empty">
          <p>{loading ? t.product.loading : t.cart.empty}</p>
          <img src="/images/dog.webp" alt="" aria-hidden="true" className="cart-page__empty-icon" />
          <div>
            <Link to="/" className="fw-btn cart-page__empty-btn">
              {t.cart.continueShopping}
            </Link>
          </div>
        </div>
      ) : (
        <>
          <div className="cart-page__layout">
            <div className="cart-page__items">
              {items.map((item) => {
                const p = item.product;
                const line = lineInfo.get(p.product_id);
                const isBusy = busy === p.product_id;
                return (
                  <React.Fragment key={p.product_id}>
                    <article className="cart-page__item">
                      <Link to={`/product/${p.product_id}`} className="cart-page__item-thumb">
                        <img
                          src={productImage(p)}
                          alt={p.name}
                          className="cart-page__item-image"
                          onError={imageFallback(p.category)}
                        />
                      </Link>

                      <div className="cart-page__item-info">
                        <h2 className="cart-page__item-name">
                          <Link to={`/product/${p.product_id}`}>{p.name}</Link>
                        </h2>
                        <p className="fw-muted cart-page__item-meta">
                          {p.store_name}・{t.product.stock} {p.stock}
                        </p>
                        <p className="cart-page__item-price">{formatMoney(p.price)}</p>
                        {line && line.event_discount > 0 && (
                          <p className="cart-page__item-discount">
                            <span className="fw-event-badge">{line.event_code}</span> {line.event_description}{' '}
                            <strong>− {formatMoney(line.event_discount)}</strong>
                          </p>
                        )}
                      </div>

                      <div className="cart-page__item-controls">
                        <div className="cart-page__item-total">{formatMoney(item.line_subtotal)}</div>

                        <div className="cart-page__item-actions">
                          <div className="cart-page__item-quantity">
                            <button
                              type="button"
                              aria-label="-"
                              onClick={() => run(p.product_id, () => updateQuantity(p.product_id, item.quantity - 1))}
                              disabled={item.quantity <= 1 || isBusy}
                            >
                              −
                            </button>
                            <span>{item.quantity}</span>
                            <button
                              type="button"
                              aria-label="+"
                              onClick={() => run(p.product_id, () => updateQuantity(p.product_id, item.quantity + 1))}
                              disabled={isBusy}
                            >
                              +
                            </button>
                          </div>

                          <button
                            type="button"
                            className="cart-page__item-remove"
                            onClick={() => run(p.product_id, () => removeItem(p.product_id))}
                            disabled={isBusy}
                          >
                            ✕ {t.cart.remove}
                          </button>
                        </div>
                      </div>
                    </article>
                    {lineErrors[p.product_id] && <div className="fw-error">{lineErrors[p.product_id]}</div>}
                  </React.Fragment>
                );
              })}
            </div>

            {cart && (
              <aside className="cart-page__summary-col">
                <div className="cart-page__summary">
                  <h2 className="cart-page__summary-title">{t.cart.summaryTitle}</h2>
                  <AmountBreakdown amounts={amountsFromQuote(cart.quote)} taxRate={cart.quote.tax_rate} />
                  <button
                    type="button"
                    className="fw-btn cart-page__checkout-btn"
                    onClick={() => navigate('/order')}
                  >
                    {checkoutLabel}
                  </button>
                  <Link to="/" className="cart-page__summary-continue">
                    {t.cart.continueShopping}
                  </Link>
                </div>
              </aside>
            )}
          </div>

          <div className="cart-page__visualizer">
            <BasketVisualizer cartItems={items} />
          </div>
        </>
      )}
    </div>
  );
};
