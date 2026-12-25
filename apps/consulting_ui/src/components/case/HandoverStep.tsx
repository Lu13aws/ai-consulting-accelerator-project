"use client";

import { useState } from "react";

import { ErrorNote, Spinner, Working } from "@/components/Feedback";
import { api, type CaseDetail, type ExportFormat, type HandoverRecord, type HandoverTarget } from "@/lib/api";
import { Record, Section, StepLayout, type StepProps } from "./Layout";

type System = "github" | "jira";
type FieldName = "repository" | "site" | "project" | "email" | "token";

const FIELDS: { [S in System]: { name: FieldName; label: string; placeholder?: string; pattern?: string; title?: string }[] } = {
  github: [
    { name: "repository", label: "Repository", placeholder: "konto/repository", pattern: "[A-Za-z0-9\\-]+/[A-Za-z0-9._\\-]+", title: "Konto und Name, zum Beispiel konto/repository" },
    { name: "token", label: "Zugriffsschlüssel", placeholder: "github_pat_…", pattern: "(github_pat_|ghp_).+", title: "Der Schlüssel beginnt mit github_pat_" },
  ],
  jira: [
    { name: "site", label: "Adresse", placeholder: "firma.atlassian.net", pattern: "[a-z0-9][a-z0-9\\-]*\\.atlassian\\.net", title: "Ohne https://, zum Beispiel firma.atlassian.net" },
    { name: "project", label: "Projektkürzel", placeholder: "CR", pattern: "[A-Z][A-Z0-9_]+", title: "Grossbuchstaben, zum Beispiel CR" },
    { name: "email", label: "E-Mail des Kontos" },
    { name: "token", label: "API-Token" },
  ],
};
const NAMES = { github: "GitHub", jira: "Jira" };

// The key stays in this browser tab; the rest is remembered for the next time.
const store = (name: FieldName) => (name === "token" ? sessionStorage : localStorage);
const storeKey = (system: System, name: FieldName) => `handover.${system}.${name}`;

function savedValues(system: System): Partial<{ [N in FieldName]: string }> {
  return Object.fromEntries(FIELDS[system].map(({ name }) => [name, store(name).getItem(storeKey(system, name)) ?? ""]));
}

