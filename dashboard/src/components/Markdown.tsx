import { Fragment, useState, type ReactNode } from "react";
import { Check, Copy, Terminal } from "lucide-react";
import { useToast } from "./Overlays";

interface CodeBlockProps {
  lang: string;
  code: string;
}

const KEYWORDS = new Set([
  "const", "let", "var", "function", "return", "if", "else", "for", "while", "switch", "case",
  "break", "continue", "import", "export", "from", "default", "class", "extends", "new", "try",
  "catch", "finally", "throw", "async", "await", "type", "interface", "enum", "true", "false",
  "null", "undefined", "def", "None", "True", "False", "lambda", "with", "as", "pass", "yield",
  "in", "not", "and", "or", "is", "elif", "SELECT", "FROM", "WHERE", "INSERT", "UPDATE", "DELETE",
  "JOIN", "ORDER", "BY", "LIMIT", "CREATE", "TABLE", "fn", "pub", "struct", "impl", "match", "mut",
  "sudo", "cd", "ls", "git", "npm", "npx", "pip", "python", "python3", "uvicorn", "curl", "echo",
]);

function highlightLine(line: string, lang: string): ReactNode[] {
  const lower = lang.toLowerCase();
  const isShell = lower === "sh" || lower === "bash" || lower === "zsh" || lower === "shell";
  const tokenRe =
    /(\/\/.*$|#.*$|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g;

  const out: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  let idx = 0;

  while ((m = tokenRe.exec(line)) !== null) {
    if (m.index > last) {
      out.push(line.slice(last, m.index));
    }
    const tok = m[0];
    if (tok.startsWith("//") || (tok.startsWith("#") && (isShell || lower === "py" || lower === "python" || lower === "yaml" || lower === "toml" || lower === ""))) {
      out.push(<span key={idx++} className="tok-comment">{tok}</span>);
    } else if (tok.startsWith('"') || tok.startsWith("'") || tok.startsWith("`")) {
      out.push(<span key={idx++} className="tok-string">{tok}</span>);
    } else if (/^\d/.test(tok)) {
      out.push(<span key={idx++} className="tok-num">{tok}</span>);
    } else if (KEYWORDS.has(tok)) {
      out.push(<span key={idx++} className="tok-kw">{tok}</span>);
    } else if (line[m.index + tok.length] === "(") {
      out.push(<span key={idx++} className="tok-fn">{tok}</span>);
    } else {
      out.push(tok);
    }
    last = m.index + tok.length;
  }
  if (last < line.length) out.push(line.slice(last));
  return out.length ? out : [" "];
}

function CodeBlock({ lang, code }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);
  const { toast } = useToast();
  const cleanLang = lang.trim() || "text";
  const isTerm = ["sh", "bash", "zsh", "shell", "console"].includes(cleanLang.toLowerCase());

  const copy = () => {
    navigator.clipboard.writeText(code).then(() => {
      setCopied(true);
      toast("Code copied to clipboard", "success");
      window.setTimeout(() => setCopied(false), 1800);
    });
  };

  const lines = code.replace(/\n$/, "").split("\n");

  return (
    <div className={`md-code ${isTerm ? "is-term" : ""}`}>
      <div className="md-code-head">
        <span className="md-code-lang">
          {isTerm && <Terminal size={12} />}
          {cleanLang}
        </span>
        <button type="button" className="md-copy" onClick={copy}>
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>
        <code>
          {lines.map((line, i) => (
            <div key={i} className="code-line">
              {highlightLine(line, cleanLang)}
            </div>
          ))}
        </code>
      </pre>
    </div>
  );
}

function renderInline(text: string): ReactNode[] {
  const re =
    /(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|~~[^~]+~~|\*[^*\n]+\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\))/g;
  const out: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;

  while ((m = re.exec(text)) !== null) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("`")) {
      out.push(<code key={k++} className="md-inline-code">{tok.slice(1, -1)}</code>);
    } else if (tok.startsWith("**") || tok.startsWith("__")) {
      out.push(<strong key={k++}>{tok.slice(2, -2)}</strong>);
    } else if (tok.startsWith("~~")) {
      out.push(<del key={k++}>{tok.slice(2, -2)}</del>);
    } else if (tok.startsWith("*")) {
      out.push(<em key={k++}>{tok.slice(1, -1)}</em>);
    } else if (m[2] && m[3]) {
      out.push(
        <a key={k++} href={m[3]} target="_blank" rel="noreferrer">
          {m[2]}
        </a>,
      );
    }
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

type Block =
  | { type: "code"; lang: string; code: string }
  | { type: "heading"; level: number; text: string }
  | { type: "hr" }
  | { type: "quote"; lines: string[] }
  | { type: "ul"; items: string[] }
  | { type: "ol"; items: string[] }
  | { type: "table"; headers: string[]; rows: string[][] }
  | { type: "p"; lines: string[] };

