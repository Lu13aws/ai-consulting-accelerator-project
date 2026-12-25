import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

const components: Components = {
  // Wide tables scroll inside their box instead of running over its edge.
  table: ({ node, ...props }) => {
    void node;
    return (
      <div className="my-6 overflow-x-auto">
        <table {...props} className="my-0" />
      </div>
    );
  },
};

/** The app answers in German or English; the browser needs to know which to hyphenate correctly. */
function guessLang(text: string): "de" | "en" {
  return /[äöüß]|\b(und|der|die|das|nicht)\b/i.test(text) ? "de" : "en";
}

export default function Markdown({ children }: { children: string }) {
  return (
    <div
      lang={guessLang(children)}
      className="prose max-w-none break-words text-ink prose-headings:font-display prose-headings:font-semibold prose-headings:tracking-tight prose-headings:text-ink prose-h1:text-xl prose-h2:mt-8 prose-h2:text-xl prose-h3:text-base prose-strong:text-ink prose-a:text-data prose-th:text-ink prose-td:hyphens-auto prose-th:hyphens-auto [&>*:first-child]:mt-0 [&>*:last-child]:mb-0 prose-li:marker:text-ink/60"
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {children}
      </ReactMarkdown>
    </div>
  );
}
