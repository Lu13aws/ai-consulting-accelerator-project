"use client";

import { useState } from "react";

import { ErrorNote, Spinner, Working } from "@/components/Feedback";
import Markdown from "@/components/Markdown";
import { api } from "@/lib/api";
import { Record, Section, StepLayout, type StepProps } from "./Layout";

export default function ClarifyStep({ item, onChange }: StepProps) {
  const [answers, setAnswers] = useState("");
  const [busy, setBusy] = useState<"answer" | "approve" | null>(null);
  const [error, setError] = useState<{ at: "answer" | "approve"; message: string } | null>(null);

  async function run(at: "answer" | "approve") {
    setBusy(at);
    setError(null);
    try {
      onChange(await (at === "answer" ? api.answer(item, answers) : api.approveScope(item)));
      setAnswers("");
    } catch (e) {
      setError({ at, message: (e as Error).message });
    }
    setBusy(null);
  }

  return (
    <StepLayout
      decision={
        <>
          <h2 className="font-display text-2xl font-semibold tracking-tight">Freigabe 1: Stimmt der Umfang?</h2>
          <p className="leading-relaxed text-white/90">
            Prüfen Sie vor allem, was dazugehört und was nicht. Fehlt etwas, schreiben Sie es ins Antwortfeld. Nach der
            Freigabe entstehen daraus die Stories.
          </p>
          <button onClick={() => run("approve")} disabled={busy !== null || answers.trim() !== ""} className="btn-white">
            {busy === "approve" && <Spinner />} Umfang freigeben
          </button>
          {answers.trim() !== "" && busy === null && (
            <p className="text-sm leading-relaxed">Ihre Antworten sind noch nicht eingearbeitet.</p>
          )}
          {busy === "approve" && <Working text="Die KI schreibt Epics, Features und Stories. Das dauert bis zu einer Minute." />}
          <ErrorNote message={error?.at === "approve" ? error.message : null} />
        </>
      }
    >
      <Section title={item.kind === "change_request" ? "Wirkungsanalyse" : "Problem und Ziel"}>
        <Markdown>{item.analysis}</Markdown>
      </Section>
      {item.business_case && (
        <Section title="Lohnt es sich?"><Markdown>{item.business_case}</Markdown></Section>
      )}
      <Section title="Offene Fragen">
        <Markdown>{item.open_questions}</Markdown>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run("answer");
          }}
          className="mt-8 flex flex-col items-start gap-4"
        >
          <label htmlFor="answers" className="font-semibold">Antworten oder Korrekturen</label>
          <textarea id="answers" required maxLength={20000} rows={7} value={answers} onChange={(e) => setAnswers(e.target.value)} disabled={busy !== null} aria-describedby="answers-hint" className="field" />
          <p id="answers-hint" className="-mt-2 text-sm leading-relaxed text-ink/70">
            Sie müssen nicht alles beantworten. Mit Mengen, Zeiten und Kosten rechnet die KI auch vor, ob es sich lohnt.
          </p>
          <button type="submit" disabled={busy !== null || !answers.trim()} className="btn-quiet">
            {busy === "answer" && <Spinner />} Antworten einarbeiten
          </button>
          {busy === "answer" && <Working text="Die KI überarbeitet die Analyse. Das dauert bis zu einer Minute." />}
          <ErrorNote message={error?.at === "answer" ? error.message : null} />
        </form>
      </Section>
      <Record item={item} />
    </StepLayout>
  );
}
