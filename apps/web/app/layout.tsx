import type { Metadata } from "next";
import "./globals.css";
import { headers } from "next/headers";
export const metadata: Metadata = {
  title: "Busiimu · Your organizations",
  description: "Your organizations, people and account in one place.",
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
