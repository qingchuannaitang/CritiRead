"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface MarkdownContentProps {
  content: string;
}

export function MarkdownContent({ content }: MarkdownContentProps) {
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
        {content}
      </ReactMarkdown>
    </div>
  );
}
