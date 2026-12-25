"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import Logo from "@/components/Logo";
import { ErrorNote, Spinner } from "@/components/Feedback";
import { login } from "@/lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await login(email.trim(), password);
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Anmeldung fehlgeschlagen");
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-sm flex-col justify-center px-5 py-12">
      <Logo className="text-[1.3rem]" />
      <h1 className="display mt-12 text-4xl">Consulting Accelerator</h1>
      <span className="lead-line mt-6" aria-hidden="true" />
      <form onSubmit={onSubmit} className="mt-8 flex flex-col gap-5">
        <div>
          <label htmlFor="email" className="label">E-Mail</label>
          <input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" className="field" />
        </div>
        <div>
          <label htmlFor="password" className="label">Passwort</label>
          <input id="password" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" className="field" />
        </div>
        <button type="submit" disabled={loading} className="btn-solid">
          {loading && <Spinner />} Anmelden
        </button>
        <ErrorNote message={error} />
      </form>
    </div>
  );
}
