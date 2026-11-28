"use client";

import { useState } from "react";
import {
  Bot,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  FileText,
  Pencil,
  RotateCcw,
  User,
  X,
} from "lucide-react";
import { MarkdownRenderer } from "@/components/MarkdownRenderer";
import type { AttachmentInfo, MessageInfo } from "@/types/workspace";

interface MessageItemProps {
  message: MessageInfo;
  attachmentsById: Record<string, AttachmentInfo>;
  isStreaming: boolean;
  onEditResend: (messageId: string, newContent: string) => Promise<void>;
  onRegenerate: (messageId: string) => Promise<void>;
}

function formatTime(iso: string | null): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

export function MessageItem({
  message,
  attachmentsById,
  isStreaming,
  onEditResend,
  onRegenerate,
}: MessageItemProps) {
  const [copied, setCopied] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(message.content);
  const [sourcesOpen, setSourcesOpen] = useState(false);

  const isUser = message.role === "user";

  async function handleCopy() {
    await navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  async function handleSaveEdit() {
    if (!draft.trim()) return;
    setEditing(false);
    await onEditResend(message.id, draft.trim());
  }

  return (
    <div
      className={`group flex gap-3.5 rounded-2xl px-4 py-4 transition ${
        isUser
          ? "bg-zinc-100/80 dark:bg-zinc-900/70"
          : "bg-white/60 dark:bg-zinc-950/30"
      }`}
    >
      <div
        className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
          isUser
            ? "bg-zinc-800 text-white dark:bg-zinc-700"
            : "bg-indigo-600/15 text-indigo-600 ring-1 ring-indigo-500/30 dark:text-indigo-400"
        }`}
      >
        {isUser ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
      </div>

      <div className="min-w-0 flex-1 space-y-2">
        {/* Header line */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500 dark:text-zinc-400">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-zinc-800 dark:text-zinc-200">
              {isUser ? "You" : "AI Assistant"}
            </span>
            {!isUser && message.model_id && (
              <span className="rounded-md bg-zinc-200/80 px-2 py-0.5 font-mono text-[11px] text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                {message.model_id}
              </span>
            )}
            {message.edited_at && (
              <span className="italic text-zinc-400">(edited)</span>
            )}
            {message.status === "stopped" && (
              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] text-amber-600 dark:text-amber-400">
                Stopped
              </span>
            )}
            {message.status === "error" && (
              <span className="rounded bg-red-500/15 px-1.5 py-0.5 text-[11px] text-red-600 dark:text-red-400">
                Error
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {!isUser &&
              (message.input_tokens !== null || message.output_tokens !== null) && (
                <span className="font-mono text-[11px]">
                  {message.input_tokens ?? "?"} in / {message.output_tokens ?? "?"} out
                </span>
              )}
            <span>{formatTime(message.created_at)}</span>
          </div>
        </div>

        {/* Attached files on user turn */}
        {isUser && message.attachment_ids.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {message.attachment_ids.map((aid) => {
              const att = attachmentsById[aid];
              return (
                <span
                  key={aid}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 bg-white px-2.5 py-1 text-xs text-zinc-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300"
                >
                  <FileText className="h-3.5 w-3.5 text-indigo-500" />
                  {att ? att.original_filename : aid.slice(0, 8)}
                </span>
              );
            })}
          </div>
        )}

        {/* Message body or editor */}
        {editing ? (
          <div className="space-y-2">
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={3}
              className="w-full rounded-xl border border-zinc-300 bg-white p-3 text-sm text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setDraft(message.content);
                  setEditing(false);
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-zinc-300 px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
              >
                <X className="h-3.5 w-3.5" /> Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleSaveEdit()}
                className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
              >
                <Check className="h-3.5 w-3.5" /> Save &amp; Resend
              </button>
            </div>
          </div>
        ) : isUser ? (
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-zinc-900 dark:text-zinc-100">
            {message.content}
          </p>
        ) : (
          <div>
            {message.content ? (
              <MarkdownRenderer content={message.content} />
            ) : message.status === "streaming" ? (
              <span className="inline-block h-4 w-2 animate-pulse rounded-sm bg-indigo-500" />
            ) : null}

            {message.status === "error" && message.error_detail && (
              <p className="mt-2 rounded-lg border border-red-500/30 bg-red-500/10 p-2.5 font-mono text-xs text-red-600 dark:text-red-300">
                {message.error_detail}
              </p>
            )}
          </div>
        )}

        {/* RAG Document Citations */}
        {!isUser && message.citations && message.citations.length > 0 && (
          <div className="pt-1">
            <button
              type="button"
              onClick={() => setSourcesOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-zinc-100/80 px-2.5 py-1 text-xs font-medium text-zinc-700 transition hover:bg-zinc-200/80 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
            >
              <FileText className="h-3.5 w-3.5 text-indigo-500" />
              {message.citations.length} Document Reference
              {message.citations.length > 1 ? "s" : ""}
              {sourcesOpen ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </button>

            {sourcesOpen && (
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {message.citations.map((cit, idx) => (
                  <div
                    key={`${cit.chunk_id}-${idx}`}
                    className="rounded-lg border border-zinc-200 bg-zinc-50 p-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-900/70"
                  >
                    <div className="flex items-center justify-between gap-2 font-medium text-zinc-800 dark:text-zinc-200">
                      <span className="truncate">{cit.filename}</span>
                      <span className="shrink-0 font-mono text-[11px] text-zinc-500">
                        #{cit.chunk_index} ({Math.round(cit.score * 100)}%)
                      </span>
                    </div>
                    {cit.section && (
                      <p className="mt-0.5 text-[11px] text-indigo-500">
                        {cit.section}
                      </p>
                    )}
                    <p className="mt-1 line-clamp-3 text-zinc-600 dark:text-zinc-400">
                      {cit.excerpt}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Action toolbar */}
        {!editing && (
          <div className="flex items-center gap-1 pt-1 opacity-75 transition group-hover:opacity-100">
            <button
              type="button"
              onClick={() => void handleCopy()}
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-zinc-500 transition hover:bg-zinc-200/70 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-500" /> Copied
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" /> Copy
                </>
              )}
            </button>

            {isUser && !isStreaming && (
              <button
                type="button"
                onClick={() => {
                  setDraft(message.content);
                  setEditing(true);
                }}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-zinc-500 transition hover:bg-zinc-200/70 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
              >
                <Pencil className="h-3.5 w-3.5" /> Edit
              </button>
            )}

            {!isUser && !isStreaming && (
              <button
                type="button"
                onClick={() => void onRegenerate(message.id)}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-zinc-500 transition hover:bg-zinc-200/70 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Regenerate
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
