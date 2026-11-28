"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Cpu,
  Database,
  Loader2,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  BedrockTestResponse,
  fetchHealth,
  fetchModelsPreview,
  HealthResponse,
  PreviewModel,
  sendBedrockTestPrompt,
} from "@/services/api";

export default function DiagnosticsPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [loadingHealth, setLoadingHealth] = useState<boolean>(true);

  const [models, setModels] = useState<PreviewModel[]>([]);
  const [selectedModelId, setSelectedModelId] = useState<string>("");
  const [customModelId, setCustomModelId] = useState<string>("");

  const [systemPrompt, setSystemPrompt] = useState<string>(
    "You are a concise, accurate AI engineering assistant."
  );
  const [prompt, setPrompt] = useState<string>(
    "Hello! Reply in one short sentence confirming which model capability is responding."
  );
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [testError, setTestError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<BedrockTestResponse | null>(null);

  const loadDiagnostics = useCallback(async () => {
    setLoadingHealth(true);
    setHealthError(null);
    try {
      const data = await fetchHealth();
      setHealth(data);

      if (data.aws.bedrock_reachable) {
        try {
          const preview = await fetchModelsPreview();
          setModels(preview.models);
          if (preview.models.length > 0 && !selectedModelId) {
            setSelectedModelId(preview.models[0].id);
          }
        } catch {
          // Non-fatal
        }
      }
    } catch (err) {
      setHealthError(
        err instanceof Error
          ? err.message
          : "Unable to connect to Flask backend."
      );
    } finally {
      setLoadingHealth(false);
    }
  }, [selectedModelId]);

  useEffect(() => {
    void loadDiagnostics();
  }, [loadDiagnostics]);

  async function handleRunTest(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!prompt.trim() || submitting) return;

    setSubmitting(true);
    setTestError(null);

    try {
      const targetModel = customModelId.trim() || selectedModelId || undefined;
      const result = await sendBedrockTestPrompt({
        prompt: prompt.trim(),
        model_id: targetModel,
        system_prompt: systemPrompt.trim() || undefined,
      });
      setTestResult(result);
    } catch (err) {
      setTestError(
        err instanceof Error ? err.message : "Failed to invoke Amazon Bedrock."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col gap-6 px-4 py-8 sm:px-6">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-200 pb-5 dark:border-zinc-800">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="rounded-lg border border-zinc-300 p-2 text-zinc-600 transition hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-900"
            title="Back to AI Workspace"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-500 ring-1 ring-indigo-500/30">
            <Sparkles className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">
              System Diagnostics
            </h1>
            <p className="text-sm text-zinc-500 dark:text-zinc-400">
              PostgreSQL, pgvector &amp; Live Amazon Bedrock Verification
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => void loadDiagnostics()}
          disabled={loadingHealth}
          className="inline-flex items-center gap-2 rounded-lg border border-zinc-300 bg-white px-3.5 py-2 text-sm font-medium transition hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:bg-zinc-800"
        >
          <RefreshCw
            className={`h-4 w-4 ${loadingHealth ? "animate-spin" : ""}`}
          />
          Refresh Status
        </button>
      </header>

      {healthError && (
        <div className="flex items-start gap-3 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-500">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <p className="font-medium">Backend unreachable</p>
            <p className="mt-1">{healthError}</p>
          </div>
        </div>
      )}

      <section className="grid gap-4 md:grid-cols-2">
        <div className="rounded-xl border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900/60">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Database className="h-5 w-5 text-sky-500" />
              <h2 className="font-medium">PostgreSQL &amp; pgvector</h2>
            </div>
            {health?.database.connected && health?.database.pgvector_installed ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-500">
                <CheckCircle2 className="h-3.5 w-3.5" /> Connected
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-500">
                <AlertCircle className="h-3.5 w-3.5" /> Attention Needed
              </span>
            )}
          </div>

          <dl className="mt-4 space-y-2 text-sm">
            <div className="flex justify-between gap-2">
              <dt className="text-zinc-500">Target</dt>
              <dd className="font-mono text-xs">
                {health?.database.target ?? "Checking..."}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-zinc-500">pgvector Extension</dt>
              <dd>
                {health?.database.pgvector_installed
                  ? `Installed (v${health.database.pgvector_version})`
                  : "Not installed / unreachable"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-zinc-500">Migrations</dt>
              <dd>
                {health?.database.migrations.length
                  ? health.database.migrations.map((m) => m.version).join(", ")
                  : "None applied"}
              </dd>
            </div>
          </dl>

          {health?.database.error && (
            <p className="mt-3 rounded-lg bg-zinc-950 p-2.5 font-mono text-xs text-amber-300">
              {health.database.error}
            </p>
          )}
        </div>

        <div className="rounded-xl border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900/60">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="h-5 w-5 text-indigo-500" />
              <h2 className="font-medium">AWS &amp; Amazon Bedrock</h2>
            </div>
            {health?.aws.bedrock_reachable ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-500">
                <CheckCircle2 className="h-3.5 w-3.5" /> Connected
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-500">
                <AlertCircle className="h-3.5 w-3.5" /> Attention Needed
              </span>
            )}
          </div>

          <dl className="mt-4 space-y-2 text-sm">
            <div className="flex justify-between gap-2">
              <dt className="text-zinc-500">Region / Profile</dt>
              <dd className="font-mono text-xs">
                {health
                  ? `${health.aws.region} (${health.aws.profile ?? "default/env"})`
                  : "Checking..."}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-zinc-500">AWS Account</dt>
              <dd className="font-mono text-xs">
                {health?.aws.account_masked ?? "Unverified"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-zinc-500">Discovered Catalog</dt>
              <dd>
                {health?.aws.bedrock_reachable
                  ? `${health.aws.foundation_models_count ?? 0} models, ${health.aws.inference_profiles_count ?? 0} profiles`
                  : "Unavailable"}
              </dd>
            </div>
          </dl>

          {health?.aws.error && (
            <p className="mt-3 rounded-lg bg-zinc-950 p-2.5 font-mono text-xs text-amber-300">
              {health.aws.error}
            </p>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-zinc-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900/60">
        <div className="mb-4 flex items-center gap-2.5">
          <Cpu className="h-5 w-5 text-indigo-500" />
          <h2 className="font-medium">Live Amazon Bedrock Converse Smoke Test</h2>
        </div>

        <form onSubmit={(e) => void handleRunTest(e)} className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label
                htmlFor="model-select"
                className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-zinc-500"
              >
                Discovered Model / Inference Profile
              </label>
              <select
                id="model-select"
                value={selectedModelId}
                onChange={(e) => setSelectedModelId(e.target.value)}
                className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              >
                {models.length === 0 ? (
                  <option value="">
                    Auto-select from AWS region (or enter custom ID)
                  </option>
                ) : (
                  models.map((model) => (
                    <option key={model.id} value={model.id}>
                      [{model.inference_mode}] {model.name} ({model.id})
                    </option>
                  ))
                )}
              </select>
            </div>

            <div>
              <label
                htmlFor="custom-model-id"
                className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-zinc-500"
              >
                Custom Model / Profile ID Override (Optional)
              </label>
              <input
                id="custom-model-id"
                type="text"
                value={customModelId}
                onChange={(e) => setCustomModelId(e.target.value)}
                placeholder="e.g. us.amazon.nova-lite-v1:0"
                className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 font-mono text-sm dark:border-zinc-700 dark:bg-zinc-950"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="system-prompt"
              className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-zinc-500"
            >
              System Instruction (Optional)
            </label>
            <input
              id="system-prompt"
              type="text"
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
            />
          </div>

          <div>
            <label
              htmlFor="prompt-input"
              className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-zinc-500"
            >
              Test Prompt
            </label>
            <textarea
              id="prompt-input"
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
            />
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting || !prompt.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Invoking Bedrock...
                </>
              ) : (
                <>
                  <Send className="h-4 w-4" /> Send Real Bedrock Request
                </>
              )}
            </button>
          </div>
        </form>

        {testError && (
          <div className="mt-4 flex items-start gap-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3.5 text-xs text-red-500">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <p className="font-mono">{testError}</p>
          </div>
        )}

        {testResult && (
          <div className="mt-5 space-y-3 rounded-xl border border-emerald-500/30 bg-zinc-950 p-4 text-zinc-100">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 pb-2 text-xs text-zinc-400">
              <span>
                Model: <strong className="font-mono text-zinc-200">{testResult.model_id}</strong>
              </span>
              <div className="flex flex-wrap gap-3">
                <span>Latency: {testResult.latency_ms} ms</span>
                <span>
                  Tokens: {testResult.usage.input_tokens ?? "N/A"} in /{" "}
                  {testResult.usage.output_tokens ?? "N/A"} out
                </span>
                <span>Stop: {testResult.stop_reason ?? "N/A"}</span>
              </div>
            </div>
            <p className="whitespace-pre-wrap text-sm leading-relaxed">
              {testResult.reply}
            </p>
          </div>
        )}
      </section>
    </main>
  );
}
