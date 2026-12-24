"use client";

import { useFormatter, useLocale } from "next-intl";

export function useFmt() {
  const format = useFormatter();
  const locale = useLocale();
  return {
    locale,
    dateTime: (value?: string | null) =>
      value ? format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" }) : "—",
    date: (value?: string | null) =>
      value ? format.dateTime(new Date(value.length === 10 ? `${value}T12:00:00Z` : value), { dateStyle: "medium" }) : "—",
    number: (value?: number | string | null, digits = 2) =>
      value === null || value === undefined || value === "" ? "—" : format.number(Number(value), { maximumFractionDigits: digits }),
    pct: (value?: number | string | null) =>
      value === null || value === undefined ? "—" : format.number(Number(value) / 100, { style: "percent", maximumFractionDigits: 1 }),
    time: (value: string) => value.slice(0, 5),
    name: (en?: string | null, ar?: string | null) => (locale === "ar" ? ar || en : en || ar) || "—",
  };
}
