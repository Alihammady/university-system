"use client";

import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { THEME_KEY } from "@/lib/theme-script";
import { Icon } from "./icons";

const KEY = THEME_KEY;

function stored(): "light" | "dark" | null {
  try {
    const value = localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null;
  }
}

/** Light/dark switch. Without a saved choice it follows the system setting and its changes. */
export function ThemeToggle({ className = "" }: { className?: string }) {
  const t = useTranslations("platform.theme");
  const [dark, setDark] = useState(false);

  useEffect(() => {
    setDark(document.documentElement.classList.contains("dark"));
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const follow = (event: MediaQueryListEvent) => {
      if (stored()) return;
      document.documentElement.classList.toggle("dark", event.matches);
      setDark(event.matches);
    };
    media.addEventListener("change", follow);
    return () => media.removeEventListener("change", follow);
  }, []);

  const toggle = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    try {
      localStorage.setItem(KEY, next ? "dark" : "light");
    } catch {
      // Private mode: the choice lasts for this page only.
    }
    setDark(next);
  };

  const label = dark ? t("light") : t("dark");
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={label}
      title={label}
      className={`inline-flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 transition hover:bg-slate-100 hover:text-slate-900 ${className}`}
    >
      <Icon name={dark ? "sun" : "moon"} />
    </button>
  );
}
