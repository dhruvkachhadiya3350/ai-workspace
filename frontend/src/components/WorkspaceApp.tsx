"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ChevronDown,
  Cpu,
  ExternalLink,
  Eye,
  FileText,
  Image as ImageIcon,
  Loader2,
  Menu,
  Moon,
  Paperclip,
  RefreshCw,
  Send,
  Sparkles,
  Square,
  Sun,
  Trash2,
  Zap,
} from "lucide-react";
import { AuthScreen } from "@/components/AuthScreen";
import { MessageItem } from "@/components/MessageItem";
import { ModelSelectorModal } from "@/components/ModelSelectorModal";
import { SettingsModal } from "@/components/SettingsModal";
import { Sidebar } from "@/components/Sidebar";
import { UsageModal } from "@/components/UsageModal";
import { useTheme } from "@/hooks/useTheme";
import {
  createConversation,
  createProject,
  deleteAttachment,
  deleteConversation,
  deleteProject,
  fetchConversationDetail,
  fetchConversations,
  fetchModels,
  fetchProjects,
  getAttachmentDownloadUrl,
  getAuthMe,
  logoutUser,
  patchConversation,
  patchModel,
  reindexAttachment,
  streamConversationSse,
  syncModels,
  updateUserSettings,
  uploadAttachment,
} from "@/services/api";
import type {
  AttachmentInfo,
  AuthSessionState,
  ConversationInfo,
  MessageInfo,
  ModelInfo,
  ProjectInfo,
  UserProfile,
} from "@/types/workspace";

const STARTER_PROMPTS = [
  {
    title: "Compare Architecture Trade-offs",
    prompt:
      "Compare event-driven microservices vs modular monoliths for an enterprise AI backend, with a summary table.",
  },
  {
    title: "Analyze Uploaded Documents",
    prompt:
      "Summarize the key findings from my attached documents and cite specific sections.",
  },
  {
    title: "Debug & Explain Code",
    prompt:
      "Review attached source code files for edge cases, security risks, and performance improvements.",
  },
  {
    title: "Extract Structured CSV Insights",
    prompt:
      "Analyze the attached CSV/XLSX data and highlight trends, anomalies, and summary metrics.",
  },
];

