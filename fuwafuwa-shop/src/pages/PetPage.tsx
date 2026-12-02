import React from 'react';
import { Link } from 'react-router-dom';
import { PetRoom } from '../components/Pet/PetRoom';
import { useLanguage } from '../i18n';
import './PetPage.css';

export const PetPage: React.FC = () => {
  const { t } = useLanguage();

  return (
    <div className="pet-page">
      <div className="pet-page__header">
        <h1 className="pet-page__title">{t.petRoom.title}</h1>
        <p className="pet-page__subtitle">{t.petRoom.subtitle}</p>
      </div>

      <div className="pet-page__stage">
        <PetRoom />
      </div>

      <div className="pet-page__actions">
        <Link to="/" className="fw-btn fw-btn--ghost pet-page__shop-link">
          {t.petRoom.browseShop}
        </Link>
      </div>
    </div>
  );
};
