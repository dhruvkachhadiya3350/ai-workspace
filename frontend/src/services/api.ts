import type {
  AttachmentInfo,
  AuthSessionState,
  ConversationInfo,
  MessageInfo,
  ModelInfo,
  ProjectInfo,
  RagCitation,
  UsageLogEntry,
  UsageSummary,
  UserProfile,
} from "@/types/workspace";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:5000";

export interface DatabaseHealth {
  configured: boolean;
  target: string;
  connected: boolean;
  postgres_version: string | null;
  pgvector_installed: boolean;
  pgvector_version: string | null;
  migrations: Array<{ version: string; applied_at: string }>;
  error: string | null;
}

export interface AwsHealth {
  region: string;
  profile: string | null;
  credentials_valid: boolean;
  account_masked: string | null;
  bedrock_reachable: boolean;
  foundation_models_count: number | null;
  inference_profiles_count: number | null;
  error: string | null;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  environment: string;
  timestamp: string;
  database: DatabaseHealth;
  aws: AwsHealth;
}

export interface PreviewModel {
  id: string;
  name: string;
  provider: string;
  inference_mode: string;
  streaming: boolean;
}

export interface BedrockTestResponse {
  model_id: string;
  reply: string;
  stop_reason: string | null;
  usage: {
    input_tokens: number | null;
    output_tokens: number | null;
    total_tokens: number | null;
  };
  latency_ms: number;
}

async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    credentials: "include",
    cache: "no-store",
    ...init,
    headers: {
      ...(init?.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...(init?.headers ?? {}),
    },
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const codePrefix = data.code ? `[${data.code}] ` : "";
    throw new Error(`${codePrefix}${data.error || `Request failed (${response.status})`}`);
  }
  return data as T;
}