function parseMarkdown(src: string): Block[] {
  const lines = src.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;

  const isTableSep = (line: string) => /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(line);
  const splitRow = (line: string) =>
    line
      .trim()
      .replace(/^\|/, "")
      .replace(/\|$/, "")
      .split("|")
      .map((c) => c.trim());

  while (i < lines.length) {
    const line = lines[i];

    // Blank line
    if (!line.trim()) {
      i++;
      continue;
    }

    // Fenced code block (tolerates unclosed fence during streaming)
    const fence = line.match(/^```([\w.+-]*)\s*$/);
    if (fence) {
      const lang = fence[1] || "";
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !/^```\s*$/.test(lines[i])) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      blocks.push({ type: "code", lang, code: codeLines.join("\n") });
      continue;
    }

    // Heading
    const head = line.match(/^(#{1,4})\s+(.+)$/);
    if (head) {
      blocks.push({ type: "heading", level: head[1].length, text: head[2] });
      i++;
      continue;
    }

    // Horizontal rule
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
      blocks.push({ type: "hr" });
      i++;
      continue;
    }

    // Table
    if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const headers = splitRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        rows.push(splitRow(lines[i]));
        i++;
      }
      blocks.push({ type: "table", headers, rows });
      continue;
    }

    // Blockquote
    if (/^\s*>\s?/.test(line)) {
      const qLines: string[] = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        qLines.push(lines[i].replace(/^\s*>\s?/, ""));
        i++;
      }
      blocks.push({ type: "quote", lines: qLines });
      continue;
    }

    // Unordered list
    if (/^\s*[-*•]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*•]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*•]\s+/, ""));
        i++;
      }
      blocks.push({ type: "ul", items });
      continue;
    }

    // Ordered list
    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
        i++;
      }
      blocks.push({ type: "ol", items });
      continue;
    }

    // Paragraph
    const pLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^```/.test(lines[i]) &&
      !/^#{1,4}\s+/.test(lines[i]) &&
      !/^\s*[-*•]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !/^\s*>\s?/.test(lines[i])
    ) {
      pLines.push(lines[i]);
      i++;
    }
    blocks.push({ type: "p", lines: pLines });
  }

  return blocks;
}

export function Markdown({ text, streaming = false }: { text: string; streaming?: boolean }) {
  const blocks = parseMarkdown(text);

  if (blocks.length === 0) {
    return streaming ? <p className="md-p"><span className="caret" aria-hidden="true" /></p> : null;
  }

  return (
    <div className="md-body">
      {blocks.map((b, idx) => {
        const isLast = idx === blocks.length - 1;
        const caret = isLast && streaming ? <span className="caret" aria-hidden="true" /> : null;

        switch (b.type) {
          case "code":
            return <CodeBlock key={idx} lang={b.lang} code={b.code} />;
          case "heading": {
            const Tag = (`h${Math.min(4, b.level + 1)}` as "h2" | "h3" | "h4" | "h5");
            return (
              <Tag key={idx} className={`md-h md-h${b.level}`}>
                {renderInline(b.text)}
                {caret}
              </Tag>
            );
          }
          case "hr":
            return <hr key={idx} className="md-hr" />;
          case "quote":
            return (
              <blockquote key={idx} className="md-quote">
                {b.lines.map((l, j) => (
                  <p key={j}>{renderInline(l)}</p>
                ))}
              </blockquote>
            );
          case "ul":
            return (
              <ul key={idx} className="md-list">
                {b.items.map((it, j) => (
                  <li key={j}>
                    {renderInline(it)}
                    {isLast && j === b.items.length - 1 ? caret : null}
                  </li>
                ))}
              </ul>
            );
          case "ol":
            return (
              <ol key={idx} className="md-list">
                {b.items.map((it, j) => (
                  <li key={j}>
                    {renderInline(it)}
                    {isLast && j === b.items.length - 1 ? caret : null}
                  </li>
                ))}
              </ol>
            );
          case "table":
            return (
              <div key={idx} className="md-table-wrap">
                <table className="md-table">
                  <thead>
                    <tr>
                      {b.headers.map((h, j) => (
                        <th key={j}>{renderInline(h)}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {b.rows.map((r, ri) => (
                      <tr key={ri}>
                        {r.map((cell, ci) => (
                          <td key={ci}>{renderInline(cell)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case "p":
            return (
              <p key={idx} className="md-p">
                {b.lines.map((l, j) => (
                  <Fragment key={j}>
                    {j > 0 && <br />}
                    {renderInline(l)}
                  </Fragment>
                ))}
                {caret}
              </p>
            );
        }
      })}
    </div>
  );
}
