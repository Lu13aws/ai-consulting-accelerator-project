import { Loader2 } from "lucide-react";

export function Spinner() {
  return <Loader2 size={16} className="shrink-0 animate-spin" aria-hidden="true" />;
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="border-l-4 border-red-700 bg-white px-4 py-3 leading-relaxed text-red-800">
      {message}
    </p>
  );
}

/** Announces a running AI step. It takes up to a minute, so say what is happening. */
export function Working({ text }: { text: string }) {
  return (
    <p role="status" className="flex items-start gap-3 leading-relaxed">
      <span className="mt-1.5"><Spinner /></span> {text}
    </p>
  );
}
