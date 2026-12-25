import Markdown from "@/components/Markdown";
import type { CaseDetail } from "@/lib/api";

export interface StepProps {
  item: CaseDetail;
  onChange: (item: CaseDetail) => void;
}

/** Content on the left, the person's decision on the right in blue. On phones the decision follows the content. */
export function StepLayout({ children, decision }: { children: React.ReactNode; decision: React.ReactNode }) {
  return (
    <div className="grid items-start gap-x-14 gap-y-12 lg:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="flex min-w-0 flex-col gap-12">{children}</div>
      <aside className="flex flex-col gap-4 bg-data p-7 text-white lg:sticky lg:top-6">{decision}</aside>
    </div>
  );
}

export function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="heading mb-5 border-b border-ink/15 pb-3">{title}</h2>
      {children}
    </section>
  );
}

function Fold({ title, body }: { title: string; body: string }) {
  if (!body) return null;
  return (
    <details className="border-b border-ink/15">
      <summary className="cursor-pointer py-3 font-semibold">{title}</summary>
      <div className="pb-6 pt-2"><Markdown>{body}</Markdown></div>
    </details>
  );
}

/** Everything that led to the current step, folded away. */
export function Record({ item }: { item: CaseDetail }) {
  const done = item.status !== "clarify";
  return (
    <Section title="Bisher festgehalten">
      <div className="-mt-5">
        <Fold title="Anfrage" body={item.request} />
        <Fold title="Kontext" body={item.context} />
        {item.rounds.map((r, i) => (
          <Fold key={i} title={`Antworten, Runde ${i + 1}`} body={r.answers} />
        ))}
        {done && <Fold title="Freigegebene Analyse" body={item.analysis} />}
        {done && <Fold title="Wirtschaftlichkeit" body={item.business_case ?? ""} />}
        {done && <Fold title="Fragen, die offen blieben" body={item.open_questions} />}
      </div>
    </Section>
  );
}
