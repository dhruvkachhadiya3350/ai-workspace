"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  Check,
  Eye,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  Star,
  X,
  Zap,
} from "lucide-react";
import type { ModelInfo } from "@/types/workspace";

interface ModelSelectorModalProps {
  open: boolean;
  models: ModelInfo[];
  selectedModelId: string | null;
  defaultModelId: string | null;
  syncing: boolean;
  errorMessage?: string | null;
  onClose: () => void;
  onSelectModel: (modelId: string) => void;
  onSyncModels: () => Promise<void>;
  onToggleEnabled: (modelId: string, nextEnabled: boolean) => Promise<void>;
  onSetDefault: (modelId: string) => Promise<void>;
}

export function ModelSelectorModal({
  open,
  models,
  selectedModelId,
  defaultModelId,
  syncing,
  errorMessage,
  onClose,
  onSelectModel,
  onSyncModels,
  onToggleEnabled,
  onSetDefault,
}: ModelSelectorModalProps) {
  const [search, setSearch] = useState("");
  const [provider, setProvider] = useState("all");
  const [capability, setCapability] = useState<"all" | "vision" | "streaming">("all");
  const [showUnavailable, setShowUnavailable] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const providers = useMemo(() => {
    const set = new Set(models.map((m) => m.provider_name));
    return ["all", ...Array.from(set).sort()];
  }, [models]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return models.filter((m) => {
      const isSelectable = m.availability_status === "available" && m.supports_chat;
      if (!showUnavailable && !isSelectable) return false;
      if (provider !== "all" && m.provider_name !== provider) return false;
      if (capability === "vision" && !m.supports_vision) return false;
      if (capability === "streaming" && !m.supports_streaming) return false;
      if (
        q &&
        !m.display_name.toLowerCase().includes(q) &&
        !m.model_id.toLowerCase().includes(q) &&
        !m.provider_name.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [models, search, provider, capability, showUnavailable]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
      <div className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-900">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <div>
            <h2 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">
              Amazon Bedrock Model Registry
            </h2>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              Select a chat model, inspect capabilities, or sync live availability from AWS Bedrock.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void onSyncModels()}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 bg-zinc-100 px-3 py-1.5 text-xs font-medium text-zinc-800 transition hover:bg-zinc-200 disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-200 dark:hover:bg-zinc-700"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "Syncing..." : "Sync AWS Models"}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 dark:hover:bg-zinc-800"
              aria-label="Close model selector"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Filters */}
        <div className="space-y-3 border-b border-zinc-200 bg-zinc-50 px-5 py-3 dark:border-zinc-800 dark:bg-zinc-950/60">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-zinc-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by model name, ID, or provider..."
                className="w-full rounded-lg border border-zinc-300 bg-white py-2 pl-9 pr-3 text-sm text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
              />
            </div>

            <div className="flex items-center gap-1.5">
              {(["all", "vision", "streaming"] as const).map((cap) => (
                <button
                  key={cap}
                  type="button"
                  onClick={() => setCapability(cap)}
                  className={`rounded-lg px-2.5 py-1.5 text-xs font-medium capitalize transition ${capability === cap
                      ? "bg-indigo-600 text-white"
                      : "border border-zinc-300 bg-white text-zinc-700 hover:bg-zinc-100 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800"
                    }`}
                >
                  {cap}
                </button>
              ))}
            </div>

            <label className="flex cursor-pointer items-center gap-1.5 text-xs text-zinc-600 dark:text-zinc-400">
              <input
                type="checkbox"
                checked={showUnavailable}
                onChange={(e) => setShowUnavailable(e.target.checked)}
                className="rounded border-zinc-400 text-indigo-600 focus:ring-indigo-500"
              />
              Show non-chat / unavailable
            </label>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {providers.map((prov) => (
              <button
                key={prov}
                type="button"
                onClick={() => setProvider(prov)}
                className={`rounded-full px-2.5 py-1 text-xs transition ${provider === prov
                    ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900"
                    : "bg-zinc-200/70 text-zinc-700 hover:bg-zinc-300/70 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-700"
                  }`}
              >
                {prov === "all" ? "All Providers" : prov}
              </button>
            ))}
          </div>
        </div>

        {/* Model list */}
        <div className="flex-1 space-y-2 overflow-y-auto p-4">
          {errorMessage && (
            <div className="mb-2 flex items-start gap-2 rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-500">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMessage}</span>
            </div>
          )}
          {filtered.length === 0 ? (
            <div className="py-12 text-center text-sm text-zinc-500 dark:text-zinc-400">
              No matching models found. Ensure the Flask backend (port 5000) and PostgreSQL + pgvector are connected, then click <strong>Sync AWS Models</strong>.
            </div>
          ) : (
            filtered.map((model) => {
              const isAvailableChat =
                model.availability_status === "available" && model.supports_chat;
              const isSelected = selectedModelId === model.model_id;
              const isDefault = defaultModelId === model.model_id;
              const isBusy = busyId === model.model_id;

              return (
                <div
                  key={model.model_id}
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 transition ${isSelected
                      ? "border-indigo-500 bg-indigo-500/10"
                      : "border-zinc-200 bg-white hover:border-zinc-300 dark:border-zinc-800 dark:bg-zinc-950/50 dark:hover:border-zinc-700"
                    } ${!isAvailableChat || !model.is_enabled ? "opacity-75" : ""}`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
                        {model.provider_name}
                      </span>
                      <span className="truncate font-medium text-zinc-900 dark:text-zinc-100">
                        {model.display_name}
                      </span>
                      {isDefault && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-600 dark:text-amber-300">
                          <Star className="h-3 w-3 fill-current" /> Default
                        </span>
                      )}
                    </div>

                    <p className="mt-0.5 truncate font-mono text-xs text-zinc-500 dark:text-zinc-400">
                      {model.model_id}
                    </p>

                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-zinc-100 px-2 py-0.5 text-[11px] font-medium text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                        {model.inference_mode}
                      </span>
                      {model.supports_streaming && (
                        <span className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-700 dark:text-emerald-300">
                          <Zap className="h-3 w-3" /> Streaming
                        </span>
                      )}
                      {model.supports_vision && (
                        <span className="inline-flex items-center gap-1 rounded bg-sky-500/15 px-2 py-0.5 text-[11px] text-sky-700 dark:text-sky-300">
                          <Eye className="h-3 w-3" /> Vision
                        </span>
                      )}
                      {model.supports_embedding && (
                        <span className="inline-flex items-center gap-1 rounded bg-purple-500/15 px-2 py-0.5 text-[11px] text-purple-700 dark:text-purple-300">
                          <Sparkles className="h-3 w-3" /> Embeddings Only
                        </span>
                      )}
                      {model.availability_reason && (
                        <span className="inline-flex items-center gap-1 text-[11px] text-amber-600 dark:text-amber-400">
                          <AlertTriangle className="h-3 w-3" /> {model.availability_reason}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Actions */}
                  {isAvailableChat && (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => {
                          setBusyId(model.model_id);
                          void onToggleEnabled(model.model_id, !model.is_enabled).finally(
                            () => setBusyId(null)
                          );
                        }}
                        className="rounded-lg border border-zinc-300 px-2.5 py-1.5 text-xs font-medium text-zinc-700 transition hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
                      >
                        {isBusy ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : model.is_enabled ? (
                          "Disable"
                        ) : (
                          "Enable"
                        )}
                      </button>

                      {model.is_enabled && (
                        <>
                          <button
                            type="button"
                            disabled={isBusy || isDefault}
                            onClick={() => {
                              setBusyId(model.model_id);
                              void onSetDefault(model.model_id).finally(() =>
                                setBusyId(null)
                              );
                            }}
                            title="Set as default model"
                            className="rounded-lg border border-zinc-300 p-1.5 text-zinc-600 transition hover:bg-zinc-100 disabled:opacity-40 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
                          >
                            <Star className="h-3.5 w-3.5" />
                          </button>

                          <button
                            type="button"
                            onClick={() => {
                              onSelectModel(model.model_id);
                              onClose();
                            }}
                            className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium transition ${isSelected
                                ? "bg-indigo-600 text-white"
                                : "bg-zinc-900 text-white hover:bg-zinc-700 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
                              }`}
                          >
                            {isSelected && <Check className="h-3.5 w-3.5" />}
                            {isSelected ? "Active" : "Use Model"}
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
