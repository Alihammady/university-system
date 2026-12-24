"use client";

import { useTranslations } from "next-intl";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { Icon } from "./icons";

export function fileSize(bytes: number | null | undefined, fmt: ReturnType<typeof useFmt>) {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${fmt.number(Math.max(1, Math.round(bytes / 1024)))} KB`;
  return `${fmt.number(Math.round((bytes / (1024 * 1024)) * 10) / 10)} MB`;
}

/** Download link for a file material. It refreshes an expired session first, then lets the
 *  browser download from the API (served as an attachment). */
export function FileLink({ id, title, filename, size }: { id: string; title: string; filename?: string | null; size?: number | null }) {
  const t = useTranslations("platform.files");
  const fmt = useFmt();
  const href = `/api/v1/materials/${id}/download`;
  return (
    <a
      href={href}
      download
      onClick={async (event) => {
        event.preventDefault();
        await api("/me").catch(() => null);
        window.location.href = href;
      }}
      className="group inline-flex max-w-full items-center gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm shadow-sm transition hover:border-brand-300 hover:bg-brand-50"
    >
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-brand-50 text-brand-600 group-hover:bg-white">
        <Icon name="requests" className="h-4 w-4" />
      </span>
      <span className="min-w-0">
        <span className="block truncate font-medium text-slate-900">{title}</span>
        <span className="block truncate text-xs text-slate-500" dir="ltr">
          {[filename, fileSize(size, fmt)].filter(Boolean).join(" · ")}
        </span>
      </span>
      <span className="ms-2 shrink-0 text-xs font-medium text-brand-700">{t("download")}</span>
    </a>
  );
}