export function WorkspaceApp() {
  const { theme, setTheme, toggleTheme } = useTheme("dark");

  // Auth state
  const [authState, setAuthState] = useState<AuthSessionState | null>(null);
  const [booting, setBooting] = useState(true);

  // Core workspace collections
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [conversations, setConversations] = useState<ConversationInfo[]>([]);

  // Active selection & chat state
  const [activeConversationId, setActiveConversationId] = useState<string | null>(
    null
  );
  const [activeModelId, setActiveModelId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageInfo[]>([]);
  const [attachments, setAttachments] = useState<AttachmentInfo[]>([]);
  const [pendingAttachmentIds, setPendingAttachmentIds] = useState<string[]>([]);

  // Filters & UI controls
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [modelModalOpen, setModelModalOpen] = useState(false);
  const [settingsModalOpen, setSettingsModalOpen] = useState(false);
  const [usageModalOpen, setUsageModalOpen] = useState(false);
  const [syncingModels, setSyncingModels] = useState(false);

  // Composer & stream controls
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  const activeModel = useMemo(
    () => models.find((m) => m.model_id === activeModelId) ?? null,
    [models, activeModelId]
  );

  const attachmentsById = useMemo(() => {
    const map: Record<string, AttachmentInfo> = {};
    for (const att of attachments) map[att.id] = att;
    return map;
  }, [attachments]);

  const scrollToBottom = useCallback(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  const loadWorkspaceData = useCallback(
    async (user: UserProfile | null) => {
      const [modelResp, projResp, convoResp] = await Promise.all([
        fetchModels({ include_unavailable: true }).catch((err) => {
          setErrorBanner(
            err instanceof Error
              ? err.message
              : "Failed to load models from backend."
          );
          return {
            models: [],
            count: 0,
            providers: [],
          };
        }),
        fetchProjects().catch(() => ({ projects: [] })),
        fetchConversations().catch(() => ({ conversations: [] })),
      ]);

      setModels(modelResp.models);
      setProjects(projResp.projects);
      setConversations(convoResp.conversations);

      const firstEnabledChat = modelResp.models.find(
        (m) => m.availability_status === "available" && m.supports_chat && m.is_enabled
      );
      setActiveModelId(
        (prev) =>
          prev ??
          user?.default_model_id ??
          firstEnabledChat?.model_id ??
          null
      );

      if (user?.preferences?.theme) {
        setTheme(user.preferences.theme);
      }
    },
    [setTheme]
  );

  useEffect(() => {
    let mounted = true;
    getAuthMe()
      .then(async (session) => {
        if (!mounted) return;
        setAuthState(session);
        if (session.authenticated) {
          await loadWorkspaceData(session.user);
        }
      })
      .catch((err) => {
        if (!mounted) return;
        setErrorBanner(
          err instanceof Error
            ? `${err.message}. Check that Flask backend is running on port 5000.`
            : "Failed to initialize session."
        );
      })
      .finally(() => {
        if (mounted) setBooting(false);
      });
    return () => {
      mounted = false;
    };
  }, [loadWorkspaceData]);

  // Reload conversation list when search or project filter changes
  useEffect(() => {
    if (!authState?.authenticated) return;
    const handle = setTimeout(() => {
      void fetchConversations({
        q: searchQuery || undefined,
        project_id: selectedProjectId || undefined,
      })
        .then((res) => setConversations(res.conversations))
        .catch(() => { });
    }, 200);
    return () => clearTimeout(handle);
  }, [authState?.authenticated, searchQuery, selectedProjectId]);

  useEffect(() => {
    scrollToBottom();
  }, [messages.length, scrollToBottom]);

  async function refreshConversationsList() {
    const res = await fetchConversations({
      q: searchQuery || undefined,
      project_id: selectedProjectId || undefined,
    });
    setConversations(res.conversations);
  }

  async function handleSelectConversation(convoId: string) {
    setErrorBanner(null);
    setActiveConversationId(convoId);
    setPendingAttachmentIds([]);
    try {
      const detail = await fetchConversationDetail(convoId);
      setMessages(detail.messages);
      setAttachments(detail.attachments);
      if (detail.conversation.active_model_id) {
        setActiveModelId(detail.conversation.active_model_id);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to load conversation."
      );
    }
  }

  function handleNewChat() {
    abortRef.current?.abort();
    setIsStreaming(false);
    setActiveConversationId(null);
    setMessages([]);
    setAttachments([]);
    setPendingAttachmentIds([]);
    setErrorBanner(null);
  }

  async function ensureConversation(): Promise<string> {
    if (activeConversationId) return activeConversationId;
    const { conversation } = await createConversation({
      project_id: selectedProjectId,
      model_id: activeModelId,
    });
    setActiveConversationId(conversation.id);
    setConversations((prev) => [conversation, ...prev]);
    return conversation.id;
  }

  async function handleModelChange(modelId: string) {
    setActiveModelId(modelId);
    if (activeConversationId) {
      try {
        await patchConversation(activeConversationId, {
          active_model_id: modelId,
        });
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : "Failed to switch model."
        );
      }
    }
  }

  async function handleFilesSelected(files: FileList | File[]) {
    const list = Array.from(files);
    if (list.length === 0) return;

    setUploadingFile(true);
    setErrorBanner(null);
    try {
      const convoId = await ensureConversation();
      for (const file of list) {
        const { attachment } = await uploadAttachment(convoId, file);
        setAttachments((prev) => [...prev, attachment]);
        setPendingAttachmentIds((prev) => [...prev, attachment.id]);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "File upload failed."
      );
    } finally {
      setUploadingFile(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function runSseTurn(
    targetConversationId: string,
    path: string,
    method: "POST" | "PATCH",
    body: Record<string, unknown>,
    optimisticUserId?: string
  ) {
    const controller = new AbortController();
    abortRef.current = controller;
    setIsStreaming(true);
    setErrorBanner(null);

    let streamedAssistantId: string | null = null;

    try {
      await streamConversationSse(path, method, body, controller.signal, {
        onStart(data) {
          streamedAssistantId = data.assistant_message_id;
          setMessages((prev) => {
            const withoutTemp = optimisticUserId
              ? prev.map((m) =>
                m.id === optimisticUserId
                  ? { ...m, id: data.user_message_id }
                  : m
              )
              : prev;
            return [
              ...withoutTemp,
              {
                id: data.assistant_message_id,
                conversation_id: targetConversationId,
                role: "assistant",
                content: "",
                model_id: data.model_id,
                input_tokens: null,
                output_tokens: null,
                attachment_ids: [],
                citations: [],
                status: "streaming",
                error_detail: null,
                created_at: data.created_at,
                edited_at: null,
              },
            ];
          });
        },
        onSources(data) {
          if (!streamedAssistantId) return;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === streamedAssistantId
                ? { ...m, citations: data.citations }
                : m
            )
          );
        },
        onDelta(data) {
          if (!streamedAssistantId) return;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === streamedAssistantId
                ? { ...m, content: m.content + data.text }
                : m
            )
          );
        },
        onMetadata(data) {
          if (!streamedAssistantId) return;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === streamedAssistantId
                ? {
                  ...m,
                  input_tokens: data.input_tokens,
                  output_tokens: data.output_tokens,
                }
                : m
            )
          );
        },
        onTitle(data) {
          setConversations((prev) =>
            prev.map((c) =>
              c.id === targetConversationId ? { ...c, title: data.title } : c
            )
          );
        },
        onDone() {
          if (!streamedAssistantId) return;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === streamedAssistantId ? { ...m, status: "completed" } : m
            )
          );
        },
        onError(data) {
          const msg = data.code ? `[${data.code}] ${data.error}` : data.error;
          setErrorBanner(msg);
          if (streamedAssistantId) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === streamedAssistantId
                  ? { ...m, status: "error", error_detail: msg }
                  : m
              )
            );
          }
        },
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        if (streamedAssistantId) {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === streamedAssistantId ? { ...m, status: "stopped" } : m
            )
          );
        }
      } else {
        setErrorBanner(
          err instanceof Error ? err.message : "Streaming request failed."
        );
      }
    } finally {
      setIsStreaming(false);
      abortRef.current = null;
      void refreshConversationsList().catch((err) => {
        setErrorBanner((prev) =>
          prev ??
          (err instanceof Error
            ? `${err.message}. Check that Flask backend is running on port 5000.`
            : "Failed to refresh conversation list.")
        );
      });
    }
  }

  async function handleSendPrompt(textOverride?: string) {
    const content = (textOverride ?? input).trim();
    if (!content || isStreaming) return;

    setInput("");
    const attachmentIdsToSend = [...pendingAttachmentIds];
    setPendingAttachmentIds([]);

    try {
      const convoId = await ensureConversation();
      const tempId = `temp-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        {
          id: tempId,
          conversation_id: convoId,
          role: "user",
          content,
          model_id: null,
          input_tokens: null,
          output_tokens: null,
          attachment_ids: attachmentIdsToSend,
          citations: [],
          status: "completed",
          error_detail: null,
          created_at: new Date().toISOString(),
          edited_at: null,
        },
      ]);

      await runSseTurn(
        convoId,
        `/api/conversations/${convoId}/messages`,
        "POST",
        {
          content,
          model_id: activeModelId,
          attachment_ids: attachmentIdsToSend,
          use_rag: true,
        },
        tempId
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to send message."
      );
    }
  }

  async function handleRegenerate(assistantMsgId: string) {
    if (!activeConversationId || isStreaming) return;
    const idx = messages.findIndex((m) => m.id === assistantMsgId);
    if (idx !== -1) {
      setMessages((prev) => prev.slice(0, idx));
    }
    await runSseTurn(
      activeConversationId,
      `/api/conversations/${activeConversationId}/messages/${assistantMsgId}/regenerate`,
      "POST",
      { model_id: activeModelId, use_rag: true }
    );
  }

  async function handleEditResend(userMsgId: string, newContent: string) {
    if (!activeConversationId || isStreaming) return;
    const idx = messages.findIndex((m) => m.id === userMsgId);
    if (idx !== -1) {
      setMessages((prev) =>
        prev
          .slice(0, idx + 1)
          .map((m) =>
            m.id === userMsgId
              ? { ...m, content: newContent, edited_at: new Date().toISOString() }
              : m
          )
      );
    }
    await runSseTurn(
      activeConversationId,
      `/api/conversations/${activeConversationId}/messages/${userMsgId}`,
      "PATCH",
      { content: newContent, model_id: activeModelId, use_rag: true }
    );
  }

  if (booting) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-zinc-50 dark:bg-zinc-950">
        <Loader2 className="h-7 w-7 animate-spin text-indigo-500" />
      </div>
    );
  }

  if (authState && authState.auth_enabled && !authState.authenticated) {
    return (
      <AuthScreen
        onAuthenticated={(user) => {
          setAuthState({ authenticated: true, auth_enabled: true, user });
          void loadWorkspaceData(user);
        }}
      />
    );
  }

  return (
    <div
      className="flex h-screen overflow-hidden bg-zinc-50 text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100"
      onDragOver={(e) => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragActive(false);
        if (e.dataTransfer.files.length > 0) {
          void handleFilesSelected(e.dataTransfer.files);
        }
      }}
    >
      <Sidebar
        open={sidebarOpen}
        conversations={conversations}
        activeConversationId={activeConversationId}
        projects={projects}
        selectedProjectId={selectedProjectId}
        searchQuery={searchQuery}
        user={authState?.user ?? null}
        authEnabled={Boolean(authState?.auth_enabled)}
        onCloseMobile={() => setSidebarOpen(false)}
        onNewChat={handleNewChat}
        onSearchChange={setSearchQuery}
        onSelectConversation={(id) => void handleSelectConversation(id)}
        onDeleteConversation={(id) => {
          void deleteConversation(id)
            .then(() => {
              setConversations((prev) => prev.filter((c) => c.id !== id));
              if (activeConversationId === id) handleNewChat();
            })
            .catch((err) =>
              setErrorBanner(
                err instanceof Error
                  ? err.message
                  : "Failed to delete conversation."
              )
            );
        }}
        onSelectProject={setSelectedProjectId}
        onCreateProject={async (name) => {
          const { project } = await createProject({ name });
          setProjects((prev) => [project, ...prev]);
        }}
        onDeleteProject={async (id) => {
          await deleteProject(id);
          setProjects((prev) => prev.filter((p) => p.id !== id));
          if (selectedProjectId === id) setSelectedProjectId(null);
        }}
        onOpenSettings={() => setSettingsModalOpen(true)}
        onOpenUsage={() => setUsageModalOpen(true)}
        onLogout={async () => {
          await logoutUser();
          setAuthState({ authenticated: false, auth_enabled: true, user: null });
          handleNewChat();
        }}
      />

      {/* Main Column */}
      <div className="relative flex min-w-0 flex-1 flex-col">
        {/* Drag overlay */}
        {dragActive && (
          <div className="pointer-events-none absolute inset-0 z-40 flex items-center justify-center border-2 border-dashed border-indigo-500 bg-indigo-500/10 backdrop-blur-xs">
            <div className="rounded-2xl bg-zinc-900 px-6 py-4 text-sm font-medium text-white shadow-xl">
              Drop documents or images to upload to Amazon S3 &amp; index for RAG
            </div>
          </div>
        )}

        {/* Top Bar */}
        <header className="flex items-center justify-between gap-3 border-b border-zinc-200 bg-white/80 px-4 py-3 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/80">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setSidebarOpen((s) => !s)}
              className="rounded-lg p-2 text-zinc-600 transition hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-900"
              aria-label="Toggle sidebar"
            >
              <Menu className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => setModelModalOpen(true)}
              className="flex min-w-0 items-center gap-2 rounded-xl border border-zinc-200 bg-zinc-100/80 px-3 py-1.5 text-left transition hover:border-indigo-500/60 dark:border-zinc-800 dark:bg-zinc-900"
            >
              <Cpu className="h-4 w-4 shrink-0 text-indigo-500" />
              <div className="min-w-0">
                <p className="truncate text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                  {activeModel
                    ? `${activeModel.provider_name} · ${activeModel.display_name}`
                    : "Select Bedrock Model"}
                </p>
              </div>
              {activeModel?.supports_vision && (
                <span title="Supports image vision">
                  <Eye className="h-3.5 w-3.5 text-sky-500" />
                </span>
              )}
              {activeModel?.supports_streaming && (
                <span title="Supports streaming">
                  <Zap className="h-3.5 w-3.5 text-emerald-500" />
                </span>
              )}
              <ChevronDown className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                const next = theme === "dark" ? "light" : "dark";
                toggleTheme();
                if (authState?.authenticated) {
                  void updateUserSettings({ theme: next }).catch(() => { });
                }
              }}
              className="rounded-lg border border-zinc-200 p-2 text-zinc-600 transition hover:bg-zinc-100 dark:border-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-900"
              title="Toggle Dark / Light theme"
            >
              {theme === "dark" ? (
                <Sun className="h-4 w-4" />
              ) : (
                <Moon className="h-4 w-4" />
              )}
            </button>
          </div>
        </header>

        {/* Error banner */}
        {errorBanner && (
          <div className="mx-auto mt-3 flex w-full max-w-4xl items-start justify-between gap-3 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs text-red-600 dark:text-red-300">
            <div className="flex items-start gap-2">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorBanner}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrorBanner(null)}
              className="font-medium underline"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Chat Scroll Area */}
        <div className="flex-1 overflow-y-auto px-4 py-6">
          <div className="mx-auto flex max-w-4xl flex-col gap-4">
            {messages.length === 0 ? (
              <div className="my-10 space-y-8 text-center">
                <div className="space-y-2">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-600/15 text-indigo-500 ring-1 ring-indigo-500/30">
                    <Sparkles className="h-6 w-6" />
                  </div>
                  <h2 className="text-2xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    Multi-Model Amazon Bedrock Workspace
                  </h2>
                  <p className="mx-auto max-w-xl text-sm text-zinc-500 dark:text-zinc-400">
                    Chat across Anthropic, Amazon, Meta, Mistral, DeepSeek, Qwen, and more—with persistent threads, S3 document uploads, vision, and pgvector RAG citations.
                  </p>
                </div>

                <div className="grid gap-3 text-left sm:grid-cols-2">
                  {STARTER_PROMPTS.map((item) => (
                    <button
                      key={item.title}
                      type="button"
                      onClick={() => void handleSendPrompt(item.prompt)}
                      className="rounded-2xl border border-zinc-200 bg-white p-4 transition hover:border-indigo-500/60 hover:shadow-sm dark:border-zinc-800 dark:bg-zinc-900/60"
                    >
                      <p className="text-sm font-medium text-zinc-900 dark:text-zinc-100">
                        {item.title}
                      </p>
                      <p className="mt-1 line-clamp-2 text-xs text-zinc-500 dark:text-zinc-400">
                        {item.prompt}
                      </p>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <MessageItem
                  key={msg.id}
                  message={msg}
                  attachmentsById={attachmentsById}
                  isStreaming={isStreaming}
                  onEditResend={handleEditResend}
                  onRegenerate={handleRegenerate}
                />
              ))
            )}
            <div ref={chatEndRef} />
          </div>
        </div>

        {/* Bottom Composer */}
        <div className="border-t border-zinc-200 bg-white/90 px-4 py-3.5 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/90">
          <div className="mx-auto max-w-4xl space-y-2.5">
            {/* Attached files bar */}
            {attachments.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {attachments.map((att) => (
                  <div
                    key={att.id}
                    className="flex items-center gap-2 rounded-xl border border-zinc-200 bg-zinc-100 px-2.5 py-1.5 text-xs dark:border-zinc-800 dark:bg-zinc-900"
                  >
                    {att.is_image ? (
                      <ImageIcon className="h-3.5 w-3.5 text-sky-500" />
                    ) : (
                      <FileText className="h-3.5 w-3.5 text-indigo-500" />
                    )}
                    <span className="max-w-[160px] truncate font-medium">
                      {att.original_filename}
                    </span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] ${att.status === "ready"
                          ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                          : att.status === "failed"
                            ? "bg-red-500/15 text-red-500"
                            : "bg-amber-500/15 text-amber-500"
                        }`}
                      title={att.error_message ?? undefined}
                    >
                      {att.status === "ready"
                        ? att.chunk_count > 0
                          ? `${att.chunk_count} chunks`
                          : att.extraction_method
                        : att.status}
                    </span>

                    {att.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => {
                          void reindexAttachment(att.id)
                            .then(({ attachment }) => {
                              setAttachments((prev) =>
                                prev.map((a) =>
                                  a.id === att.id ? attachment : a
                                )
                              );
                            })
                            .catch((e) => setErrorBanner(e.message));
                        }}
                        title="Retry RAG indexing"
                        className="text-zinc-500 hover:text-indigo-500"
                      >
                        <RefreshCw className="h-3 w-3" />
                      </button>
                    )}

                    <a
                      href={getAttachmentDownloadUrl(att.id)}
                      target="_blank"
                      rel="noreferrer"
                      title="Download from S3"
                      className="text-zinc-500 hover:text-indigo-500"
                    >
                      <ExternalLink className="h-3 w-3" />
                    </a>

                    <button
                      type="button"
                      onClick={() => {
                        void deleteAttachment(att.id)
                          .then(() => {
                            setAttachments((prev) =>
                              prev.filter((a) => a.id !== att.id)
                            );
                            setPendingAttachmentIds((prev) =>
                              prev.filter((id) => id !== att.id)
                            );
                          })
                          .catch((err) =>
                            setErrorBanner(
                              err instanceof Error
                                ? err.message
                                : "Failed to delete attachment."
                            )
                          );
                      }}
                      title="Delete attachment"
                      className="text-zinc-400 hover:text-red-500"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Input bar */}
            <div className="flex items-end gap-2 rounded-2xl border border-zinc-300 bg-white p-2 shadow-sm focus-within:border-indigo-500 dark:border-zinc-800 dark:bg-zinc-900">
              <input
                ref={fileInputRef}
                type="file"
                multiple
                className="hidden"
                accept=".pdf,.docx,.txt,.csv,.xlsx,.json,.png,.jpg,.jpeg,.py,.js,.ts,.tsx,.jsx,.java,.go,.rs,.c,.cpp,.h,.cs,.rb,.php,.sh,.sql,.html,.css,.md,.yaml,.yml,.xml,.toml"
                onChange={(e) => {
                  if (e.target.files) void handleFilesSelected(e.target.files);
                }}
              />

              <button
                type="button"
                disabled={uploadingFile || isStreaming}
                onClick={() => fileInputRef.current?.click()}
                title="Upload documents or images (PDF, DOCX, CSV, XLSX, JSON, PNG, JPG, code)"
                className="rounded-xl p-2.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-zinc-900 disabled:opacity-40 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
              >
                {uploadingFile ? (
                  <Loader2 className="h-5 w-5 animate-spin text-indigo-500" />
                ) : (
                  <Paperclip className="h-5 w-5" />
                )}
              </button>

              <textarea
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleSendPrompt();
                  }
                }}
                placeholder="Ask anything or ask questions about your uploaded files..."
                className="max-h-40 flex-1 resize-none bg-transparent py-2 text-sm text-zinc-900 placeholder:text-zinc-400 focus:outline-none dark:text-zinc-100"
              />

              {isStreaming ? (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-red-500"
                >
                  <Square className="h-3.5 w-3.5 fill-current" /> Stop
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!input.trim() || uploadingFile}
                  onClick={() => void handleSendPrompt()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Send className="h-3.5 w-3.5" /> Send
                </button>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Modals */}
      <ModelSelectorModal
        open={modelModalOpen}
        models={models}
        selectedModelId={activeModelId}
        defaultModelId={authState?.user?.default_model_id ?? null}
        syncing={syncingModels}
        errorMessage={errorBanner}
        onClose={() => setModelModalOpen(false)}
        onSelectModel={(id) => void handleModelChange(id)}
        onSyncModels={async () => {
          setSyncingModels(true);
          setErrorBanner(null);
          try {
            const res = await syncModels(true);
            setModels(res.models);
          } catch (err) {
            setErrorBanner(
              err instanceof Error ? err.message : "Failed to sync Bedrock models."
            );
          } finally {
            setSyncingModels(false);
          }
        }}
        onToggleEnabled={async (modelId, nextEnabled) => {
          await patchModel(modelId, { is_enabled: nextEnabled });
          setModels((prev) =>
            prev.map((m) =>
              m.model_id === modelId ? { ...m, is_enabled: nextEnabled } : m
            )
          );
        }}
        onSetDefault={async (modelId) => {
          await patchModel(modelId, { set_as_default: true });
          setAuthState((prev) =>
            prev?.user
              ? {
                ...prev,
                user: { ...prev.user, default_model_id: modelId },
              }
              : prev
          );
        }}
      />

      <SettingsModal
        open={settingsModalOpen}
        user={authState?.user ?? null}
        models={models}
        theme={theme}
        onClose={() => setSettingsModalOpen(false)}
        onChangeTheme={setTheme}
        onSaveSettings={async (payload) => {
          const { user } = await updateUserSettings(payload);
          setAuthState((prev) => (prev ? { ...prev, user } : prev));
        }}
      />

      <UsageModal
        open={usageModalOpen}
        onClose={() => setUsageModalOpen(false)}
      />
    </div>
  );
}
