"use client";
import Link from "next/link";
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="platform">
      <section className="page-heading">
        <h1>Temporarily unavailable.</h1>
        <p>We could not load your account. Try again in a moment.</p>
        <button onClick={reset}>Try again</button>
        <Link href="/login">Return to sign in</Link>
      </section>
    </main>
  );
}
