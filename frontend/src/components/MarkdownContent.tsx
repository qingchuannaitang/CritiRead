"use client";

import { useMemo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface MarkdownContentProps {
  content: string;
}

const SUPERSCRIPT_MAP: Record<string, string> = {
  "0": "⁰",
  "1": "¹",
  "2": "²",
  "3": "³",
  "4": "⁴",
  "5": "⁵",
  "6": "⁶",
  "7": "⁷",
  "8": "⁸",
  "9": "⁹",
  "+": "⁺",
  "-": "⁻",
  "=": "⁼",
  "(": "⁽",
  ")": "⁾",
  n: "ⁿ",
  i: "ⁱ",
};

const GREEK_LATEX_MAP: Record<string, string> = {
  "\\alpha": "α",
  "\\beta": "β",
  "\\gamma": "γ",
  "\\delta": "δ",
  "\\epsilon": "ε",
  "\\theta": "θ",
  "\\lambda": "λ",
  "\\mu": "μ",
  "\\sigma": "σ",
  "\\tau": "τ",
  "\\omega": "ω",
  "\\pm": "±",
  "\\le": "≤",
  "\\leq": "≤",
  "\\ge": "≥",
  "\\geq": "≥",
  "\\times": "×",
  "\\approx": "≈",
  "\\neq": "≠",
};

function toSuperscript(raw: string): string {
  return raw
    .split("")
    .map((ch) => SUPERSCRIPT_MAP[ch] ?? ch)
    .join("");
}

function normalizeProseSegment(seg: string): string {
  let out = seg;

  // 1. Separate glued markdown headings mid-line (e.g. "protocols.### 客观事实核对")
  out = out.replace(
    /([^\n#`])(#{2,4}\s+(?:客观事实核对|概念校准|判断挑战|本次精读能力复盘|阶段[一二三]|Step\s*\d|三栏全景|稳健|核心|方法|对照|替代|终局|[\u4e00-\u9fff]))/g,
    "$1\n\n$2"
  );

  // 2. Fix CommonMark CJK punctuation boundary bold failures (**「...」**, **“...”**, **（...）**)
  // Inserting a zero-width space outside CJK punctuation inside **...** lets CommonMark parse strong cleanly.
  out = out.replace(
    /\*\*([「『“‘（【《][^*\n]+?[」』”’）】》])\*\*/g,
    "**\u200B$1\u200B**"
  );

  // 3. Lightweight inline LaTeX / superscript cleanup ($p$, $n$, $\alpha$, ^{148})
  out = out.replace(/\$([^$\n]{1,36})\$/g, (_match, expr: string) => {
    let cleaned = expr.trim();
    for (const [k, v] of Object.entries(GREEK_LATEX_MAP)) {
      cleaned = cleaned.split(k).join(v);
    }
    cleaned = cleaned.replace(/\^\{([0-9+\-=()ni]+)\}/g, (_m, g: string) =>
      toSuperscript(g)
    );
    if (/^[a-zA-Z]$/.test(cleaned)) {
      return `*${cleaned}*`;
    }
    return cleaned;
  });

  out = out.replace(/\^\{([0-9+\-=()ni]+)\}/g, (_m, g: string) =>
    toSuperscript(g)
  );

  return out;
}

export function normalizeChatMarkdown(raw: string): string {
  if (!raw) return "";
  // Split by fenced code blocks and inline code spans so code is never mutated
  const parts = raw.split(/(```[\s\S]*?```|`[^`\n]+`)/g);
  return parts
    .map((part, idx) => (idx % 2 === 1 ? part : normalizeProseSegment(part)))
    .join("");
}

export function MarkdownContent({ content }: MarkdownContentProps) {
  const normalized = useMemo(() => normalizeChatMarkdown(content), [content]);

  return (
    <div className="space-y-2.5 text-[13px] leading-relaxed text-[#1F1F1F]">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1 className="mt-3 text-[15px] font-semibold text-[#1F1F1F]">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="mt-3 text-[14px] font-semibold text-[#1F1F1F]">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="mt-3 inline-flex items-center rounded-full bg-[#E8EEF6]/80 px-2.5 py-0.5 text-xs font-semibold text-[#1F1F1F]">
              {children}
            </h3>
          ),
          p: ({ children }) => (
            <p className="leading-[1.7] text-[#1F1F1F]">{children}</p>
          ),
          strong: ({ children }) => (
            <strong className="font-semibold text-[#1F1F1F]">{children}</strong>
          ),
          ul: ({ children }) => (
            <ul className="list-disc space-y-1 pl-5 text-[#1F1F1F]">
              {children}
            </ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal space-y-1 pl-5 text-[#1F1F1F]">
              {children}
            </ol>
          ),
          li: ({ children }) => <li className="leading-[1.65]">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote className="rounded-r-xl border-l-2 border-[#8FA8C8] bg-[#F4F6F9] px-3.5 py-2 text-xs text-[#5F6368]">
              {children}
            </blockquote>
          ),
          code: ({ className, children }) => {
            const isBlock = Boolean(className);
            if (isBlock) {
              return (
                <code className="block overflow-x-auto rounded-xl bg-[#F4F6F9] p-3 font-mono text-xs text-[#1F1F1F]">
                  {children}
                </code>
              );
            }
            return (
              <code className="rounded-md bg-[#F0F4F9] px-1.5 py-0.5 font-mono text-[12px] text-[#1F1F1F]">
                {children}
              </code>
            );
          },
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto rounded-xl bg-[#F7F9FC] ring-1 ring-black/[0.06]">
              <table className="w-full border-collapse text-left text-xs">
                {children}
              </table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-[#EDF2F8] text-[#1F1F1F]">{children}</thead>
          ),
          th: ({ children }) => (
            <th className="px-3 py-2 font-semibold">{children}</th>
          ),
          td: ({ children }) => (
            <td className="border-t border-black/[0.05] px-3 py-2 align-top text-[#1F1F1F]">
              {children}
            </td>
          ),
          hr: () => <hr className="my-3 border-black/[0.06]" />,
        }}
      >
        {normalized}
      </ReactMarkdown>
    </div>
  );
}
