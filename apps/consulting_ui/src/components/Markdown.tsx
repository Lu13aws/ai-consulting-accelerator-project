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
      className="prose prose-sm prose-invert max-w-none break-words text-slate-300 prose-td:hyphens-auto prose-th:hyphens-auto"
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {children}
      </ReactMarkdown>
    </div>
  );
}