// --- Phase 1 Diagnostics ---
export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/health`, {
    cache: "no-store",
    credentials: "include",
  });
  return (await response.json()) as HealthResponse;
}

export async function fetchModelsPreview(): Promise<{
  models: PreviewModel[];
  count: number;
}> {
  return apiJson("/api/health/models-preview");
}

export async function sendBedrockTestPrompt(payload: {
  prompt: string;
  model_id?: string;
  system_prompt?: string;
}): Promise<BedrockTestResponse> {
  return apiJson("/api/health/bedrock-test", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- Phase 6 Auth & Settings ---
export async function getAuthMe(): Promise<AuthSessionState> {
  return apiJson("/api/auth/me");
}

export async function registerUser(payload: {
  email: string;
  display_name: string;
  password: string;
}): Promise<{ user: UserProfile }> {
  return apiJson("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<{ user: UserProfile }> {
  return apiJson("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function logoutUser(): Promise<void> {
  await apiJson("/api/auth/logout", { method: "POST" });
}

export async function updateUserSettings(payload: {
  display_name?: string;
  default_model_id?: string;
  theme?: "dark" | "light";
  current_password?: string;
  new_password?: string;
}): Promise<{ user: UserProfile }> {
  return apiJson("/api/auth/settings", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

// --- Phase 2 Models ---
export async function fetchModels(params?: {
  search?: string;
  provider?: string;
  capability?: string;
  include_unavailable?: boolean;
}): Promise<{ models: ModelInfo[]; count: number; providers: string[] }> {
  const qs = new URLSearchParams();
  if (params?.search) qs.set("search", params.search);
  if (params?.provider && params.provider !== "all")
    qs.set("provider", params.provider);
  if (params?.capability && params.capability !== "all")
    qs.set("capability", params.capability);
  if (params?.include_unavailable) qs.set("include_unavailable", "true");
  const query = qs.toString();
  return apiJson(`/api/models${query ? `?${query}` : ""}`);
}

export async function syncModels(
  includeUnavailable = true
): Promise<{ summary: { total_synced: number; chat_available: number }; models: ModelInfo[] }> {
  return apiJson(
    `/api/models/sync?include_unavailable=${includeUnavailable ? "true" : "false"}`,
    { method: "POST" }
  );
}

export async function patchModel(
  modelId: string,
  payload: { is_enabled?: boolean; set_as_default?: boolean }
): Promise<{ model_id: string; is_enabled: boolean }> {
  return apiJson(`/api/models/${encodeURIComponent(modelId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

// --- Projects & Conversations ---
export async function fetchProjects(): Promise<{ projects: ProjectInfo[] }> {
  return apiJson("/api/projects");
}

export async function createProject(payload: {
  name: string;
  description?: string;
  system_prompt?: string;
}): Promise<{ project: ProjectInfo }> {
  return apiJson("/api/projects", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function deleteProject(projectId: string): Promise<void> {
  await apiJson(`/api/projects/${projectId}`, { method: "DELETE" });
}

export async function fetchConversations(params?: {
  q?: string;
  project_id?: string;
}): Promise<{ conversations: ConversationInfo[] }> {
  const qs = new URLSearchParams();
  if (params?.q) qs.set("q", params.q);
  if (params?.project_id) qs.set("project_id", params.project_id);
  const query = qs.toString();
  return apiJson(`/api/conversations${query ? `?${query}` : ""}`);
}

export async function createConversation(payload?: {
  title?: string;
  project_id?: string | null;
  model_id?: string | null;
  system_prompt?: string;
}): Promise<{ conversation: ConversationInfo }> {
  return apiJson("/api/conversations", {
    method: "POST",
    body: JSON.stringify(payload ?? {}),
  });
}

export async function fetchConversationDetail(convoId: string): Promise<{
  conversation: ConversationInfo;
  messages: MessageInfo[];
  attachments: AttachmentInfo[];
}> {
  return apiJson(`/api/conversations/${convoId}`);
}

export async function patchConversation(
  convoId: string,
  payload: {
    title?: string;
    project_id?: string | null;
    active_model_id?: string;
    system_prompt?: string;
  }
): Promise<{ conversation: ConversationInfo }> {
  return apiJson(`/api/conversations/${convoId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteConversation(convoId: string): Promise<void> {
  await apiJson(`/api/conversations/${convoId}`, { method: "DELETE" });
}

// --- Attachments ---
export async function uploadAttachment(
  convoId: string,
  file: File
): Promise<{ attachment: AttachmentInfo }> {
  const form = new FormData();
  form.append("file", file);
  return apiJson(`/api/conversations/${convoId}/attachments`, {
    method: "POST",
    body: form,
  });
}

export async function reindexAttachment(
  attId: string
): Promise<{ attachment: AttachmentInfo }> {
  return apiJson(`/api/attachments/${attId}/reindex`, { method: "POST" });
}

export async function deleteAttachment(attId: string): Promise<void> {
  await apiJson(`/api/attachments/${attId}`, { method: "DELETE" });
}

export function getAttachmentDownloadUrl(attId: string): string {
  return `${API_BASE_URL}/api/attachments/${attId}/download`;
}

// --- Usage ---
export async function fetchUsageSummary(): Promise<UsageSummary> {
  return apiJson("/api/usage/summary");
}

export async function fetchUsageLogs(
  limit = 50
): Promise<{ logs: UsageLogEntry[] }> {
  return apiJson(`/api/usage/logs?limit=${limit}`);
}

// --- SSE Chat Streaming ---
export interface StreamHandlers {
  onStart?: (data: {
    assistant_message_id: string;
    user_message_id: string;
    model_id: string;
    provider_name: string;
    created_at: string;
  }) => void;
  onSources?: (data: { citations: RagCitation[] }) => void;
  onDelta?: (data: { text: string }) => void;
  onReasoning?: (data: { text: string }) => void;
  onMetadata?: (data: {
    model_id: string;
    input_tokens: number | null;
    output_tokens: number | null;
    total_tokens: number | null;
    stop_reason: string | null;
    latency_ms: number | null;
  }) => void;
  onTitle?: (data: { title: string }) => void;
  onDone?: (data: { assistant_message_id: string; status: string }) => void;
  onError?: (data: { code?: string; error: string }) => void;
}

export async function streamConversationSse(
  path: string,
  method: "POST" | "PATCH",
  body: Record<string, unknown>,
  signal: AbortSignal,
  handlers: StreamHandlers
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok || !response.body) {
    const errPayload = await response.json().catch(() => ({}));
    throw new Error(
      errPayload.error || `Streaming request failed (${response.status})`
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      const lines = frame.split("\n");
      let eventName = "message";
      const dataParts: string[] = [];

      for (const rawLine of lines) {
        const line = rawLine.replace(/\r$/, "");
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataParts.push(line.slice(5).trim());
        }
      }

      if (dataParts.length === 0) continue;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(dataParts.join("\n"));
      } catch {
        continue;
      }

      switch (eventName) {
        case "message_start":
          handlers.onStart?.(
            parsed as Parameters<NonNullable<StreamHandlers["onStart"]>>[0]
          );
          break;
        case "sources":
          handlers.onSources?.(
            parsed as Parameters<NonNullable<StreamHandlers["onSources"]>>[0]
          );
          break;
        case "delta":
          handlers.onDelta?.(
            parsed as Parameters<NonNullable<StreamHandlers["onDelta"]>>[0]
          );
          break;
        case "reasoning":
          handlers.onReasoning?.(
            parsed as Parameters<NonNullable<StreamHandlers["onReasoning"]>>[0]
          );
          break;
        case "metadata":
          handlers.onMetadata?.(
            parsed as Parameters<NonNullable<StreamHandlers["onMetadata"]>>[0]
          );
          break;
        case "title":
          handlers.onTitle?.(
            parsed as Parameters<NonNullable<StreamHandlers["onTitle"]>>[0]
          );
          break;
        case "done":
          handlers.onDone?.(
            parsed as Parameters<NonNullable<StreamHandlers["onDone"]>>[0]
          );
          break;
        case "error":
          handlers.onError?.(
            parsed as Parameters<NonNullable<StreamHandlers["onError"]>>[0]
          );
          break;
      }
    }
  }
}
