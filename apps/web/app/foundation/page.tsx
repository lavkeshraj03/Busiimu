import Link from "next/link";
import { ServiceStatus } from "@/components/service-status";
export default function Home() {
  return (
    <main>
      <header>
        <Link className="brand" href="/" aria-label="Busiimu home">
          <span className="mark">b.</span>busiimu
        </Link>
        <span className="environment">LOCAL FOUNDATION</span>
      </header>
      <section className="intro">
        <p className="eyebrow">BUILDING BUSIIMU / PHASE 01</p>
        <h1>
          A solid foundation.
          <br />
          <span>A business of possibilities.</span>
        </h1>
        <p className="description">
          The development foundation for your modular business operating system.
          Check the platform connection below before building what comes next.
        </p>
      </section>
      <section className="workspace" aria-label="Platform foundation">
        <div className="connection">
          <div className="section-label">01 / CONNECTION</div>
          <h2>Platform readiness</h2>
          <p>
            A live check of the API, database migration and cache connection.
          </p>
          <ServiceStatus />
        </div>
        <div className="scope">
          <div className="section-label">02 / THIS MILESTONE</div>
          <h2>The essentials, in place.</h2>
          <ul>
            <li>
              <span>Web application</span>
              <small>Next.js + TypeScript</small>
            </li>
            <li>
              <span>Platform API</span>
              <small>FastAPI + Python</small>
            </li>
            <li>
              <span>Data foundation</span>
              <small>PostgreSQL + Redis</small>
            </li>
            <li>
              <span>Reproducible development</span>
              <small>Docker Compose + CI</small>
            </li>
          </ul>
          <p className="scope-note">
            Authentication, organizations and business modules arrive in later
            phases.
          </p>
        </div>
      </section>
      <footer>
        <span>BUSIIMU</span>
        <p>Foundation milestone · Development use</p>
        <span>v0.1.0-dev</span>
      </footer>
    </main>
  );
}
