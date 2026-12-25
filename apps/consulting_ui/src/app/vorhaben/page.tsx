"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import BacklogStep from "@/components/case/BacklogStep";
import Bridge from "@/components/case/Bridge";
import ClarifyStep from "@/components/case/ClarifyStep";
import HandoverStep from "@/components/case/HandoverStep";
import { ErrorNote, Working } from "@/components/Feedback";
import { api, type CaseDetail } from "@/lib/api";

function CaseView({ id }: { id: string }) {
  const router = useRouter();
  const [item, setItem] = useState<CaseDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    api.getCase(id).then(
      (c) => current && setItem(c),
      (e: Error) => current && setError(e.message),
    );
    return () => {
      current = false;
    };
  }, [id]);

  async function remove() {
    if (!window.confirm("Dieses Vorhaben endgültig löschen? Bereits erstellte Tickets bleiben bestehen.")) return;
    try {
      await api.deleteCase(id);
      router.push("/");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!item) {
    return <div className="shell py-16">{error ? <ErrorNote message={error} /> : <Working text="Vorhaben wird geladen." />}</div>;
  }

  const Step = { clarify: ClarifyStep, backlog: BacklogStep, approved: HandoverStep }[item.status];
  const handedOver = Object.values(item.handover).some((r) => r.done);
  return (
    <div className="shell pb-24 pt-8 sm:pt-12">
      <div className="flex flex-wrap items-center justify-between gap-x-6">
        <Link href="/" className="py-3 font-semibold underline decoration-ink/30 underline-offset-8 hover:decoration-data">Alle Vorhaben</Link>
        <button onClick={remove} className="py-3 text-ink/70 hover:text-red-800">Vorhaben löschen</button>
      </div>
      <p className="mt-6 text-ink/75">{item.kind === "change_request" ? "Change Request" : "Neues Projekt"}</p>
      <h1 className="display mt-2 max-w-4xl text-3xl sm:text-5xl">{item.title}</h1>
      <div className="mt-10 sm:mb-20"><Bridge status={item.status} handedOver={handedOver} /></div>
      <div className="mt-10"><ErrorNote message={error} /></div>
      <Step key={item.status} item={item} onChange={setItem} />
    </div>
  );
}

function Inner() {
  const id = useSearchParams().get("id");
  return id ? <CaseView key={id} id={id} /> : <div className="shell py-16"><ErrorNote message="Kein Vorhaben ausgewählt." /></div>;
}

export default function CasePage() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}
