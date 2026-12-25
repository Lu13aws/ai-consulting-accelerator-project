"use client";

import { useEffect, useState } from "react";

import { ErrorNote, Spinner } from "@/components/Feedback";
import { api, type Backlog, type Priority, type Story } from "@/lib/api";
import { Record, Section, StepLayout, type StepProps } from "./Layout";

/** Replace or remove (null) one story; features and epics without a story disappear with it. */
function withStory(backlog: Backlog, id: string, next: Story | null): Backlog {
  const epics = backlog.epics
    .map((epic) => ({
      ...epic,
      features: epic.features
        .map((f) => ({ ...f, stories: f.stories.flatMap((s) => (s.id !== id ? [s] : next ? [next] : [])) }))
        .filter((f) => f.stories.length > 0),
    }))
    .filter((epic) => epic.features.length > 0);
  if (next) return { ...backlog, epics };
  // Nobody can depend on a story that is gone.
  for (const f of epics.flatMap((e) => e.features)) {
    f.stories = f.stories.map((s) => ({ ...s, depends_on: s.depends_on.filter((d) => d !== id) }));
  }
  return { ...backlog, epics };
}

function StoryEditor({ story, findings, onChange }: { story: Story; findings: string[]; onChange: (s: Story | null) => void }) {
  const field = (name: "title" | "role" | "goal" | "benefit" | "source", label: string) => (
    <div>
      <label htmlFor={`${story.id}-${name}`} className="label">{label}</label>
      <input id={`${story.id}-${name}`} value={story[name]} onChange={(e) => onChange({ ...story, [name]: e.target.value })} className="field" />
    </div>
  );
  return (
    <details className="border-b border-ink/15">
      <summary className="cursor-pointer py-4 leading-relaxed">
        <span className="font-semibold">{story.id} {story.title}</span>
        <span className="text-ink/75"> ({story.priority}{story.assumption ? ", Annahme" : ""})</span>
        {findings.map((f) => (
          <span key={f} className="block pl-4 text-red-800">{f}</span>
        ))}
        <span className="mt-1 block pl-4 text-ink/80">
          Als {story.role} möchte ich {story.goal}, damit {story.benefit}.
        </span>
      </summary>
      <div className="flex flex-col gap-5 bg-paper p-5 sm:p-6">
        {field("title", "Titel")}
        <div className="grid gap-5 sm:grid-cols-3">
          {field("role", "Als …")}
          {field("goal", "möchte ich …")}
          {field("benefit", "damit …")}
        </div>
        <div>
          <label htmlFor={`${story.id}-criteria`} className="label">Akzeptanzkriterien, eines pro Zeile</label>
          <textarea
            id={`${story.id}-criteria`}
            rows={Math.max(4, story.acceptance_criteria.length + 1)}
            value={story.acceptance_criteria.join("\n")}
            onChange={(e) => onChange({ ...story, acceptance_criteria: e.target.value.split("\n") })}
            className="field"
          />
        </div>
        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <label htmlFor={`${story.id}-priority`} className="label">Priorität</label>
            <select id={`${story.id}-priority`} value={story.priority} onChange={(e) => onChange({ ...story, priority: e.target.value as Priority })} className="field">
              <option>Must</option>
              <option>Should</option>
              <option>Could</option>
            </select>
          </div>
          <div>
            <label htmlFor={`${story.id}-depends`} className="label">Abhängig von</label>
            <input
              id={`${story.id}-depends`}
              placeholder="z. B. S1, S3"
              value={story.depends_on.join(",")}
              onChange={(e) => onChange({ ...story, depends_on: e.target.value === "" ? [] : e.target.value.split(",") })}
              className="field"
            />
          </div>
        </div>
        {field("source", story.assumption ? "Annahme, abgeleitet aus" : "Herkunft in der Anfrage")}
        <button type="button" onClick={() => onChange(null)} className="self-start py-2 font-semibold text-red-800 underline underline-offset-4">
          Story entfernen
        </button>
      </div>
    </details>
  );
}

export default function BacklogStep({ item, onChange }: StepProps) {
  const [backlog, setBacklog] = useState<Backlog>(item.backlog!);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function edit(id: string, next: Story | null) {
    setBacklog((b) => withStory(b, id, next));
    setDirty(true);
  }

  async function save(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      let current = item;
      if (dirty) {
        current = await api.saveBacklog(item.id, backlog);
        setBacklog(current.backlog!);
        setDirty(false);
        onChange(current);
      }
      // The server has the last word: with findings it refuses the approval.
      if (approve && current.findings.length === 0) onChange(await api.approveBacklog(current));
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  const stories = backlog.epics.flatMap((e) => e.features.flatMap((f) => f.stories));
  const findings = item.findings;
  return (
    <StepLayout
      decision={
        <>
          <h2 className="font-display text-2xl font-semibold tracking-tight">Freigabe 2: Kann das Team damit starten?</h2>
          <p className="leading-relaxed text-white/90">
            {stories.length === 1 ? "Eine Story" : `${stories.length} Stories`} im Entwurf. Klappen Sie eine auf, um sie
            zu ändern oder zu entfernen. Nach der Freigabe ist das Backlog fest.
          </p>
          <p className="border-y border-white/30 py-3 leading-relaxed">
            {dirty
              ? "Sie haben Änderungen, die noch nicht geprüft sind."
              : findings.length === 0
                ? "Definition of Ready erfüllt: Jede Story hat Rolle, Ziel, Nutzen, Herkunft und mindestens zwei Akzeptanzkriterien."
                : `Noch nicht bereit: ${findings.length === 1 ? "ein Punkt ist" : `${findings.length} Punkte sind`} offen, links rot markiert.`}
          </p>
          <button onClick={() => save(true)} disabled={busy || (!dirty && findings.length > 0)} className="btn-white">
            {busy && <Spinner />} Backlog freigeben
          </button>
          {dirty && (
            <button onClick={() => save(false)} disabled={busy} className="btn-line">Nur speichern und prüfen</button>
          )}
          <ErrorNote message={error} />
        </>
      }
    >
      {findings.some((f) => f.id === "") && <ErrorNote message="Das Backlog enthält keine Story." />}
      {backlog.epics.map((epic) => (
        <Section key={epic.id} title={`${epic.id} ${epic.title}`}>
          <p className="leading-relaxed text-ink/80">{epic.goal}</p>
          {epic.features.map((feature) => (
            <div key={feature.id} className="mt-8">
              <h3 className="font-display text-lg font-semibold">{feature.id} {feature.title}</h3>
              <p className="mt-1 leading-relaxed text-ink/80">{feature.description}</p>
              <div className="mt-3 border-t border-ink/15">
                {feature.stories.map((story) => (
                  <StoryEditor
                    key={story.id}
                    story={story}
                    findings={dirty ? [] : findings.filter((f) => f.id === story.id).map((f) => f.message)}
                    onChange={(next) => edit(story.id, next)}
                  />
                ))}
              </div>
            </div>
          ))}
        </Section>
      ))}
      {backlog.assumptions.length > 0 && (
        <Section title="Annahmen, die jemand bestätigen muss">
          <ul className="list-disc space-y-2 pl-5 leading-relaxed">
            {backlog.assumptions.map((a) => <li key={a}>{a}</li>)}
          </ul>
        </Section>
      )}
      <Record item={item} />
    </StepLayout>
  );
}
