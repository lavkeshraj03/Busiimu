import type { Metadata } from "next";
import { MarketingHome } from "@/components/marketing/home";
import "./home.css";

export const metadata: Metadata = {
  title: "Busiimu · Connected business software",
  description:
    "Connect customers, sales, stock, invoices, and documents in one workspace.",
};

export default function Home() {
  return <MarketingHome />;
}
