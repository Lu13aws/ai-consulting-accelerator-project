import type { CaseStatus } from "@/lib/api";

const STEPS = ["Eingang", "Klärung", "Backlog", "Übergabe"];
const CURRENT: Record<CaseStatus, number> = { clarify: 1, backlog: 2, approved: 3 };

/** Progress as the bridge of the website: one arch per step, a human approval on two of its piers. */
export default function Bridge({ status, handedOver }: { status: CaseStatus; handedOver: boolean }) {
  const current = CURRENT[status] + (handedOver ? 1 : 0);
  const x = (n: number) => n * 100;
  return (
    <div>
      <svg viewBox="0 0 400 34" preserveAspectRatio="none" aria-hidden="true" className="h-14 w-full overflow-visible sm:h-24">
        {STEPS.map((name, n) => (
          <path
            key={name}
            d={`M${x(n)} 0H${x(n + 1)}M${x(n)} 34V0M${x(n + 1)} 34V0M${x(n)} 34C${x(n)} -4 ${x(n + 1)} -4 ${x(n + 1)} 34`}
            fill="none"
            strokeWidth={n < current ? 3 : 1.5}
            strokeDasharray={n < current ? undefined : "4 5"}
            className={n < current ? "stroke-data" : "stroke-ink/40"}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </svg>
      <ol className="mt-3 grid grid-cols-4 text-sm sm:text-base">
        {STEPS.map((name, n) => (
          <li key={name} aria-current={n === current ? "step" : undefined} className="relative text-center">
            <span className={`font-display font-semibold ${n === current ? "text-data" : n < current ? "" : "text-ink/65"}`}>
              <span className="hidden sm:inline">{n + 1}. </span>
              {name}
            </span>
            {n >= 2 && (
              <span className={`absolute left-0 top-7 hidden -translate-x-1/2 whitespace-nowrap text-sm sm:block ${n <= current ? "" : "text-ink/65"}`}>
                Freigabe {n - 1}
                {n <= current ? " erteilt" : ""}
              </span>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
