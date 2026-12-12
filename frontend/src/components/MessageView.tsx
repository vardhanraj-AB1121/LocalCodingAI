"use client";

import { Children, isValidElement, useState, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { Bot, Check, Copy, UserRound } from "lucide-react";
import type { ChatMessage } from "@/lib/types";

function plainText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(plainText).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) {
    return plainText(node.props.children);
  }
  return "";
}

function CodeBlock({ children }: { children: ReactNode }) {
  const [copied, setCopied] = useState(false);
  const source = plainText(children).replace(/\n$/, "");
  const code = Children.toArray(children).find(isValidElement);
  const className =
    code && isValidElement<{ className?: string }>(code)
      ? code.props.className ?? ""
      : "";
  const language = className.match(/language-([\w+-]+)/)?.[1] ?? "code";

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="code-panel">
      <div className="code-toolbar">
        <span>{language}</span>
        <button className="icon-text-button" onClick={copyCode} type="button">
          {copied ? <Check size={14} /> : <Copy size={14} />}
          {copied ? "Copied" : "Copy code"}
        </button>
      </div>
      <pre>{children}</pre>
    </div>
  );
}

export default function MessageView({
  message,
  isStreaming = false,
}: {
  message: ChatMessage;
  isStreaming?: boolean;
}) {
  const assistant = message.role === "assistant";
  return (
    <article className={`message-row ${assistant ? "assistant-row" : "user-row"}`}>
      <div className={`avatar ${assistant ? "ai-avatar" : "user-avatar"}`}>
        {assistant ? <Bot size={18} /> : <UserRound size={18} />}
      </div>
      <div className="message-column">
        <div className="message-author">{assistant ? "LocalCodingAI" : "You"}</div>
        <div className={`message-content ${assistant ? "markdown-body" : "user-message"}`}>
          {assistant ? (
            message.content ? (
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                rehypePlugins={[rehypeHighlight]}
                components={{
                  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
                  a: ({ children, ...props }) => (
                    <a {...props} target="_blank" rel="noopener noreferrer">
                      {children}
                    </a>
                  ),
                  // Never auto-fetch remote images from model-generated Markdown.
                  img: ({ alt }) => <em>[Image omitted: {alt ?? "remote image"}]</em>,
                }}
              >
                {message.content}
              </ReactMarkdown>
            ) : isStreaming ? (
              <span className="typing-dots" aria-label="Generating response">
                <i /> <i /> <i />
              </span>
            ) : null
          ) : (
            message.content
          )}
          {assistant && isStreaming && message.content && (
            <span className="stream-cursor" aria-hidden="true" />
          )}
        </div>
      </div>
    </article>
  );
}
