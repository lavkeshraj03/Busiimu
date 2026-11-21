import type { Metadata } from "next";
import "./globals.css";
import { headers } from "next/headers";
export const metadata: Metadata = {
  title: "Busiimu · Business workspace",
  description:
    "Manage your organizations, business records, and documents in Busiimu.",
};
export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  await headers();
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
