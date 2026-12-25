import type { Metadata } from "next";

export const metadata: Metadata = { title: "Vorgehen | Consulting Accelerator" };

const STEPS = [
  {
    title: "Eingang",
    text: "Ein Mensch beschreibt die Änderung oder das neue Vorhaben in eigenen Worten, dazu ein paar Sätze zum Umfeld.",
  },
  {
    title: "Klärung",
    text: "Die KI zeigt, was betroffen ist, welche Risiken bestehen und was noch fehlt. Antworten fliessen in die Analyse ein, so oft wie nötig.",
    approval: "Freigabe 1: Ein Mensch bestätigt den Umfang.",
  },
  {
    title: "Backlog",
    text: "Aus dem freigegebenen Umfang entstehen Epics, Features und Stories. Feste Regeln prüfen jede Story gegen die Definition of Ready.",
    approval: "Freigabe 2: Ein Mensch passt an und gibt frei.",
  },
  {
    title: "Übergabe",
    text: "Die KI vergleicht mit den offenen Tickets in GitHub oder Jira. Ein Mensch wählt: Bestehendes verwenden, ergänzen oder neu anlegen. Bricht die Übergabe ab, geht sie ohne doppelte Tickets weiter.",
  },
];

const SPLIT = [
  { title: "Das macht die KI", items: ["Anfrage ordnen und Lücken finden", "Analyse, Rückfragen und Stories entwerfen", "Aus genannten Zahlen den Nutzen rechnen"] },
  { title: "Das machen feste Regeln", items: ["Ohne Freigabe keinen nächsten Schritt zulassen", "Vollständigkeit und Abhängigkeiten prüfen", "Tickets anlegen und verknüpfen"] },
  { title: "Das entscheidet ein Mensch", items: ["Was zum Umfang gehört", "Welche Stories ins Backlog kommen", "Wohin und wann übergeben wird"] },
];

const PARTS = [
  ["Oberfläche", "Statische Next.js-Anwendung auf Amazon S3 und CloudFront"],
  ["Anmeldung", "Amazon Cognito, geprüft am API Gateway"],
  ["Ablauf und Regeln", "Python mit FastAPI auf AWS Lambda"],
  ["Daten und Wissensbasis", "PostgreSQL mit pgvector, darin die Methodenhandbücher"],
  ["Sprachmodell", "Über eine Schnittstelle angebunden, der Anbieter lässt sich wechseln"],
  ["Tickets", "Schnittstellen von GitHub und Jira Cloud, Zugriff nur mit dem Schlüssel der angemeldeten Person"],
];

const LIMITS = [
  "Die KI kennt den Code nicht, und bestehende Tickets sieht sie erst bei der Übergabe. Was sie über Auswirkungen ableitet, ist als Annahme gekennzeichnet.",
  "Der Umfang wird nur grob als S, M oder L eingeordnet. Aufwand schätzt das Team.",
  "Diese Anwendung ist für erfundene Fälle gedacht, nicht für Firmen- oder Kundendaten.",
];

const COMPANY = [
  ["Zuerst messen", "Drei typische Anfragen von Hand bearbeiten und die Zeit stoppen. Ohne diesen Wert lässt sich kein Nutzen belegen."],
  ["Regeln festlegen", "Definition of Ready, Ticketfelder und die Personen, die freigeben, mit dem Team bestimmen."],
  ["In der eigenen Umgebung betreiben", "Anmeldung, Datenbank und Sprachmodell nach den Vorgaben der Firma, getrennt von dieser Demo."],
  ["Vergleichen und entscheiden", "Dieselben drei Anfragen mit dem Werkzeug bearbeiten. Dann entscheiden, ob es sich lohnt."],
];

export default function ApproachPage() {
  return (
    <>
      <div className="shell pb-16 pt-12 sm:pt-20">
        <h1 className="display max-w-4xl text-4xl sm:text-6xl">Die KI entwirft. Menschen entscheiden.</h1>
        <span className="lead-line mt-8" aria-hidden="true" />
        <p className="mt-6 max-w-2xl text-lg leading-relaxed text-ink/80">
          Tickets schreiben ist selten das Problem. Zeit kostet die Klärung davor: Was ist gemeint, was ist betroffen und
          was fehlt? Darum stehen hier zwei Freigaben zwischen Anfrage und Ticket.
        </p>
      </div>

      <section className="bg-paper py-16 sm:py-24">
        <div className="shell">
          <h2 className="display text-3xl sm:text-4xl">Vier Schritte, zwei Freigaben</h2>
          <svg viewBox="0 0 400 34" preserveAspectRatio="none" aria-hidden="true" className="mt-12 hidden h-28 w-full overflow-visible lg:block">
            <path
              d="M0 0H400M0 34V0M100 34V0M200 34V0M300 34V0M400 34V0M0 34C0 -4 100 -4 100 34C100 -4 200 -4 200 34C200 -4 300 -4 300 34C300 -4 400 -4 400 34"
              fill="none" strokeWidth="2" className="stroke-data" vectorEffect="non-scaling-stroke"
            />
          </svg>
          <ol className="mt-10 grid gap-y-10 lg:mt-8 lg:grid-cols-4">
            {STEPS.map(({ title, text, approval }, i) => (
              <li key={title} className="border-l-2 border-data pl-5 lg:border-0 lg:pl-0 lg:pr-10">
                <h3 className="heading">{i + 1}. {title}</h3>
                <p className="mt-3 leading-relaxed text-ink/80">{text}</p>
                {approval && <p className="mt-3 font-semibold leading-relaxed text-data">{approval}</p>}
              </li>
            ))}
          </ol>
        </div>
      </section>

      <div className="shell flex flex-col gap-20 py-16 sm:py-24">
        <section>
          <h2 className="display text-3xl sm:text-4xl">Wer macht was</h2>
          <div className="mt-8 grid gap-10 md:grid-cols-3">
            {SPLIT.map(({ title, items }) => (
              <div key={title}>
                <h3 className="font-display text-lg font-semibold">{title}</h3>
                <ul className="mt-3 divide-y divide-ink/15 border-y border-ink/15">
                  {items.map((item) => <li key={item} className="py-3 leading-relaxed">{item}</li>)}
                </ul>
              </div>
            ))}
          </div>
        </section>
        <section>
          <h2 className="display text-3xl sm:text-4xl">Woraus es gebaut ist</h2>
          <dl className="mt-8 max-w-4xl divide-y divide-ink/15 border-y border-ink/15">
            {PARTS.map(([name, text]) => (
              <div key={name} className="grid gap-x-8 gap-y-1 py-4 sm:grid-cols-[15rem_1fr]">
                <dt className="font-semibold">{name}</dt>
                <dd className="leading-relaxed text-ink/80">{text}</dd>
              </div>
            ))}
          </dl>
        </section>
        <section>
          <h2 className="display text-3xl sm:text-4xl">Grenzen</h2>
          <ul className="mt-8 max-w-4xl divide-y divide-ink/15 border-y border-ink/15">
            {LIMITS.map((l) => <li key={l} className="py-4 leading-relaxed">{l}</li>)}
          </ul>
        </section>
        <section>
          <h2 className="display text-3xl sm:text-4xl">So käme es in eine Firma</h2>
          <ol className="mt-8 max-w-4xl divide-y divide-ink/15 border-y border-ink/15">
            {COMPANY.map(([title, text], i) => (
              <li key={title} className="grid gap-x-8 gap-y-1 py-4 sm:grid-cols-[15rem_1fr]">
                <span className="font-semibold">{i + 1}. {title}</span>
                <span className="leading-relaxed text-ink/80">{text}</span>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </>
  );
}
