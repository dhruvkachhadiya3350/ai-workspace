"use client";

import { useState } from "react";
import { Loader2, Moon, Sun, X } from "lucide-react";
import type { ThemeMode } from "@/hooks/useTheme";
import type { ModelInfo, UserProfile } from "@/types/workspace";

interface SettingsModalProps {
  open: boolean;
  user: UserProfile | null;
  models: ModelInfo[];
  theme: ThemeMode;
  onClose: () => void;
  onChangeTheme: (mode: ThemeMode) => void;
  onSaveSettings: (payload: {
    display_name?: string;
    default_model_id?: string;
    theme?: ThemeMode;
    current_password?: string;
    new_password?: string;
  }) => Promise<void>;
}

export function SettingsModal({
  open,
  user,
  models,
  theme,
  onClose,
  onChangeTheme,
  onSaveSettings,
}: SettingsModalProps) {
  const [displayName, setDisplayName] = useState(user?.display_name ?? "");
  const [defaultModelId, setDefaultModelId] = useState(
    user?.default_model_id ?? ""
  );
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);

  if (!open) return null;

  const chatModels = models.filter(
    (m) => m.availability_status === "available" && m.supports_chat && m.is_enabled
  );

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSavedNotice(false);
    try {
      await onSaveSettings({
        display_name: displayName.trim() || undefined,
        default_model_id: defaultModelId,
        theme,
        ...(newPassword
          ? { current_password: currentPassword, new_password: newPassword }
          : {}),
      });
      setCurrentPassword("");
      setNewPassword("");
      setSavedNotice(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <h2 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">
            Workspace Settings
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4 p-5">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-zinc-500 dark:text-zinc-400">
              Appearance
            </label>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => onChangeTheme("dark")}
                className={`flex items-center justify-center gap-2 rounded-xl border py-2 text-sm font-medium transition ${
                  theme === "dark"
                    ? "border-indigo-500 bg-indigo-500/15 text-indigo-500"
                    : "border-zinc-300 text-zinc-700 dark:border-zinc-700 dark:text-zinc-300"
                }`}
              >
                <Moon className="h-4 w-4" /> Dark Mode
              </button>
              <button
                type="button"
                onClick={() => onChangeTheme("light")}
                className={`flex items-center justify-center gap-2 rounded-xl border py-2 text-sm font-medium transition ${
                  theme === "light"
                    ? "border-indigo-500 bg-indigo-500/15 text-indigo-600"
                    : "border-zinc-300 text-zinc-700 dark:border-zinc-700 dark:text-zinc-300"
                }`}
              >
                <Sun className="h-4 w-4" /> Light Mode
              </button>
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-zinc-500 dark:text-zinc-400">
              Display Name
            </label>
            <input
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-zinc-500 dark:text-zinc-400">
              Default AI Model
            </label>
            <select
              value={defaultModelId}
              onChange={(e) => setDefaultModelId(e.target.value)}
              className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100"
            >
              <option value="">Auto-select first enabled model</option>
              {chatModels.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  [{m.provider_name}] {m.display_name}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-2 border-t border-zinc-200 pt-3 dark:border-zinc-800">
            <p className="text-xs font-medium text-zinc-500 dark:text-zinc-400">
              Change Password (Optional)
            </p>
            <input
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Current password"
              className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100"
            />
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="New password (min 8 chars)"
              className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100"
            />
          </div>

          {error && (
            <p className="rounded-lg bg-red-500/15 p-2.5 text-xs text-red-500">
              {error}
            </p>
          )}
          {savedNotice && (
            <p className="rounded-lg bg-emerald-500/15 p-2.5 text-xs text-emerald-500">
              Settings updated.
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-zinc-300 px-4 py-2 text-sm font-medium text-zinc-700 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {saving && <Loader2 className="h-4 w-4 animate-spin" />}
              Save Changes
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
