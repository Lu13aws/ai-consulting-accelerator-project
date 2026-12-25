import type { SourceReference } from "@/lib/api";

/** framework://requirements_engineering/cpre_handbook_de -> cpre handbook de */
function sourceName(uri: string): string {
  return uri.split("/").pop()!.replaceAll("_", " ");
}

export default function SourcesPanel({ sources }: { sources: SourceReference[] }) {
  if (sources.length === 0) return null;
  return (
    <details className="mt-6 border-y border-ink/15">
      <summary className="cursor-pointer py-3 font-semibold">Fundstellen ({sources.length})</summary>
      <ol className="divide-y divide-ink/15 border-t border-ink/15">
        {sources.map((s, i) => (
          <li key={s.chunk_id} className="py-3 text-sm leading-relaxed">
            <p className="font-semibold">
              [{i + 1}] {sourceName(s.source_uri)}
            </p>
            <p className="mt-1 text-ink/75">{s.excerpt}</p>
          </li>
        ))}
      </ol>
    </details>
  );
}
