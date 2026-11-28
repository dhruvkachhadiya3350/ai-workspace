"use client";

import { useEffect, useState } from "react";
import { Loader2, X } from "lucide-react";
import { fetchUsageLogs, fetchUsageSummary } from "@/services/api";
import type { UsageLogEntry, UsageSummary } from "@/types/workspace";

interface UsageModalProps {
  open: boolean;
  onClose: () => void;
}

export function UsageModal({ open, onClose }: UsageModalProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [logs, setLogs] = useState<UsageLogEntry[]>([]);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setError(null);
    Promise.all([fetchUsageSummary(), fetchUsageLogs(30)])
      .then(([sum, logResp]) => {
        setSummary(sum);
        setLogs(logResp.logs);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load usage.");
      })
      .finally(() => setLoading(false));
  }, [open]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
      <div className="flex max-h-[85vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <div>
            <h2 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">
              Usage &amp; Token Tracking
            </h2>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              Exact Bedrock token counts and configured pricing (unpriced models show Unavailable).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {loading ? (
            <div className="flex items-center justify-center py-12 text-zinc-500">
              <Loader2 className="h-6 w-6 animate-spin" />
            </div>
          ) : error ? (
            <p className="rounded-lg bg-red-500/15 p-3 text-sm text-red-500">
              {error}
            </p>
          ) : summary ? (
            <>
              <div className="grid gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-zinc-200 p-3.5 dark:border-zinc-800">
                  <p className="text-xs text-zinc-500">Total Requests</p>
                  <p className="mt-1 text-xl font-semibold text-zinc-900 dark:text-zinc-100">
                    {summary.totals.total_requests}
                  </p>
                </div>
                <div className="rounded-xl border border-zinc-200 p-3.5 dark:border-zinc-800">
                  <p className="text-xs text-zinc-500">Input Tokens</p>
                  <p className="mt-1 text-xl font-semibold text-zinc-900 dark:text-zinc-100">
                    {summary.totals.total_input_tokens.toLocaleString()}
                  </p>
                </div>
                <div className="rounded-xl border border-zinc-200 p-3.5 dark:border-zinc-800">
                  <p className="text-xs text-zinc-500">Output Tokens</p>
                  <p className="mt-1 text-xl font-semibold text-zinc-900 dark:text-zinc-100">
                    {summary.totals.total_output_tokens.toLocaleString()}
                  </p>
                </div>
                <div className="rounded-xl border border-zinc-200 p-3.5 dark:border-zinc-800">
                  <p className="text-xs text-zinc-500">Estimated Cost</p>
                  <p className="mt-1 text-xl font-semibold text-zinc-900 dark:text-zinc-100">
                    {summary.totals.known_cost_usd !== null
                      ? `$${summary.totals.known_cost_usd.toFixed(5)}`
                      : "Unavailable"}
                  </p>
                </div>
              </div>

              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">
                  By Model
                </h3>
                <div className="overflow-x-auto rounded-xl border border-zinc-200 dark:border-zinc-800">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-zinc-100 text-zinc-600 dark:bg-zinc-950 dark:text-zinc-400">
                      <tr>
                        <th className="px-3 py-2">Provider</th>
                        <th className="px-3 py-2">Model ID</th>
                        <th className="px-3 py-2">Requests</th>
                        <th className="px-3 py-2">Input</th>
                        <th className="px-3 py-2">Output</th>
                        <th className="px-3 py-2">Est. Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
                      {summary.by_model.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="px-3 py-4 text-center text-zinc-500">
                            No model usage logged yet.
                          </td>
                        </tr>
                      ) : (
                        summary.by_model.map((row) => (
                          <tr key={`${row.provider_name}-${row.model_id}`}>
                            <td className="px-3 py-2 font-medium">{row.provider_name}</td>
                            <td className="px-3 py-2 font-mono">{row.model_id}</td>
                            <td className="px-3 py-2">{row.request_count}</td>
                            <td className="px-3 py-2">{row.input_tokens.toLocaleString()}</td>
                            <td className="px-3 py-2">{row.output_tokens.toLocaleString()}</td>
                            <td className="px-3 py-2">
                              {row.pricing_status === "available" &&
                              row.estimated_cost_usd !== null
                                ? `$${row.estimated_cost_usd.toFixed(5)}`
                                : "Unavailable"}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">
                  Recent Requests
                </h3>
                <div className="overflow-x-auto rounded-xl border border-zinc-200 dark:border-zinc-800">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-zinc-100 text-zinc-600 dark:bg-zinc-950 dark:text-zinc-400">
                      <tr>
                        <th className="px-3 py-2">Operation</th>
                        <th className="px-3 py-2">Model</th>
                        <th className="px-3 py-2">Tokens</th>
                        <th className="px-3 py-2">Status</th>
                        <th className="px-3 py-2">Time</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
                      {logs.map((entry) => (
                        <tr key={entry.id}>
                          <td className="px-3 py-2 capitalize">{entry.operation_type}</td>
                          <td className="px-3 py-2 font-mono">{entry.model_id}</td>
                          <td className="px-3 py-2">
                            {entry.input_tokens ?? "N/A"} / {entry.output_tokens ?? "N/A"}
                          </td>
                          <td className="px-3 py-2">{entry.request_status}</td>
                          <td className="px-3 py-2 text-zinc-500">
                            {entry.created_at
                              ? new Date(entry.created_at).toLocaleString()
                              : ""}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
