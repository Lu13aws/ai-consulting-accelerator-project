"use client";

import { useState } from "react";

import { ErrorNote, Spinner, Working } from "@/components/Feedback";
import {
  api, type CaseDetail, type Choice, type ExportFormat, type HandoverRecord, type HandoverTarget, type TicketMatch,
} from "@/lib/api";
import { Record as CaseRecord, Section, StepLayout, type StepProps } from "./Layout";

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

/** Id and title of every item the system gets as its own ticket, in the order of the backlog. */
function plannedItems(item: CaseDetail, system: System): [string, string][] {
  return item.backlog!.epics.flatMap((e) => [
    [e.id, e.title] as [string, string],
    ...e.features.flatMap((f) => [
      ...(system === "github" ? [[f.id, f.title] as [string, string]] : []), // in Jira the feature is a label
      ...f.stories.map((s) => [s.id, s.title] as [string, string]),
    ]),
  ]);
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

const REUSED = { use: "bestehendes Ticket", extend: "bestehendes Ticket, ergänzt" };

function TicketList({ planned, record }: { planned: [string, string][]; record: HandoverRecord }) {
  return (
    <ul className="mt-6 divide-y divide-ink/15 border-y border-ink/15">
      {/* In the order of the backlog: the database does not keep the order of record.items. */}
      {planned.flatMap(([id, name]) => {
        const ticket = record.items[id];
        return ticket ? [
          <li key={id} className="flex gap-4 py-3">
            <a href={ticket.url} target="_blank" rel="noopener noreferrer" className="shrink-0 font-semibold text-data underline underline-offset-4">
              {ticket.key}
            </a>
            <span>{name}{ticket.reused && <span className="text-ink/70"> ({REUSED[ticket.reused]})</span>}</span>
          </li>,
        ] : [];
      })}
    </ul>
  );
}

const CHOICES: [Choice, string][] = [
  ["use", "Bestehendes verwenden"],
  ["extend", "Bestehendes ergänzen"],
  ["create", "Neu anlegen"],
];

function MatchList({ matches, choices, disabled, onChoose }: {
  matches: [string, string, TicketMatch][];
  choices: Record<string, Choice | undefined>;
  disabled: boolean;
  onChoose: (id: string, choice: Choice) => void;
}) {
  return (
    <ul className="divide-y divide-ink/15 border-y border-ink/15">
      {matches.map(([id, name, { relation, ticket, reason }]) => (
        <li key={id} className="py-5">
          <fieldset disabled={disabled}>
            <legend className="font-semibold">{name}</legend>
            <p className="mt-1 leading-relaxed">
              {relation === "same" ? "Gibt es schon: " : "Ähnlich wie: "}
              <a href={ticket.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-data underline underline-offset-4">
                {ticket.key} {ticket.title}
              </a>
            </p>
            {reason && <p className="mt-1 text-sm leading-relaxed text-ink/70">{reason}</p>}
            <div className="mt-3 flex flex-wrap gap-2">
              {CHOICES.map(([choice, label]) => (
                <label
                  key={choice}
                  className={`cursor-pointer border px-4 py-2 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-3 has-[:focus-visible]:outline-data ${
                    choices[id] === choice ? "border-ink bg-ink text-white" : "border-ink/30 hover:border-ink"
                  }`}
                >
                  <input type="radio" name={`match-${id}`} checked={choices[id] === choice} onChange={() => onChoose(id, choice)} className="sr-only" />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
        </li>
      ))}
    </ul>
  );
}

function HandoverForm({ system, item, onChange }: { system: System } & StepProps) {
  const [values, setValues] = useState(() => savedValues(system));
  const [busy, setBusy] = useState<"compare" | "create" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<string, Choice>>(item.handover[system]?.choices ?? {});
  const record = item.handover[system];
  const planned = plannedItems(item, system);

  // The comparison counts only for the place it was made with.
  const destination = system === "github" ? values.repository?.toLowerCase() : `${values.site}/${values.project}`;
  const current = record?.destination === destination ? record : undefined;
  const started = !!current && !current.done && Object.keys(current.items).length > 0;
  const compared = !!current && !current.done && (!!current.check || started);
  const open = planned.filter(([id]) => !current?.items[id]);
  const matches = open.flatMap(([id, name]): [string, string, TicketMatch][] => {
    const match = current?.check?.matches[id];
    return match ? [[id, name, match]] : [];
  });
  // What already exists is used unless the person says otherwise. What is only similar needs a decision.
  const choices = Object.fromEntries(
    matches.map(([id, , m]) => [id, picked[id] ?? (m.relation === "same" ? "use" : undefined)]),
  );
  const undecided = Object.values(choices).filter((c) => !c).length;
  const extended = Object.values(choices).filter((c) => c === "extend").length;
  const created = open.length - Object.values(choices).filter((c) => c && c !== "create").length;

  async function run(kind: "compare" | "create", action: (target: HandoverTarget) => Promise<void>) {
    setBusy(kind);
    setError(null);
    for (const { name } of FIELDS[system]) store(name).setItem(storeKey(system, name), values[name] ?? "");
    try {
      await action({ target: system, ...values } as HandoverTarget);
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(null);
  }

  const compareTickets = () => run("compare", async (target) => {
    onChange(await api.compareTickets(item, target));
    setPicked({});
  });

  const createTickets = () => run("create", async (target) => {
    let latest = item;
    let before = -1;
    // Large backlogs take several calls. Stop when a call created nothing new.
    while (true) {
      latest = await api.handOver(latest, { ...target, choices } as HandoverTarget);
      onChange(latest);
      const now = latest.handover[system];
      const items = Object.keys(now?.items ?? {}).length;
      if (!now || now.done || now.error || items === before) break;
      before = items;
    }
  });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (compared) createTickets();
    else compareTickets();
  }

  const finished = record?.done && !busy;
  const reused = Object.values(record?.items ?? {}).filter((t) => t.reused).length;
  const createLabel = started
    ? "Übergabe fortsetzen"
    : [
        created > 0 && `${count(created, "Ticket", "Tickets")} in ${NAMES[system]} anlegen`,
        extended > 0 && `${extended} ergänzen`,
      ].filter(Boolean).join(", ") || "Bestehende Tickets übernehmen";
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
              disabled={busy !== null}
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
        {!compared && " Für den Abgleich gehen Titel und Anfang der offenen Tickets an das Sprachmodell."}
      </p>
      {current?.check && !current.done && (
        <div>
          <h3 className="font-display text-xl font-semibold tracking-tight">Abgleich mit offenen Tickets</h3>
          <p role="status" className="mt-2 mb-4 leading-relaxed">
            {current.check.more ? "Die zuletzt geänderten " : ""}{count(current.check.read, "offenes Ticket", current.check.more ? "offenen Tickets" : "offene Tickets")} gelesen.{" "}
            {matches.length === 0
              ? "Keine Überschneidung gefunden."
              : `Überschneidung bei ${matches.length} von ${open.length}. Was soll damit geschehen?`}
          </p>
          {matches.length > 0 && (
            <>
              <MatchList
                matches={matches} choices={choices} disabled={busy !== null}
                onChoose={(id, choice) => setPicked((p) => ({ ...p, [id]: choice }))}
              />
              <p className="hint">«Ergänzen» schreibt den neuen Inhalt als Kommentar ins bestehende Ticket.</p>
            </>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={busy !== null || (compared && undecided > 0)} className="btn-solid">
          {busy && <Spinner />} {compared ? createLabel : "Mit offenen Tickets abgleichen"}
        </button>
        {compared && (
          <button type="button" onClick={compareTickets} disabled={busy !== null} className="btn-quiet">Nochmals abgleichen</button>
        )}
        {compared && undecided > 0 && <p className="text-sm text-ink/70">Noch {count(undecided, "Entscheid", "Entscheide")} offen.</p>}
      </div>
    </form>
  );
  return (
    <div>
      {!finished && form}
      <div className={`flex flex-col gap-4 ${finished ? "" : "mt-5"}`}>
        {busy === "compare" && <Working text="Die KI vergleicht das Backlog mit den offenen Tickets. Das dauert bis zu einer Minute." />}
        {busy === "create" && <Working text={`Übergabe an ${NAMES[system]}: ${Object.keys(record?.items ?? {}).length} von ${planned.length}.`} />}
        <ErrorNote message={error ?? (busy ? null : (record?.error ?? null))} />
        {finished && (
          <p role="status" className="font-semibold">
            Übergeben an {record.destination}: {count(Object.keys(record.items).length - reused, "neues Ticket", "neue Tickets")}
            {reused > 0 && `, ${count(reused, "bestehendes", "bestehende")} verwendet`}.
          </p>
        )}
      </div>
      {record && Object.keys(record.items).length > 0 && <TicketList planned={planned} record={record} />}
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
      <CaseRecord item={item} />
    </StepLayout>
  );
}
