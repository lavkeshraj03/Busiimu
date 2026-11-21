"use client";

import Link from "next/link";
import { useState } from "react";

const products = [
  {
    name: "CRM",
    icon: "◎",
    zone: "Sales",
    color: "violet",
    description:
      "Qualify leads and move opportunities forward with shared customer records.",
  },
  {
    name: "Sales",
    icon: "↗",
    zone: "Sales",
    color: "blue",
    description:
      "Turn a quotation into a confirmed order and track it through shipment.",
  },
  {
    name: "Inventory",
    icon: "▦",
    zone: "Operations",
    color: "lime",
    description:
      "Track stock by warehouse, reserve quantities, and record movements.",
  },
  {
    name: "Accounting",
    icon: "≋",
    zone: "Operations",
    color: "peach",
    description:
      "Post invoices, record payments, and reconcile the underlying entries.",
  },
  {
    name: "Documents",
    icon: "▤",
    zone: "Intelligence",
    color: "pink",
    description:
      "Search uploaded text and reopen the exact source lines behind a result.",
  },
  {
    name: "Business Analyst",
    icon: "✦",
    zone: "Intelligence",
    color: "teal",
    description:
      "Explore commercial activity with reports and try Gemini on synthetic data.",
  },
] as const;

const filters = ["All apps", "Sales", "Operations", "Intelligence"] as const;

function WorkspacePreview() {
  const heights = [44, 68, 54, 90, 63, 80, 100];
  return (
    <div
      className="home-visual"
      role="img"
      aria-label="Illustration of a Busiimu commercial activity report with example data"
    >
      <div className="home-window">
        <div className="home-window-top">
          <span className="home-preview-brand">
            <span className="home-brand-icon">B</span>Busiimu
          </span>
          <span>Example workspace</span>
        </div>
        <div className="home-preview-body">
          <aside className="home-preview-nav" aria-hidden="true">
            <span>◉</span>
            <span>▦</span>
            <span>↗</span>
            <span>▤</span>
            <span>✦</span>
          </aside>
          <div className="home-preview-content">
            <div className="home-preview-heading">
              <strong>Commercial activity</strong>
              <span>Last 7 days</span>
            </div>
            <div className="home-preview-numbers">
              <div>
                <span>Orders shipped</span>
                <strong>128</strong>
              </div>
              <div>
                <span>Invoices posted</span>
                <strong>104</strong>
              </div>
              <div>
                <span>Orders awaiting shipment</span>
                <strong>24</strong>
              </div>
            </div>
            <div className="home-preview-chart" aria-hidden="true">
              <div className="home-chart-legend">
                <span /> Shipments <span /> Invoices
              </div>
              <div className="home-bars">
                {heights.map((height, index) => (
                  <div key={index}>
                    <i style={{ height: `${height}%` }} />
                    <i
                      style={{
                        height: `${Math.max(18, height - 16 - (index % 3) * 5)}%`,
                      }}
                    />
                  </div>
                ))}
              </div>
              <div className="home-chart-days">
                {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(
                  (day) => (
                    <span key={day}>{day}</span>
                  ),
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
      <div className="home-preview-event" aria-hidden="true">
        <span>✓</span>
        <div>
          <strong>Shipment recorded</strong>
          <small>Sales order SO-1048</small>
        </div>
      </div>
    </div>
  );
}

export function MarketingHome() {
  const [filter, setFilter] = useState<(typeof filters)[number]>("All apps");
  const visible = products.filter(
    (product) => filter === "All apps" || product.zone === filter,
  );

  return (
    <div className="home-site">
      <a className="home-skip" href="#main-content">
        Skip to content
      </a>
      <div className="home-header-shell">
        <header className="home-wrap home-header">
          <Link className="home-brand" href="/" aria-label="Busiimu home">
            <span className="home-brand-icon" aria-hidden="true">
              B
            </span>
            Busiimu
          </Link>
          <nav aria-label="Main navigation">
            <a href="#apps">Apps</a>
            <a href="#workflow">How it works</a>
          </nav>
          <div className="home-header-actions">
            <Link className="home-sign-in" href="/login">
              Sign in
            </Link>
            <Link className="home-button home-button-primary" href="/register">
              Get started
            </Link>
          </div>
        </header>
      </div>
      <main id="main-content" className="home-main">
        <div className="home-masthead">
          <section className="home-wrap home-hero" aria-labelledby="hero-title">
            <div className="home-hero-copy">
              <p className="home-kicker">
                <span /> Connected business software
              </p>
              <h1 id="hero-title">
                Run your business.
                <br />
                <em>In sync.</em>
              </h1>
              <p>
                Keep customer relationships, orders, stock, and invoices
                connected. Give every team one place to work and see what
                happens next.
              </p>
              <div className="home-hero-actions">
                <Link
                  className="home-button home-button-primary"
                  href="/register"
                >
                  Create your workspace
                </Link>
                <a className="home-button home-button-outline" href="#apps">
                  Explore apps
                </a>
              </div>
            </div>
            <WorkspacePreview />
          </section>
        </div>

        <section id="apps" className="home-wrap home-apps">
          <div className="home-section-top">
            <div>
              <p className="home-kicker">Explore Busiimu</p>
              <h2>
                Apps for the work
                <br className="home-desktop-break" /> you do every day.
              </h2>
            </div>
            <p>
              Follow a customer from first conversation to payment, then find
              the records and documents behind the work.
            </p>
          </div>
          <div className="home-filters" aria-label="Filter apps">
            {filters.map((item) => (
              <button
                key={item}
                type="button"
                aria-pressed={filter === item}
                onClick={() => setFilter(item)}
              >
                {item}
              </button>
            ))}
          </div>
          <div className="home-app-grid">
            {visible.map((product) => (
              <article className="home-app-card" key={product.name}>
                <span
                  className={`home-app-icon home-color-${product.color}`}
                  aria-hidden="true"
                >
                  {product.icon}
                </span>
                <div>
                  <h3>{product.name}</h3>
                  <p>{product.description}</p>
                </div>
              </article>
            ))}
          </div>
        </section>

        <section id="workflow" className="home-workflow">
          <div className="home-wrap home-workflow-inner">
            <div>
              <p className="home-kicker">One connected workflow</p>
              <h2>From first conversation to paid invoice.</h2>
              <Link
                className="home-button home-button-primary"
                href="/organizations"
              >
                Open your workspace
              </Link>
            </div>
            <ol>
              <li>
                <span>01</span>
                <div>
                  <h3>Qualify the opportunity</h3>
                  <p>
                    Keep the customer and sales opportunity together in CRM.
                  </p>
                </div>
              </li>
              <li>
                <span>02</span>
                <div>
                  <h3>Confirm and ship the order</h3>
                  <p>
                    Issue a quote, confirm it, reserve stock, and record
                    shipment.
                  </p>
                </div>
              </li>
              <li>
                <span>03</span>
                <div>
                  <h3>Invoice and reconcile</h3>
                  <p>Post the invoice and record payment against the order.</p>
                </div>
              </li>
            </ol>
          </div>
        </section>
      </main>
      <footer className="home-wrap home-footer">
        <Link className="home-brand" href="/" aria-label="Busiimu home">
          <span className="home-brand-icon" aria-hidden="true">
            B
          </span>
          Busiimu
        </Link>
        <nav aria-label="Footer">
          <a href="#apps">Apps</a>
          <Link href="/login">Sign in</Link>
          <Link href="/register">Create account</Link>
        </nav>
      </footer>
    </div>
  );
}
