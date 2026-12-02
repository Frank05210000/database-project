import React, { useEffect, useRef, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import { useCart } from '../../hooks/useCart';
import { useLanguage } from '../../i18n';
import { LanguageSwitcher } from '../Common/LanguageSwitcher';
import './NavigationBar.css';

export const NavigationBar: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, hasRole, logout } = useAuth();
  const { itemCount } = useCart();
  const { t } = useLanguage();

  const isCustomer = !!user && hasRole('customer');
  const isStaff = !!user && hasRole('staff');
  const isAdmin = !!user && hasRole('admin');
  const showCart = !user || isCustomer;

  const [menuOpen, setMenuOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const accountRef = useRef<HTMLDivElement>(null);

  // 切換路由時自動關閉手機抽屜與帳號下拉選單
  useEffect(() => {
    setMenuOpen(false);
    setAccountOpen(false);
  }, [location.pathname, location.search]);

  // 點擊外部時關閉帳號下拉選單
  useEffect(() => {
    if (!accountOpen) return;
    const handlePointerDown = (e: MouseEvent) => {
      if (accountRef.current && !accountRef.current.contains(e.target as Node)) {
        setAccountOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    return () => document.removeEventListener('mousedown', handlePointerDown);
  }, [accountOpen]);

  // 按 Escape 時關閉帳號選單與手機抽屜
  useEffect(() => {
    if (!accountOpen && !menuOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setAccountOpen(false);
        setMenuOpen(false);
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [accountOpen, menuOpen]);

  const handleLogout = () => {
    setAccountOpen(false);
    setMenuOpen(false);
    logout();
    navigate('/');
  };

  const cartAriaLabel = itemCount > 0 ? `${t.nav.cart} (${itemCount})` : t.nav.cart;
  const hasDropdownLinks = isCustomer || isStaff || isAdmin;

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `navigation-bar__nav-link${isActive ? ' is-active' : ''}`;

  const drawerLinkClass = ({ isActive }: { isActive: boolean }) =>
    `navigation-bar__drawer-link${isActive ? ' is-active' : ''}`;

  return (
    <header className="navigation-bar">
      <nav className="navigation-bar__main" aria-label={t.nav.title}>
        {/* 左側：Logo 與主要導覽連結 */}
        <div className="navigation-bar__brand-group">
          <Link to="/" className="navigation-bar__logo-link" aria-label={t.nav.home}>
            <img src="/images/fuwa_title.webp" alt="FUWA FUWA Shop" className="navigation-bar__logo" />
          </Link>

          <div className="navigation-bar__primary-links">
            <NavLink to="/" end className={navLinkClass}>
              {t.nav.shop}
            </NavLink>
            <NavLink to="/pet" className={navLinkClass}>
              {t.nav.petRoom}
            </NavLink>
            <NavLink to="/stores" className={navLinkClass}>
              {t.nav.stores}
            </NavLink>
            {isCustomer && (
              <NavLink to="/my-orders" className={navLinkClass}>
                {t.nav.myOrders}
              </NavLink>
            )}
          </div>
        </div>

        {/* 右側（桌面版）：語言切換、帳號、購物車 */}
        <div className="navigation-bar__actions">
          <LanguageSwitcher />

          {user ? (
            <div className="navigation-bar__account" ref={accountRef}>
              <button
                type="button"
                className="navigation-bar__account-btn"
                aria-expanded={accountOpen}
                aria-haspopup="menu"
                aria-label={t.nav.accountMenu}
                onClick={() => setAccountOpen((prev) => !prev)}
              >
                <span className="navigation-bar__account-name">👤 {user.name}</span>
                <span className="navigation-bar__caret" aria-hidden="true">
                  ▾
                </span>
              </button>

              {accountOpen && (
                <div className="navigation-bar__dropdown" role="menu">
                  {isCustomer && (
                    <Link
                      to="/my-orders"
                      role="menuitem"
                      className="navigation-bar__dropdown-item"
                      onClick={() => setAccountOpen(false)}
                    >
                      {t.nav.myOrders}
                    </Link>
                  )}
                  {isStaff && (
                    <Link
                      to="/staff"
                      role="menuitem"
                      className="navigation-bar__dropdown-item"
                      onClick={() => setAccountOpen(false)}
                    >
                      {t.nav.staffPortal}
                    </Link>
                  )}
                  {isAdmin && (
                    <Link
                      to="/admin"
                      role="menuitem"
                      className="navigation-bar__dropdown-item"
                      onClick={() => setAccountOpen(false)}
                    >
                      {t.nav.adminPortal}
                    </Link>
                  )}
                  {hasDropdownLinks && <div className="navigation-bar__dropdown-divider" role="separator" />}
                  <button
                    type="button"
                    role="menuitem"
                    className="navigation-bar__dropdown-item navigation-bar__dropdown-item--danger"
                    onClick={handleLogout}
                  >
                    {t.nav.logout}
                  </button>
                </div>
              )}
            </div>
          ) : (
            <Link to="/login" className="navigation-bar__login-btn">
              {t.nav.login}
            </Link>
          )}

          {showCart && (
            <Link
              to="/cart"
              className="navigation-bar__cart-btn"
              aria-label={cartAriaLabel}
              title={t.nav.cart}
            >
              <img src="/images/shopping-cart-icon.webp" alt="" aria-hidden="true" />
              {itemCount > 0 && <span className="navigation-bar__badge">{itemCount}</span>}
            </Link>
          )}
        </div>

        {/* 右側（手機版）：購物車與漢堡選單 */}
        <div className="navigation-bar__mobile-controls">
          {showCart && (
            <Link
              to="/cart"
              className="navigation-bar__cart-btn"
              aria-label={cartAriaLabel}
              title={t.nav.cart}
            >
              <img src="/images/shopping-cart-icon.webp" alt="" aria-hidden="true" />
              {itemCount > 0 && <span className="navigation-bar__badge">{itemCount}</span>}
            </Link>
          )}
          <button
            type="button"
            className="navigation-bar__toggle-btn"
            onClick={() => setMenuOpen((prev) => !prev)}
            aria-label={t.nav.menuToggle}
            aria-expanded={menuOpen}
          >
            {menuOpen ? '✕' : '☰'}
          </button>
        </div>
      </nav>

      {/* 手機版抽屜選單 */}
      {menuOpen && (
        <div className="navigation-bar__mobile-drawer">
          <div className="navigation-bar__mobile-links">
            <NavLink to="/" end className={drawerLinkClass}>
              {t.nav.shop}
            </NavLink>
            <NavLink to="/pet" className={drawerLinkClass}>
              {t.nav.petRoom}
            </NavLink>
            <NavLink to="/stores" className={drawerLinkClass}>
              {t.nav.stores}
            </NavLink>
            {isCustomer && (
              <NavLink to="/my-orders" className={drawerLinkClass}>
                {t.nav.myOrders}
              </NavLink>
            )}
          </div>

          <div className="navigation-bar__mobile-account">
            {user ? (
              <>
                <div className="navigation-bar__mobile-user">👤 {user.name}</div>
                {isStaff && (
                  <Link to="/staff" className="navigation-bar__drawer-link">
                    {t.nav.staffPortal}
                  </Link>
                )}
                {isAdmin && (
                  <Link to="/admin" className="navigation-bar__drawer-link">
                    {t.nav.adminPortal}
                  </Link>
                )}
                <button
                  type="button"
                  className="navigation-bar__drawer-link navigation-bar__drawer-link--danger"
                  onClick={handleLogout}
                >
                  {t.nav.logout}
                </button>
              </>
            ) : (
              <Link to="/login" className="navigation-bar__drawer-link navigation-bar__drawer-link--primary">
                {t.nav.login}
              </Link>
            )}
          </div>

          <div className="navigation-bar__mobile-lang">
            <LanguageSwitcher />
          </div>
        </div>
      )}
    </header>
  );
};
