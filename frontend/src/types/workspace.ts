export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  default_model_id: string | null;
  preferences: {
    theme?: "dark" | "light";
  };
  created_at: string | null;
}

export interface AuthSessionState {
  authenticated: boolean;
  auth_enabled: boolean;
  user: UserProfile | null;
}

export interface ModelInfo {
  model_id: string;
  foundation_model_id: string | null;
  provider_name: string;
  display_name: string;
  inference_mode:
    | "ON_DEMAND"
    | "INFERENCE_PROFILE"
    | "PROVISIONED"
    | "SPECIALIZED"
    | "UNAVAILABLE";
  target_invoke_id: string;
  inference_profile_arn: string | null;
  input_modalities: string[];
  output_modalities: string[];
  supported_inference_types: string[];
  supports_streaming: boolean;
  supports_vision: boolean;
  supports_embedding: boolean;
  supports_chat: boolean;
  uses_converse_api: boolean;
  availability_status: string;
  availability_reason: string | null;
  is_enabled: boolean;
  pricing_meta: Record<string, unknown> | null;
  last_synced_at: string | null;
}

export interface ProjectInfo {
  id: string;
  name: string;
  description: string | null;
  system_prompt: string | null;
  conversation_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface ConversationInfo {
  id: string;
  project_id: string | null;
  title: string;
  title_auto_generated: boolean;
  active_model_id: string | null;
  system_prompt: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface RagCitation {
  chunk_id: string;
  attachment_id: string;
  filename: string;
  chunk_index: number;
  section?: string | null;
  score: number;
  excerpt: string;
}

export interface MessageInfo {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  model_id: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  attachment_ids: string[];
  citations: RagCitation[];
  status: "streaming" | "completed" | "stopped" | "error";
  error_detail: string | null;
  created_at: string | null;
  edited_at: string | null;
}

export interface AttachmentInfo {
  id: string;
  conversation_id: string;
  original_filename: string;
  file_ext: string;
  mime_type: string;
  byte_size: number;
  is_image: boolean;
  extraction_method: "native" | "textract" | "vision_direct" | "none";
  extracted_text_chars: number;
  chunk_count: number;
  status: "uploaded" | "extracting" | "embedding" | "ready" | "failed";
  error_message: string | null;
  created_at: string | null;
}

export interface UsageSummary {
  totals: {
    total_requests: number;
    successful_requests: number;
    failed_requests: number;
    total_input_tokens: number;
    total_output_tokens: number;
    known_cost_usd: number | null;
    has_unpriced_requests: boolean;
  };
  by_model: Array<{
    model_id: string;
    provider_name: string;
    request_count: number;
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number | null;
    pricing_status: "available" | "unavailable";
  }>;
}

export interface UsageLogEntry {
  id: string;
  conversation_id: string | null;
  message_id: string | null;
  model_id: string;
  provider_name: string;
  operation_type: string;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: number | null;
  pricing_status: "available" | "unavailable";
  request_status: string;
  latency_ms: number | null;
  error_code: string | null;
  created_at: string | null;
}
