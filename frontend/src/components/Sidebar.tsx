"use client";

import Link from "next/link";
import { useState } from "react";
import {
  Activity,
  BarChart3,
  FolderKanban,
  LogOut,
  MessageSquare,
  Plus,
  Search,
  Settings,
  Sparkles,
  Trash2,
  User as UserIcon,
  X,
} from "lucide-react";
import type {
  ConversationInfo,
  ProjectInfo,
  UserProfile,
} from "@/types/workspace";

interface SidebarProps {
  open: boolean;
  conversations: ConversationInfo[];
  activeConversationId: string | null;
  projects: ProjectInfo[];
  selectedProjectId: string | null;
  searchQuery: string;
  user: UserProfile | null;
  authEnabled: boolean;
  onCloseMobile: () => void;
  onNewChat: () => void;
  onSearchChange: (q: string) => void;
  onSelectConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
  onSelectProject: (projectId: string | null) => void;
  onCreateProject: (name: string) => Promise<void>;
  onDeleteProject: (projectId: string) => Promise<void>;
  onOpenSettings: () => void;
  onOpenUsage: () => void;
  onLogout: () => Promise<void>;
}

export function Sidebar({
  open,
  conversations,
  activeConversationId,
  projects,
  selectedProjectId,
  searchQuery,
  user,
  authEnabled,
  onCloseMobile,
  onNewChat,
  onSearchChange,
  onSelectConversation,
  onDeleteConversation,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
  onOpenSettings,
  onOpenUsage,
  onLogout,
}: SidebarProps) {
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [projectName, setProjectName] = useState("");

  async function handleCreateProject(e: React.FormEvent) {
    e.preventDefault();
    if (!projectName.trim()) return;
    await onCreateProject(projectName.trim());
    setProjectName("");
    setNewProjectOpen(false);
  }

  return (
    <>
      {/* Mobile backdrop */}
      {open && (
        <div
          className="fixed inset-0 z-30 bg-black/50 lg:hidden"
          onClick={onCloseMobile}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-zinc-200 bg-zinc-100/95 backdrop-blur transition-transform duration-200 dark:border-zinc-800 dark:bg-zinc-950 lg:static lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full lg:hidden"
        }`}
      >
        {/* Top brand + New Chat */}
        <div className="flex items-center justify-between gap-2 p-3.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
              <Sparkles className="h-4 w-4" />
            </div>
            <span className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
              AI Workspace
            </span>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded-lg p-1 text-zinc-500 hover:bg-zinc-200 dark:hover:bg-zinc-800 lg:hidden"
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-2.5 px-3 pb-3">
          <button
            type="button"
            onClick={onNewChat}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-3 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-500"
          >
            <Plus className="h-4 w-4" />
            New Chat
          </button>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-zinc-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search conversations..."
              className="w-full rounded-lg border border-zinc-300 bg-white py-1.5 pl-8 pr-3 text-xs text-zinc-900 placeholder:text-zinc-400 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
            />
          </div>
        </div>

        {/* Scrollable Projects & History */}
        <div className="flex-1 space-y-5 overflow-y-auto px-3 py-2">
          {/* Projects */}
          <div>
            <div className="mb-1.5 flex items-center justify-between px-1.5">
              <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                <FolderKanban className="h-3.5 w-3.5" /> Projects
              </span>
              <button
                type="button"
                onClick={() => setNewProjectOpen((p) => !p)}
                className="rounded p-0.5 text-zinc-500 hover:bg-zinc-200 dark:hover:bg-zinc-800"
                title="Create project"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>

            {newProjectOpen && (
              <form onSubmit={(e) => void handleCreateProject(e)} className="mb-2 flex gap-1.5">
                <input
                  type="text"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  placeholder="Project name..."
                  className="min-w-0 flex-1 rounded-lg border border-zinc-300 bg-white px-2.5 py-1 text-xs text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
                />
                <button
                  type="submit"
                  className="rounded-lg bg-indigo-600 px-2.5 py-1 text-xs font-medium text-white"
                >
                  Add
                </button>
              </form>
            )}

            <div className="space-y-0.5">
              <button
                type="button"
                onClick={() => onSelectProject(null)}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                  selectedProjectId === null
                    ? "bg-zinc-200/80 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100"
                    : "text-zinc-600 hover:bg-zinc-200/50 dark:text-zinc-400 dark:hover:bg-zinc-900"
                }`}
              >
                <span>All Conversations</span>
              </button>

              {projects.map((proj) => (
                <div
                  key={proj.id}
                  className={`group flex items-center justify-between rounded-lg px-2.5 py-1.5 text-xs transition ${
                    selectedProjectId === proj.id
                      ? "bg-zinc-200/80 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100"
                      : "text-zinc-600 hover:bg-zinc-200/50 dark:text-zinc-400 dark:hover:bg-zinc-900"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectProject(proj.id)}
                    className="min-w-0 flex-1 truncate text-left"
                  >
                    {proj.name}
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeleteProject(proj.id)}
                    className="hidden rounded p-0.5 text-zinc-400 hover:text-red-500 group-hover:inline-flex"
                    title="Delete project"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Chat History */}
          <div>
            <div className="mb-1.5 px-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
              Chat History
            </div>
            {conversations.length === 0 ? (
              <p className="px-2 py-3 text-xs text-zinc-500 dark:text-zinc-500">
                No conversations yet. Start a new chat above.
              </p>
            ) : (
              <div className="space-y-1">
                {conversations.map((convo) => {
                  const active = convo.id === activeConversationId;
                  return (
                    <div
                      key={convo.id}
                      className={`group flex items-center gap-2 rounded-lg px-2.5 py-2 text-xs transition ${
                        active
                          ? "bg-indigo-600/15 font-medium text-indigo-700 dark:text-indigo-300"
                          : "text-zinc-700 hover:bg-zinc-200/60 dark:text-zinc-300 dark:hover:bg-zinc-900"
                      }`}
                    >
                      <MessageSquare className="h-3.5 w-3.5 shrink-0 opacity-70" />
                      <button
                        type="button"
                        onClick={() => onSelectConversation(convo.id)}
                        className="min-w-0 flex-1 truncate text-left"
                      >
                        {convo.title}
                      </button>
                      <button
                        type="button"
                        onClick={() => onDeleteConversation(convo.id)}
                        className="hidden rounded p-0.5 text-zinc-400 hover:text-red-500 group-hover:inline-flex"
                        aria-label="Delete conversation"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Footer: Usage, Diagnostics, Settings, User */}
        <div className="space-y-1 border-t border-zinc-200 p-3 dark:border-zinc-800">
          <button
            type="button"
            onClick={onOpenUsage}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium text-zinc-700 transition hover:bg-zinc-200/70 dark:text-zinc-300 dark:hover:bg-zinc-900"
          >
            <BarChart3 className="h-4 w-4 text-indigo-500" />
            Usage &amp; Costs
          </button>

          <Link
            href="/diagnostics"
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium text-zinc-700 transition hover:bg-zinc-200/70 dark:text-zinc-300 dark:hover:bg-zinc-900"
          >
            <Activity className="h-4 w-4 text-emerald-500" />
            System Diagnostics
          </Link>

          <button
            type="button"
            onClick={onOpenSettings}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium text-zinc-700 transition hover:bg-zinc-200/70 dark:text-zinc-300 dark:hover:bg-zinc-900"
          >
            <Settings className="h-4 w-4 text-zinc-500" />
            Settings
          </button>

          <div className="mt-2 flex items-center justify-between gap-2 rounded-xl border border-zinc-200 bg-white px-2.5 py-2 dark:border-zinc-800 dark:bg-zinc-900">
            <div className="flex min-w-0 items-center gap-2">
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-500/15 text-indigo-600 dark:text-indigo-400">
                <UserIcon className="h-3.5 w-3.5" />
              </div>
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-zinc-900 dark:text-zinc-100">
                  {user?.display_name ?? "Workspace User"}
                </p>
                <p className="truncate text-[11px] text-zinc-500">
                  {user?.email ?? "local-dev"}
                </p>
              </div>
            </div>
            {authEnabled && (
              <button
                type="button"
                onClick={() => void onLogout()}
                title="Sign out"
                className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-red-500 dark:hover:bg-zinc-800"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </aside>
    </>
  );
}
