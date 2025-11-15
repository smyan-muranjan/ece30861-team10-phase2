import { ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import './Layout.css'

interface LayoutProps {
  children: ReactNode
}

export default function Layout({ children }: LayoutProps) {
  const location = useLocation()

  const isActive = (path: string) => location.pathname === path

  return (
    <div className="layout">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      
      <header className="header" role="banner">
        <div className="header-container">
          <h1 className="header-title">
            <Link to="/" aria-label="Trustworthy Model Registry - Home">
              Model Registry
            </Link>
          </h1>
          <nav className="nav" role="navigation" aria-label="Main navigation">
            <ul className="nav-list">
              <li>
                <Link
                  to="/"
                  className={`nav-link ${isActive('/') ? 'active' : ''}`}
                  aria-current={isActive('/') ? 'page' : undefined}
                >
                  Dashboard
                </Link>
              </li>
              <li>
                <Link
                  to="/artifacts"
                  className={`nav-link ${isActive('/artifacts') ? 'active' : ''}`}
                  aria-current={isActive('/artifacts') ? 'page' : undefined}
                >
                  Artifacts
                </Link>
              </li>
              <li>
                <Link
                  to="/upload"
                  className={`nav-link ${isActive('/upload') ? 'active' : ''}`}
                  aria-current={isActive('/upload') ? 'page' : undefined}
                >
                  Upload
                </Link>
              </li>
              <li>
                <Link
                  to="/search"
                  className={`nav-link ${isActive('/search') ? 'active' : ''}`}
                  aria-current={isActive('/search') ? 'page' : undefined}
                >
                  Search
                </Link>
              </li>
              <li>
                <Link
                  to="/health"
                  className={`nav-link ${isActive('/health') ? 'active' : ''}`}
                  aria-current={isActive('/health') ? 'page' : undefined}
                >
                  Health
                </Link>
              </li>
            </ul>
          </nav>
        </div>
      </header>

      <main id="main-content" className="main-content" role="main">
        {children}
      </main>

      <footer className="footer" role="contentinfo">
        <div className="footer-container">
          <p>ECE 461 - Trustworthy Model Registry</p>
          <p className="footer-version">Version 3.4.3</p>
        </div>
      </footer>
    </div>
  )
}