function duration(from: string, to: string): string {
  const minutes = Math.max(1, Math.round((Date.parse(to) - Date.parse(from)) / 60000));
  if (minutes < 120) return `${minutes} Min.`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} Std.` : `${Math.round(hours / 24)} Tage`;
}

function TicketList({ item, record }: { item: CaseDetail; record: HandoverRecord }) {
  const names = item.backlog!.epics.flatMap((e) => [
    [e.id, e.title],
    ...e.features.flatMap((f) => [[f.id, f.title], ...f.stories.map((s) => [s.id, s.title])]),
  ]);
  return (
    <ul className="mt-6 divide-y divide-ink/15 border-y border-ink/15">
      {/* In the order of the backlog: the database does not keep the order of record.items. */}
      {names.flatMap(([id, name]) => {
        const ticket = record.items[id];
        return ticket ? [
          <li key={id} className="flex gap-4 py-3">
            <a href={ticket.url} target="_blank" rel="noopener noreferrer" className="shrink-0 font-semibold text-data underline underline-offset-4">
              {ticket.key}
            </a>
            <span>{name}</span>
          </li>,
        ] : [];
      })}
    </ul>
  );
}

function HandoverForm({ system, item, onChange }: { system: System } & StepProps) {
  const [values, setValues] = useState(() => savedValues(system));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const record = item.handover[system];
  const total = item.backlog!.epics.reduce(
    (n, e) => n + 1 + e.features.reduce((m, f) => m + (system === "github" ? 1 : 0) + f.stories.length, 0), 0,
  );

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    for (const { name } of FIELDS[system]) store(name).setItem(storeKey(system, name), values[name] ?? "");
    try {
      let current = item;
      let count = -1;
      // Large backlogs take several calls. Stop when a call created nothing new.
      while (true) {
        current = await api.handOver(current, { target: system, ...values } as HandoverTarget);
        onChange(current);
        const now = current.handover[system];
        const created = Object.keys(now?.items ?? {}).length;
        if (!now || now.done || now.error || created === count) break;
        count = created;
      }
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  }

  const finished = record?.done && !busy;
  const form = (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <div className="grid gap-5 sm:grid-cols-2">
        {FIELDS[system].map(({ name, label, ...rules }) => (
          <div key={name}>
            <label htmlFor={name} className="label">{label}</label>
            <input
              id={name}
              required
              // Not type="password": browsers then fill in the saved login of this app, whatever autoComplete says.
              type={name === "email" ? "email" : "text"}
              autoComplete="off"
              spellCheck={false}
              value={values[name] ?? ""}
              onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value.trim() }))}
              disabled={busy}
              className={name === "token" ? "field masked" : "field"}
              {...rules}
            />
          </div>
        ))}
      </div>
      <p className="text-sm leading-relaxed text-ink/70">
        {system === "github"
          ? "Es braucht einen «fine-grained token» nur für dieses Repository mit dem Recht «Issues: Read and write». "
          : "Es braucht ein API-Token des Atlassian-Kontos. Im Projekt müssen die Typen Epic und Story vorhanden sein. "}
        Der Schlüssel bleibt in diesem Browser-Tab und wird auf dem Server nicht gespeichert.
      </p>
      <button type="submit" disabled={busy} className="btn-solid self-start">
        {busy && <Spinner />} {record && !record.done ? "Übergabe fortsetzen" : `${total} Tickets in ${NAMES[system]} anlegen`}
      </button>
    </form>
  );
  return (
    <div>
      {!finished && form}
      <div className={`flex flex-col gap-4 ${finished ? "" : "mt-5"}`}>
        {busy && <Working text={`Tickets entstehen in ${NAMES[system]}: ${Object.keys(record?.items ?? {}).length} von ${total}.`} />}
        <ErrorNote message={error ?? (busy ? null : (record?.error ?? null))} />
        {finished && (
          <p role="status" className="font-semibold">
            {Object.keys(record.items).length} Tickets sind in {record.destination} angelegt.
          </p>
        )}
      </div>
      {record && Object.keys(record.items).length > 0 && <TicketList item={item} record={record} />}
      {finished && (
        <details className="mt-6">
          <summary className="cursor-pointer py-2 font-semibold">
            {system === "github" ? "In ein anderes Repository übergeben" : "In ein anderes Projekt übergeben"}
          </summary>
          <div className="pt-4">{form}</div>
        </details>
      )}
    </div>
  );
}

export default function HandoverStep({ item, onChange }: StepProps) {
  const [system, setSystem] = useState<System>(item.handover.jira && !item.handover.github ? "jira" : "github");
  const [error, setError] = useState<string | null>(null);
  const a = item.acceptance!;
  const facts = [
    ["Vom Eingang bis zur Freigabe", duration(item.created_at, item.backlog_approved_at!)],
    ["Unverändert übernommen", `${a.unchanged} von ${a.drafted} Stories`],
    ["Angepasst", String(a.edited)],
    ["Entfernt", String(a.removed)],
  ];

  function download(format: ExportFormat) {
    setError(null);
    api.download(item.id, format).catch((e: Error) => setError(e.message));
  }

  return (
    <StepLayout
      decision={
        <>
          <h2 className="font-display text-2xl font-semibold tracking-tight">Freigegeben</h2>
          <dl className="divide-y divide-white/30 border-y border-white/30">
            {facts.map(([label, value]) => (
              <div key={label} className="flex items-baseline justify-between gap-4 py-3">
                <dt className="leading-snug text-white/90">{label}</dt>
                <dd className="whitespace-nowrap font-semibold tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 font-semibold">Als Datei herunterladen</p>
          <div className="grid grid-cols-3 gap-2">
            {(["docx", "pdf", "md"] as const).map((format) => (
              <button key={format} onClick={() => download(format)} className="btn-line px-2!">
                {{ docx: "Word", pdf: "PDF", md: "Text" }[format]}
              </button>
            ))}
          </div>
          <button onClick={() => download("csv")} className="btn-line">Ticketliste (CSV)</button>
          <ErrorNote message={error} />
        </>
      }
    >
      <Section title="Tickets anlegen">
        <fieldset className="mb-8">
          <legend className="sr-only">Zielsystem</legend>
          <div className="flex gap-3">
            {(["github", "jira"] as const).map((s) => (
              <label
                key={s}
                className={`cursor-pointer border px-6 py-3 font-display font-semibold has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-3 has-[:focus-visible]:outline-data ${
                  system === s ? "border-ink bg-ink text-white" : "border-ink/30 hover:border-ink"
                }`}
              >
                <input type="radio" name="system" checked={system === s} onChange={() => setSystem(s)} className="sr-only" />
                {NAMES[s]}
              </label>
            ))}
          </div>
        </fieldset>
        <HandoverForm key={system} system={system} item={item} onChange={onChange} />
      </Section>
      <Record item={item} />
    </StepLayout>
  );
}
