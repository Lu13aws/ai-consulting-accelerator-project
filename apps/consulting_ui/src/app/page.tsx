"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorNote, Spinner, Working } from "@/components/Feedback";
import { api, type CaseKind, type CaseStatus, type CaseSummary } from "@/lib/api";
import { EXAMPLES } from "@/lib/examples";

const KINDS: Record<CaseKind, { name: string; text: string; request: string; context: string; contextHint: string }> = {
  change_request: {
    name: "Change Request",
    text: "Ein bestehendes System soll sich ändern.",
    request: "Was soll sich ändern, und warum?",
    context: "Wie sieht das System heute aus?",
    contextHint: "Ein paar Sätze genügen: Bestandteile, Schnittstellen, wer damit arbeitet. Ohne diese Angaben wäre die Wirkungsanalyse geraten.",
  },
  new_project: {
    name: "Neues Projekt",
    text: "Es gibt ein Problem, aber noch keine Lösung.",
    request: "Worum geht es?",
    context: "Was steht schon fest? (freiwillig)",
    contextHint: "Zum Beispiel vorhandene Systeme, Termine, Budget oder Vorgaben.",
  },
};

const STATUS: Record<CaseStatus, string> = {
  clarify: "In Klärung",
  backlog: "Backlog in Prüfung",
  approved: "Freigegeben",
};

export default function HomePage() {
  const router = useRouter();
  const [kind, setKind] = useState<CaseKind>("change_request");
  const [title, setTitle] = useState("");
  const [request, setRequest] = useState("");
  const [context, setContext] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cases, setCases] = useState<CaseSummary[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);

  useEffect(() => {
    api.listCases().then(setCases, (e: Error) => setListError(e.message));
  }, []);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await api.createCase({ kind, title, request, context });
      router.push(`/vorhaben?id=${created.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  function useExample() {
    const example = EXAMPLES[kind];
    setTitle(example.title);
    setRequest(example.request);
    setContext(example.context);
  }

  const text = KINDS[kind];
  return (
    <div className="shell pb-24 pt-12 sm:pt-20">
      <h1 className="display max-w-4xl text-4xl sm:text-6xl">Aus einer Anfrage wird ein geprüftes Backlog.</h1>
      <span className="lead-line mt-8" aria-hidden="true" />
      <p className="mt-6 max-w-2xl text-lg leading-relaxed text-ink/80">
        Die KI klärt, was betroffen ist und was noch fehlt, und schreibt die Stories. Sie geben Umfang und Backlog frei.
        Erst dann entstehen Tickets.
      </p>

      <div className="mt-14 grid items-start gap-x-16 gap-y-16 lg:grid-cols-[1.7fr_1fr]">
        <form onSubmit={start} className="flex flex-col gap-7">
          <fieldset disabled={busy}>
            <legend className="heading mb-4">Was liegt vor?</legend>
            <div className="grid gap-3 sm:grid-cols-2">
              {(Object.keys(KINDS) as CaseKind[]).map((k) => (
                <label
                  key={k}
                  className={`cursor-pointer border p-5 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-3 has-[:focus-visible]:outline-data ${
                    kind === k ? "border-ink bg-ink text-white" : "border-ink/30 hover:border-ink"
                  }`}
                >
                  <input type="radio" name="kind" checked={kind === k} onChange={() => setKind(k)} className="sr-only" />
                  <span className="font-display text-lg font-semibold">{KINDS[k].name}</span>
                  <span className={`mt-1 block leading-relaxed ${kind === k ? "text-white/85" : "text-ink/75"}`}>{KINDS[k].text}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div>
            <label htmlFor="title" className="label">Titel</label>
            <input id="title" required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} disabled={busy} className="field" />
          </div>
          <div>
            <label htmlFor="request" className="label">{text.request}</label>
            <textarea id="request" required maxLength={20000} rows={7} value={request} onChange={(e) => setRequest(e.target.value)} disabled={busy} className="field" />
          </div>
          <div>
            <label htmlFor="context" className="label">{text.context}</label>
            <textarea id="context" required={kind === "change_request"} maxLength={20000} rows={5} value={context} onChange={(e) => setContext(e.target.value)} disabled={busy} aria-describedby="context-hint" className="field" />
            <p id="context-hint" className="hint">{text.contextHint}</p>
          </div>
          <div className="flex flex-wrap gap-3">
            <button type="submit" disabled={busy} className="btn-solid">
              {busy && <Spinner />} Klärung starten
            </button>
            <button type="button" onClick={useExample} disabled={busy} className="btn-quiet">
              Beispiel einsetzen
            </button>
          </div>
          {busy && <Working text="Die KI analysiert die Anfrage und sammelt offene Fragen. Das dauert bis zu einer Minute." />}
          <ErrorNote message={error} />
        </form>

        <section>
          <h2 className="heading">Bisherige Vorhaben</h2>
          <div className="mt-4 border-t border-ink/15">
            <ErrorNote message={listError} />
            {cases?.length === 0 && <p className="py-4 leading-relaxed text-ink/75">Noch keine. Mit dem Beispiel sehen Sie den ganzen Ablauf in wenigen Minuten.</p>}
            <ul className="divide-y divide-ink/15 border-b border-ink/15">
              {cases?.map((c) => (
                <li key={c.id}>
                  <Link href={`/vorhaben?id=${c.id}`} className="group block py-4">
                    <span className="font-semibold decoration-data decoration-2 underline-offset-4 group-hover:underline">{c.title}</span>
                    <span className="mt-1 block text-sm text-ink/75">
                      {KINDS[c.kind].name}, {STATUS[c.status]}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>
    </div>
  );
}
