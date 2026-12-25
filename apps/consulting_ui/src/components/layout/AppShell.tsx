"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import Logo from "@/components/Logo";
import { AUTH_ENABLED, getAuth, logout } from "@/lib/auth";

const NAV = [
  { href: "/", label: "Vorhaben" },
  { href: "/methodenfrage", label: "Methodenfrage" },
  { href: "/vorgehen", label: "Vorgehen" },
];

function Header() {
  // trailingSlash: true makes /vorgehen -> /vorgehen/
  const pathname = usePathname().replace(/(.)\/$/, "$1");
  const router = useRouter();
  return (
    <header className="border-b border-ink/10 print:hidden">
      <div className="shell flex flex-wrap items-center justify-between gap-x-8 gap-y-3 py-4">
        <Link href="/" aria-label="Bridging Data, Startseite">
          <Logo className="text-[1.1rem]" />
        </Link>
        <nav aria-label="Hauptmenü" className="-mx-2 flex flex-wrap items-center gap-x-1 font-display text-sm font-semibold sm:gap-x-4">
          {NAV.map(({ href, label }) => {
            const active = pathname === href || (href === "/" && pathname === "/vorhaben");
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={`px-2 py-3 underline-offset-8 hover:underline ${active ? "text-data underline decoration-2" : ""}`}
              >
                {label}
              </Link>
            );
          })}
          {AUTH_ENABLED && (
            <button
              onClick={() => {
                logout();
                router.replace("/login");
              }}
              className="px-2 py-3 text-ink/70 hover:text-ink"
            >
              Abmelden
            </button>
          )}
        </nav>
      </div>
    </header>
  );
}

// Auth is enforced only in a deployed build (Cognito configured). Locally it runs without auth.
// The mount gate keeps server-prerender and first client render identical (both null) so there's
// no hydration mismatch; the real auth decision happens after mount (localStorage is client-only).
export default function AppShell({ children }: { children: React.ReactNode }) {
  const isLogin = usePathname()?.startsWith("/login");
  const router = useRouter();
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- client-only mount gate
    setMounted(true);
  }, []);

  useEffect(() => {
    if (mounted && AUTH_ENABLED && !isLogin && !getAuth()) router.replace("/login");
  }, [mounted, isLogin, router]);

  if (isLogin) return <main>{children}</main>;
  // Render nothing until mounted + a valid token exists (otherwise we're redirecting).
  if (AUTH_ENABLED && (!mounted || !getAuth())) return null;

  return (
    <div className="flex min-h-screen flex-col">
      <Header />
      <main className="flex-1">{children}</main>
      <footer className="border-t border-ink/10 print:hidden">
        <p className="shell py-6 text-sm text-ink/70">
          Vorzeigeprojekt. Alle Texte der KI sind Entwürfe. Bitte nur erfundene Fälle eingeben, keine Firmen- oder
          Kundendaten.
        </p>
      </footer>
    </div>
  );
}
