import type { Metadata } from "next";
import { Exo_2, Montserrat } from "next/font/google";
import "./globals.css";

import AppShell from "@/components/layout/AppShell";

// Variable fonts, downloaded at build time and served from our own domain, no request to Google.
const montserrat = Montserrat({ subsets: ["latin"], variable: "--font-montserrat" });
const exo = Exo_2({ subsets: ["latin"], variable: "--font-exo" });

export const metadata: Metadata = {
  title: "Consulting Accelerator | bridging data",
  description: "Vom Change Request oder neuen Projekt zum geprüften Backlog, mit zwei Freigaben durch einen Menschen.",
  robots: { index: false },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="de" className={`${montserrat.variable} ${exo.variable}`}>
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
