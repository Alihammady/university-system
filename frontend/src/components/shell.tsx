"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";
import { Link, usePathname, useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useApiLocale, useLogout, useMe } from "@/lib/session";
import type { Me, Role } from "@/lib/types";
import { Button, Loading } from "./ui";

export type Portal = "student" | "instructor" | "admin";
const PORTAL_ROLES: Record<Portal, Role[]> = {
  student: ["student"],
  instructor: ["instructor"],
  admin: ["admin", "registrar", "dept_head"],
};

type NavItem = { href: string; key: string; show?: (me: Me) => boolean };
// Shared LMS pages (calendar, messages, profile) exist under every portal.
const shared = (portal: Portal): NavItem[] => [
  { href: `/${portal}/calendar`, key: "calendar" },
  { href: `/${portal}/messages`, key: "messages" },
  { href: `/${portal}/profile`, key: "profile" },
];

const NAV: Record<Portal, NavItem[]> = {
  student: [
    { href: "/student", key: "dashboard" },
    { href: "/student/courses", key: "courses" },
    { href: "/student/assessments", key: "assessments" },
    { href: "/student/grades", key: "grades" },
    { href: "/student/attendance", key: "attendance" },
    { href: "/student/registration", key: "registration" },
    { href: "/student/schedule", key: "schedule" },
    { href: "/student/requests", key: "requests" },
    ...shared("student"),
  ],
  instructor: [
    { href: "/instructor", key: "mySections" },
    { href: "/instructor/banks", key: "questionBanks", show: (me) => can(me, "question_bank:write") },
    ...shared("instructor"),
  ],
  admin: [
    { href: "/admin", key: "overview" },
    { href: "/admin/users", key: "users", show: (me) => can(me, "user:read") || can(me, "account:manage_academic") },
    { href: "/admin/catalog", key: "catalog", show: (me) => can(me, "catalog:write") || can(me, "section:read") },
    { href: "/admin/students", key: "students", show: (me) => can(me, "student_record:read") },
    { href: "/admin/grades", key: "gradePublication", show: (me) => can(me, "grade:publish") },
    { href: "/admin/approvals", key: "approvals" },
    { href: "/admin/requests", key: "requests", show: (me) => can(me, "request:read_assigned") },
    { href: "/admin/audit", key: "audit", show: (me) => can(me, "audit:read") },
    // ML risk alerts are a future enhancement (ADR-025): kept, labelled as a preview.
    { href: "/admin/risk", key: "riskAlerts", show: (me) => can(me, "risk_alert:read") },
    ...shared("admin"),
  ],
};

type Notification = { id: string; type: string; payload: Record<string, unknown>; read_at: string | null; created_at: string };

function Notifications() {
  const t = useTranslations("shell");
  const tn = useTranslations("notifications");
  const fmt = useFmt();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api<{ items: Notification[] }>("/me/notifications"),
    refetchInterval: 60_000,
  });
  const unread = query.data?.items.filter((n) => !n.read_at).length ?? 0;
  const toggle = async () => {
    setOpen(!open);
    if (!open && unread) {
      await api("/me/notifications/read", { method: "POST" });
      client.invalidateQueries({ queryKey: ["notifications"] });
    }
  };
  return (
    <div className="relative">
      <button onClick={toggle} className="relative rounded-md px-2 py-1 text-sm hover:bg-white/10" aria-label={t("notifications")}>
        {t("notifications")}
        {unread > 0 && <span className="ms-1 rounded-full bg-red-500 px-1.5 text-xs text-white">{unread}</span>}
      </button>
      {open && (
        <div className="absolute end-0 z-40 mt-2 w-80 rounded-md border bg-white p-2 text-slate-800 shadow-lg">
          {query.data?.items.length ? (
            query.data.items.slice(0, 12).map((n) => (
              <div key={n.id} className="border-b border-slate-100 px-2 py-2 text-sm last:border-0">
                <div className="font-medium">{tn.has(n.type) ? tn(n.type) : n.type}</div>
                <div className="text-xs text-slate-500">
                  {[n.payload.course_code, n.payload.title, n.payload.status].filter(Boolean).join(" · ")} — {fmt.dateTime(n.created_at)}
                </div>
              </div>
            ))
          ) : (
            <p className="p-3 text-sm text-slate-500">{t("noNotifications")}</p>
          )}
        </div>
      )}
    </div>
  );
}

export function PortalShell({ portal, children }: { portal: Portal; children: ReactNode }) {
  useApiLocale();
  const t = useTranslations("nav");
  const ts = useTranslations("shell");
  const tr = useTranslations("roles");
  const locale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const me = useMe();
  const logout = useLogout();
  const fmt = useFmt();

  useEffect(() => {
    if (!me.isLoading && me.data === null) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [me.isLoading, me.data, router, pathname]);

  if (me.isLoading || !me.data) return <Loading />;
  const user = me.data;
  const allowed = user.roles.some((role) => PORTAL_ROLES[portal].includes(role));
  const portals = (Object.keys(PORTAL_ROLES) as Portal[]).filter((p) => user.roles.some((r) => PORTAL_ROLES[p].includes(r)));
  const otherLocale = locale === "ar" ? "en" : "ar";

  return (
    <div className="min-h-screen">
      <header className="bg-brand-900 text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-4">
            <Link href="/" className="text-lg font-semibold">
              {ts("brand")}
            </Link>
            {portals.length > 1 && (
              <nav className="flex gap-1 text-sm" aria-label={ts("portals")}>
                {portals.map((p) => (
                  <Link key={p} href={`/${p}`} className={`rounded px-2 py-1 ${p === portal ? "bg-white/20" : "hover:bg-white/10"}`}>
                    {ts(`portal.${p}`)}
                  </Link>
                ))}
              </nav>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <Notifications />
            <Link href={pathname} locale={otherLocale} className="rounded px-2 py-1 hover:bg-white/10">
              {ts("switchLanguage")}
            </Link>
            <span className="hidden sm:inline">
              {fmt.name(user.full_name_en, user.full_name_ar)} · {user.roles.map((r) => tr(r)).join(", ")}
            </span>
            <Button
              variant="secondary"
              className="!py-1"
              onClick={async () => {
                await logout();
                router.replace("/login");
              }}
            >
              {ts("logout")}
            </Button>
          </div>
        </div>
      </header>
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 md:flex-row">
        <nav className="md:w-56 md:shrink-0" aria-label={ts("menu")}>
          <ul className="flex flex-wrap gap-1 md:flex-col">
            {NAV[portal]
              .filter((item) => !item.show || item.show(user))
              .map((item) => {
                const active = item.href === pathname || (item.href !== `/${portal}` && pathname.startsWith(item.href));
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      className={`block rounded-md px-3 py-2 text-sm ${active ? "bg-brand-600 text-white" : "text-slate-700 hover:bg-white"}`}
                    >
                      {t(item.key)}
                    </Link>
                  </li>
                );
              })}
          </ul>
        </nav>
        <main className="min-w-0 flex-1">
          {allowed ? (
            children
          ) : (
            <div className="rounded-lg border bg-white p-6 text-sm">
              <p className="mb-3">{ts("noAccess")}</p>
              <Link className="text-brand-700 underline" href="/">
                {ts("goHome")}
              </Link>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
