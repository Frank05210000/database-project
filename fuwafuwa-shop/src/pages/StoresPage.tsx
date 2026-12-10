import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorMessage } from '../api/client';
import type { Store } from '../api/types';
import { listStores } from '../services/storeService';
import { useLanguage } from '../i18n';
import { Stars } from '../components/Common/Stars';

/** STS：商店一覽 */
const StoresPage: React.FC = () => {
  const { t, language } = useLanguage();
  const [stores, setStores] = useState<Store[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listStores()
      .then(setStores)
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="store-page">
      <h1>🏪 {t.store.title}</h1>
      {loading && <p>{t.product.loading}</p>}
      {error && <div className="fw-error">{error}</div>}
      <div className="store-list">
        {stores.map((s) => {
          const ratingText = s.avg_rating != null ? Number(s.avg_rating).toFixed(1) : '—';
          const reviewMeta =
            language === 'en'
              ? `${ratingText} (${s.review_count} ${t.store.reviewCount})`
              : `${ratingText}（${s.review_count} ${t.store.reviewCount}）`;
          return (
            <Link key={s.store_id} to={`/?store=${s.store_id}`} className="store-card">
              <h3>{s.name}</h3>
              <div>
                <Stars value={s.avg_rating} /> <span className="fw-muted">{reviewMeta}</span>
              </div>
              <div className="fw-muted">📍 {s.address}</div>
              <div className="fw-muted">☎ {s.phone}</div>
              <div className="fw-muted">
                {s.product_count} {t.store.productCount}
              </div>
              <div className="store-card__cta-wrap">
                <span className="fw-btn fw-btn--ghost store-card__cta">{t.store.viewStore} →</span>
              </div>
            </Link>
          );
        })}
      </div>
    </div>
  );
};

export default StoresPage;
