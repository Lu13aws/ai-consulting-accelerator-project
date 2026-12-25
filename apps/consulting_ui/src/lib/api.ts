// Typed client for the consulting API (/api/v1/consulting/*).
// Base URL configurable via NEXT_PUBLIC_API_URL (defaults to localhost:8000).
// When Cognito is configured (deployed build), requests carry a Bearer token and a 401
// sends the user back to /login; locally (no auth) it behaves as an open API.

import { AUTH_ENABLED, getToken, logout } from "@/lib/auth";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const BASE = `${API_URL}/api/v1/consulting`;

function authHeaders(): Record<string, string> {
  const token = AUTH_ENABLED ? getToken() : null;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function on401(status: number): void {
  if (AUTH_ENABLED && status === 401 && typeof window !== "undefined") {
    logout();
    window.location.href = "/login";
  }
}

export interface SourceReference {
  chunk_id: string;
  source_uri: string;
  score: number;
  excerpt: string;
  category: string | null;
  language: string | null;
}

export interface QueryResponse {
  answer: string;
  sources: SourceReference[];
  model: string;
  input_tokens: number;
  output_tokens: number;
}

export type CaseKind = "change_request" | "new_project";
export type CaseStatus = "clarify" | "backlog" | "approved";
export type Priority = "Must" | "Should" | "Could";

export interface Story {
  id: string;
  title: string;
  role: string;
  goal: string;
  benefit: string;
  acceptance_criteria: string[];
  priority: Priority;
  depends_on: string[];
  source: string;
  assumption: boolean;
}

export interface Backlog {
  epics: {
    id: string;
    title: string;
    goal: string;
    features: { id: string; title: string; description: string; stories: Story[] }[];
  }[];
  assumptions: string[];
}

/** For an item that resembles an open ticket. */
export type Choice = "create" | "use" | "extend";

export interface TicketMatch {
  relation: "same" | "similar";
  ticket: { key: string; url: string; title: string };
  reason: string;
}

export interface HandoverRecord {
  destination: string;
  done: boolean;
  error: string | null;
  items: Record<string, { key: string; url: string; reused?: "use" | "extend" }>;
  // Missing in handovers from before the comparison existed.
  check?: { read: number; more: boolean; matches: Record<string, TicketMatch> };
  choices?: Record<string, Choice>;
}

export interface CaseSummary {
  id: string;
  kind: CaseKind;
  status: CaseStatus;
  title: string;
  created_at: string;
}

export interface CaseDetail extends CaseSummary {
  updated_at: string;
  request: string;
  context: string;
  analysis: string;
  open_questions: string;
  business_case: string | null;
  rounds: { analysis: string; questions: string; answers: string }[];
  backlog: Backlog | null;
  findings: { id: string; message: string }[];
  acceptance: { drafted: number; unchanged: number; edited: number; removed: number; added: number } | null;
  handover: Partial<Record<"github" | "jira", HandoverRecord>>;
  scope_approved_at: string | null;
  backlog_approved_at: string | null;
}

export type NewCase = Pick<CaseDetail, "kind" | "title" | "request" | "context">;

export type HandoverTarget = { choices?: Record<string, Choice> } & (
  | { target: "github"; repository: string; token: string }
  | { target: "jira"; site: string; project: string; email: string; token: string }
);

export type ExportFormat = "csv" | "md" | "docx" | "pdf";

/** The answer did not arrive, but the server may still be working on it. */
class NoAnswer extends Error {}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers: { ...(body === undefined ? {} : { "Content-Type": "application/json" }), ...authHeaders() },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    // Also a timeout of API Gateway: its answer has no CORS headers, so the browser hides it.
    throw new NoAnswer("Der Server ist nicht erreichbar.");
  }
  if (res.ok) return res;
  on401(res.status);
  if (res.status === 503 || res.status === 504) throw new NoAnswer("Der Server antwortet nicht.");
  const detail = (await res.json().catch(() => null))?.detail;
  throw new Error(typeof detail === "string" ? detail : `Die Anfrage wurde abgelehnt (HTTP ${res.status}).`);
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  return (await send(method, path, body)).json();
}

/**
 * API Gateway ends a request after 30 seconds, while the server finishes and saves the step.
 * So if no answer arrives, look for the saved result for a while before reporting an error.
 */
async function patiently(step: () => Promise<CaseDetail>, find: () => Promise<CaseDetail | null>): Promise<CaseDetail> {
  try {
    return await step();
  } catch (error) {
    if (!(error instanceof NoAnswer)) throw error;
    let unreachable = 0;
    for (let i = 0; i < 30 && unreachable < 3; i++) {
      await new Promise((resolve) => setTimeout(resolve, 3000));
      try {
        const found = await find();
        if (found) return found;
        unreachable = 0;
      } catch {
        unreachable++;
      }
    }
    throw error;
  }
}

function step(before: CaseDetail, action: string, body?: unknown): Promise<CaseDetail> {
  return patiently(
    () => json("POST", `/cases/${before.id}/${action}`, body ?? {}),
    async () => {
      const now = await json<CaseDetail>("GET", `/cases/${before.id}`);
      return now.updated_at === before.updated_at ? null : now;
    },
  );
}

export const api = {
  query: (question: string) => json<QueryResponse>("POST", "/query", { question }),

  listCases: () => json<CaseSummary[]>("GET", "/cases"),
  getCase: (id: string) => json<CaseDetail>("GET", `/cases/${id}`),
  deleteCase: async (id: string) => void (await send("DELETE", `/cases/${id}`)),
  createCase: async (input: NewCase) => {
    const known = new Set((await api.listCases()).map((c) => c.id));
    return patiently(
      () => json("POST", "/cases", input),
      async () => {
        const created = (await api.listCases()).find((c) => !known.has(c.id) && c.title === input.title.trim());
        return created ? api.getCase(created.id) : null;
      },
    );
  },
  answer: (c: CaseDetail, answers: string) => step(c, "answers", { answers }),
  approveScope: (c: CaseDetail) => step(c, "approve-scope"),
  saveBacklog: (id: string, backlog: Backlog) => json<CaseDetail>("PUT", `/cases/${id}/backlog`, backlog),
  approveBacklog: (c: CaseDetail) => step(c, "approve-backlog"),
  compareTickets: (c: CaseDetail, target: HandoverTarget) => step(c, "compare-tickets", target),
  /** One call creates as many tickets as fit into its time; `HandoverRecord.done` says if any are left. */
  handOver: (c: CaseDetail, target: HandoverTarget) => step(c, "handover", target),

  // Auth-aware download: a plain link cannot send the Bearer header.
  download: async (id: string, format: ExportFormat) => {
    const res = await send("GET", `/cases/${id}/export?format=${format}`);
    // The file name in Content-Disposition is not readable across origins, so it is set here.
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = `${format === "csv" ? "tickets" : "vorhaben"}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  },
};
