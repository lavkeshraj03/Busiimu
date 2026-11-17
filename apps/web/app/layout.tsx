import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "Busiimu · Platform foundation",
  description:
    "Busiimu local development foundation and live service readiness.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
