"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { Icon } from "./icons";
import { Notice } from "./ui";

export function fileSize(bytes: number | null | undefined, fmt: ReturnType<typeof useFmt>) {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${fmt.number(Math.max(1, Math.round(bytes / 1024)))} KB`;
  return `${fmt.number(Math.round((bytes / (1024 * 1024)) * 10) / 10)} MB`;
}

/** Files students can attach to one assignment submission (the API enforces the same limits). */
export const MAX_SUBMISSION_FILES = 5;
export const MAX_FILE_BYTES = 25 * 1024 * 1024;
/** The upload allowlist of the API (app/core/scanning.py), for the file picker. */
export const ACCEPTED_FILES = ".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.png,.jpg,.jpeg,.gif,.mp4,.mp3,.txt,.csv,.md,.zip";
export const fileInputClass =
  "block w-full rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-3 text-sm text-slate-600 file:me-3 file:rounded-md file:border-0 file:bg-brand-600 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-white hover:border-brand-400";

export type AttachedFile = { id: string; filename: string; size_bytes: number };

/** Download link for an uploaded file (a material by default, or any `href` such as a submission
 *  file). It refreshes an expired session first, then lets the browser download from the API
 *  (served as an attachment). */
export function FileLink({ id, title, filename, size, href: path }: { id: string; title: string; filename?: string | null; size?: number | null; href?: string }) {
  const t = useTranslations("platform.files");
  const fmt = useFmt();
  const href = path ?? `/api/v1/materials/${id}/download`;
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
        <Icon name="file" className="h-4 w-4" />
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

/** Whether chosen files are within the limits (the API checks types and contents). */
export function filesOk(files: File[]) {
  return files.length <= MAX_SUBMISSION_FILES && files.every((f) => f.size <= MAX_FILE_BYTES);
}

/** Attach files to a submission: pick from one or several folders, remove any before sending.
 *  Not placed inside a <label> (Field): its own label opens the file dialog. */
export function FilePicker({ files, onChange }: { files: File[]; onChange: (files: File[]) => void }) {
  const t = useTranslations("platform.files");
  const fmt = useFmt();
  const [inputKey, setInputKey] = useState(0);
  const tooBig = files.find((f) => f.size > MAX_FILE_BYTES);
  return (
    <div className="space-y-2 text-sm">
      <div>
        <span className="mb-1.5 block font-medium text-slate-700">{t("attach")}</span>
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-2 font-medium text-slate-700 transition focus-within:ring-4 focus-within:ring-brand-500/15 hover:border-brand-400 hover:text-brand-700">
          <Icon name="paperclip" className="h-4 w-4" />
          {t("addFiles")}
          <input
            key={inputKey}
            type="file"
            multiple
            accept={ACCEPTED_FILES}
            className="sr-only"
            onChange={(e) => {
              const chosen = Array.from(e.target.files ?? []);
              if (chosen.length) onChange([...files, ...chosen]);
              setInputKey((k) => k + 1);
            }}
          />
        </label>
        <span className="mt-1.5 block text-xs leading-5 text-slate-500">{t("attachHint", { n: MAX_SUBMISSION_FILES })}</span>
      </div>
      {files.length > 0 && (
        <ul className="space-y-1.5">
          {files.map((f, i) => (
            <li key={`${i}-${f.name}`} className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3 py-1.5">
              <span className="flex min-w-0 items-center gap-2">
                <Icon name="file" className="h-4 w-4 shrink-0 text-slate-400" />
                <span className="truncate" dir="auto">{f.name}</span>
                <span className={`shrink-0 text-xs ${f.size > MAX_FILE_BYTES ? "font-medium text-red-700" : "text-slate-500"}`} dir="ltr">{fileSize(f.size, fmt) || "0 KB"}</span>
              </span>
              <button type="button" onClick={() => onChange(files.filter((_, j) => j !== i))} className="shrink-0 rounded px-1 text-xs font-medium text-slate-500 hover:text-red-700">
                {t("remove")}
              </button>
            </li>
          ))}
        </ul>
      )}
      {files.length > MAX_SUBMISSION_FILES && <Notice tone="amber">{t("tooMany", { n: MAX_SUBMISSION_FILES })}</Notice>}
      {tooBig && <Notice tone="amber">{t("tooBig", { name: tooBig.name })}</Notice>}
    </div>
  );
}

/** The files attached to a submission, each with a download link. `heading` titles the list like
 *  the sections around it (grading); otherwise it has a small label (a student's attempt). */
export function SubmissionFiles({ files, heading = false }: { files: AttachedFile[] | undefined; heading?: boolean }) {
  const t = useTranslations("platform.files");
  if (!files?.length) return null;
  return (
    <div>
      {heading ? <h3 className="mb-1 text-sm font-medium">{t("attached")}</h3> : <div className="mb-1 text-xs text-slate-500">{t("attached")}</div>}
      <ul className="flex flex-wrap gap-2">
        {files.map((f) => (
          <li key={f.id} className="max-w-full">
            <FileLink id={f.id} title={f.filename} size={f.size_bytes} href={`/api/v1/submission-files/${f.id}/download`} />
          </li>
        ))}
      </ul>
    </div>
  );
}
