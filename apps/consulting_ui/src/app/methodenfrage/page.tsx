"use client";

import { useState } from "react";

import { ErrorNote, Spinner, Working } from "@/components/Feedback";
import Markdown from "@/components/Markdown";
import SourcesPanel from "@/components/SourcesPanel";
import { api, type QueryResponse } from "@/lib/api";

const SUGGESTED = [
  "Was unterscheidet funktionale von nicht-funktionalen Anforderungen?",
  "Wie läuft ein Änderungsantrag im Requirements Management ab?",
  "Was macht eine gute User Story aus?",
];

export default function QuestionPage() {
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answers, setAnswers] = useState<{ question: string; response: QueryResponse }[]>([]);

  async function ask(q: string) {
    setQuestion(q);
    setBusy(true);
    setError(null);
    try {
      const response = await api.query(q);
      setAnswers((list) => [{ question: q, response }, ...list]);
      setQuestion("");
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <div className="shell pb-24 pt-12 sm:pt-20">
      <h1 className="display max-w-4xl text-4xl sm:text-6xl">Was sagt die Methode?</h1>
      <span className="lead-line mt-8" aria-hidden="true" />
      <p className="mt-6 max-w-2xl text-lg leading-relaxed text-ink/80">
        Antworten aus den hinterlegten Handbüchern, unter anderem von IREB und IIBA (BABOK), mit Fundstellen. Steht etwas
        dort nicht, sagt die KI das.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(question.trim());
        }}
        className="mt-10 max-w-3xl"
      >
        <label htmlFor="question" className="label">Ihre Frage</label>
        <div className="flex flex-col gap-3 sm:flex-row">
          <input id="question" required pattern=".*\S.*" maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)} disabled={busy} className="field" />
          <button type="submit" disabled={busy} className="btn-solid">{busy && <Spinner />} Fragen</button>
        </div>
      </form>
      {answers.length === 0 && !busy && (
        <ul className="mt-8 max-w-3xl divide-y divide-ink/15 border-y border-ink/15">
          {SUGGESTED.map((q) => (
            <li key={q}>
              <button onClick={() => ask(q)} className="w-full py-4 text-left leading-relaxed underline decoration-ink/30 underline-offset-4 hover:decoration-data">{q}</button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-8 max-w-3xl">
        {busy && <Working text="Die KI sucht in den Handbüchern." />}
        <ErrorNote message={error} />
      </div>
      <div className="max-w-3xl">
        {answers.map(({ question: q, response }, i) => (
          <article key={answers.length - i} className="mt-12">
            <h2 className="heading mb-4">{q}</h2>
            <Markdown>{response.answer}</Markdown>
            <SourcesPanel sources={response.sources} />
          </article>
        ))}
      </div>
    </div>
  );
}
