"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocale } from "next-intl";
import { useEffect } from "react";
import { api, ApiError, setApiLocale } from "./api";
import type { Me, Role } from "./types";

export function useMe() {
  return useQuery<Me | null>({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<Me>("/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 60_000,
  });
}

export function useApiLocale() {
  const locale = useLocale();
  useEffect(() => setApiLocale(locale), [locale]);
  setApiLocale(locale);
}

export function useLogout() {
  const client = useQueryClient();
  return async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    client.clear();
  };
}

export function homeFor(role: Role | null | undefined): string {
  if (role === "student") return "/student";
  if (role === "instructor") return "/instructor";
  if (role) return "/admin";
  return "/login";
}

export function can(me: Me | null | undefined, permission: string) {
  return !!me?.permissions.includes(permission);
}
