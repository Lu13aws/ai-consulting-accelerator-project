import type { NewCase } from "./api";

// Invented cases for the demonstration. Never replace them with a real one: this repository is public.
export const EXAMPLES: Record<NewCase["kind"], NewCase> = {
  change_request: {
    kind: "change_request",
    title: "Zählerstand per Foto melden",
    request: `Kundinnen und Kunden sollen ihren Zählerstand im Kundenportal per Foto melden können, statt ihn von Hand einzutippen. Das Portal soll den Stand aus dem Foto lesen und zur Bestätigung anzeigen.

Grund: Bei der Ablesung im Herbst sind viele gemeldete Werte falsch, meistens Zahlendreher. Der Kundendienst ruft dann zurück und korrigiert von Hand.`,
    context: `Energieversorger mit rund 18'000 Zählern (erfundenes Beispiel). Das Kundenportal ist eine Webanwendung mit Login. Unter «Zählerstand melden» gibt es heute ein Formular mit Zählernummer, Stand und Datum. Eine Nachtverarbeitung übergibt die Werte an das Abrechnungssystem, das unplausible Werte in eine Liste für den Kundendienst schreibt.`,
  },
  new_project: {
    kind: "new_project",
    title: "Arbeitsrapporte digital erfassen",
    request: `Ein Elektrobetrieb mit 45 Mitarbeitenden erfasst Arbeitsrapporte auf Papier. Die Monteure geben sie am Freitag im Büro ab. Zwei Personen tippen sie in die Auftragssoftware ab, damit Rechnungen gestellt werden können.

Rapporte fehlen oder sind unleserlich, Material geht vergessen und Rechnungen gehen oft erst Wochen nach der Arbeit raus. Die Geschäftsleitung möchte, dass Monteure Zeit und Material direkt auf der Baustelle erfassen.`,
    context: `Erfundenes Beispiel. Die Auftragssoftware bleibt und hat eine Schnittstelle. Alle Monteure haben ein Geschäftshandy. Auf einigen Baustellen gibt es keinen Empfang.`,
  },
};
