"use client";

import { useCallback, useEffect, useState } from "react";

export type ThemeMode = "dark" | "light";

const STORAGE_KEY = "ai_workspace_theme";

export function useTheme(initialTheme?: ThemeMode) {
  const [theme, setThemeState] = useState<ThemeMode>(initialTheme ?? "dark");

  const applyDomTheme = useCallback((mode: ThemeMode) => {
    const root = document.documentElement;
    if (mode === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, []);

  useEffect(() => {
    const saved = window.localStorage.getItem(STORAGE_KEY) as ThemeMode | null;
    const resolved = saved === "light" || saved === "dark" ? saved : initialTheme ?? "dark";
    setThemeState(resolved);
    applyDomTheme(resolved);
  }, [applyDomTheme, initialTheme]);

  const setTheme = useCallback(
    (mode: ThemeMode) => {
      setThemeState(mode);
      window.localStorage.setItem(STORAGE_KEY, mode);
      applyDomTheme(mode);
    },
    [applyDomTheme]
  );

  const toggleTheme = useCallback(() => {
    setTheme(theme === "dark" ? "light" : "dark");
  }, [theme, setTheme]);

  return { theme, setTheme, toggleTheme };
}
