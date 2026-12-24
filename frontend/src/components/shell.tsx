"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";
import { Link, usePathname, useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useApiLocale, useLogout, useMe } from "@/lib/session";
import type { Me, Role } from "@/lib/types";
import { Icon, LogoMark } from "./icons";
import { ThemeToggle } from "./theme";
import { Loading } from "./ui";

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
      <button
        onClick={toggle}
        className="relative inline-flex h-9 items-center gap-2 rounded-lg px-2.5 text-sm font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
        aria-label={t("notifications")}
        aria-expanded={open}
      >
        <Icon name="bell" />
        <span className="hidden xl:inline">{t("notifications")}</span>
        {unread > 0 && (
          <span className="absolute -top-0.5 start-6 min-w-[1.1rem] rounded-full bg-red-500 px-1 text-center text-[10px] font-semibold leading-[1.1rem] text-white ring-2 ring-white">
            {unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute end-0 z-40 mt-2 w-80 overflow-hidden rounded-xl border border-slate-200 bg-white text-slate-800 shadow-lift">
          <div className="border-b border-slate-100 px-4 py-3 text-sm font-semibold">{t("notifications")}</div>
          <div className="scroll-thin max-h-96 overflow-y-auto">
            {query.data?.items.length ? (
              query.data.items.slice(0, 12).map((n) => (
                <div key={n.id} className="flex gap-3 border-b border-slate-100 px-4 py-3 text-sm last:border-0">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.read_at ? "bg-slate-200" : "bg-brand-500"}`} aria-hidden />
                  <div className="min-w-0">
                    <div className="font-medium text-slate-900">{tn.has(n.type) ? tn(n.type) : n.type}</div>
                    <div className="mt-0.5 truncate text-xs text-slate-500">
                      {[n.payload.course_code, n.payload.title, n.payload.subject, n.payload.status].filter(Boolean).join(" · ")}
                    </div>
                    <div className="mt-0.5 text-xs text-slate-400">{fmt.dateTime(n.created_at)}</div>
                  </div>
                </div>
              ))
            ) : (
              <p className="px-4 py-8 text-center text-sm text-slate-500">{t("noNotifications")}</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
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
  const [drawer, setDrawer] = useState(false);

  useEffect(() => {
    if (!me.isLoading && me.data === null) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [me.isLoading, me.data, router, pathname]);
  useEffect(() => setDrawer(false), [pathname]);

  if (me.isLoading || !me.data) return <Loading />;
  const user = me.data;
  const allowed = user.roles.some((role) => PORTAL_ROLES[portal].includes(role));
  const portals = (Object.keys(PORTAL_ROLES) as Portal[]).filter((p) => user.roles.some((r) => PORTAL_ROLES[p].includes(r)));
  const otherLocale = locale === "ar" ? "en" : "ar";
  const name = fmt.name(user.full_name_en, user.full_name_ar);
  const items = NAV[portal].filter((item) => !item.show || item.show(user));

  const sidebar = (
    <div className="portal-rail-content flex h-full flex-col">
      <div className="rail-brand flex items-center gap-3 px-5 py-6">
        <span className="text-brand-600">
          <LogoMark />
        </span>
        <div className="min-w-0">
          <Link href="/" className="block truncate text-[15px] font-semibold tracking-tight text-slate-900">
            {ts("brand")}
          </Link>
          <div className="truncate text-xs font-medium text-slate-500">{ts(`portal.${portal}`)}</div>
        </div>
      </div>
      {portals.length > 1 && (
        <nav className="mx-4 mb-3 flex rounded-lg bg-slate-100 p-1 text-xs font-medium" aria-label={ts("portals")}>
          {portals.map((p) => (
            <Link
              key={p}
              href={`/${p}`}
              className={`flex-1 truncate rounded-md px-2 py-1.5 text-center transition ${p === portal ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800"}`}
            >
              {ts(`portal.${p}`)}
            </Link>
          ))}
        </nav>
      )}
      <nav className="scroll-thin flex-1 overflow-y-auto px-3 pb-4" aria-label={ts("menu")}>
        <ul className="space-y-0.5">
          {items.map((item) => {
            const active = item.href === pathname || (item.href !== `/${portal}` && pathname.startsWith(item.href));
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`rail-link group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                    active ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  <Icon name={item.key} className={`h-5 w-5 shrink-0 ${active ? "text-brand-600" : "text-slate-400 group-hover:text-slate-500"}`} />
                  <span className="truncate">{t(item.key)}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <div className="rail-account border-t border-slate-100 px-4 py-5">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-brand-600 text-xs font-semibold text-white" aria-hidden>
            {initials(user.full_name_en)}
          </span>
          <div className="min-w-0 text-sm">
            <div className="truncate font-medium text-slate-900">{name}</div>
            <div className="truncate text-xs text-slate-500">{user.roles.map((r) => tr(r)).join(", ")}</div>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-page">
      <aside className="portal-rail fixed inset-y-0 start-0 z-30 hidden w-64 lg:block">{sidebar}</aside>
      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-950/40" onClick={() => setDrawer(false)} aria-hidden />
          <aside className="portal-rail absolute inset-y-0 start-0 w-72 shadow-lift">
            <button
              onClick={() => setDrawer(false)}
              className="absolute end-3 top-4 z-10 rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
              aria-label={ts("menu")}
            >
              <Icon name="close" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}
      <div className="lg:ps-64">
        <header className="workspace-bar sticky top-0 z-20 border-b border-slate-200 bg-white/85 backdrop-blur">
          <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
            <div className="flex items-center gap-3">
              <button
                onClick={() => setDrawer(true)}
                className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
                aria-label={ts("menu")}
              >
                <Icon name="menu" />
              </button>
              <span className="text-sm font-medium text-slate-500 lg:hidden">{ts("brand")}</span>
              <div className="workspace-crumb hidden items-center gap-2 text-sm md:flex">
                <span className="text-slate-500">{ts(`portal.${portal}`)}</span>
                <Icon name="chevron" className="h-4 w-4 text-slate-400 rtl:rotate-180" />
                <span className="font-semibold text-slate-900">{t(items.find((item) => item.href === pathname || (item.href !== `/${portal}` && pathname.startsWith(item.href + "/")))?.key ?? NAV[portal][0].key)}</span>
              </div>
            </div>
            <div className="flex items-center gap-1 sm:gap-2">
              <ThemeToggle />
              <Notifications />
              <Link
                href={pathname}
                locale={otherLocale}
                className="inline-flex h-9 items-center gap-2 rounded-lg px-2.5 text-sm font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
              >
                <Icon name="globe" />
                {ts("switchLanguage")}
              </Link>
              <span className="mx-1 hidden h-6 w-px bg-slate-200 sm:block" aria-hidden />
              <span className="hidden items-center gap-2 text-sm md:flex">
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700" aria-hidden>
                  {initials(user.full_name_en)}
                </span>
                <span className="max-w-[12rem] truncate font-medium text-slate-700">{name} · {user.roles.map((r) => tr(r)).join(", ")}</span>
              </span>
              <button
                className="inline-flex h-9 items-center gap-2 rounded-lg px-2.5 text-sm font-medium text-slate-600 transition hover:bg-red-50 hover:text-red-700"
                aria-label={ts("logout")}
                onClick={async () => {
                  await logout();
                  router.replace("/login");
                }}
              >
                <Icon name="logout" />
                <span className="hidden sm:inline">{ts("logout")}</span>
              </button>
            </div>
          </div>
        </header>
        <main className="workspace-main mx-auto min-w-0 max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
          {allowed ? (
            children
          ) : (
            <div className="mx-auto max-w-lg rounded-2xl border border-slate-200 bg-white p-8 text-center shadow-card">
              <span className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-amber-50 text-amber-600">
                <Icon name="audit" className="h-6 w-6" />
              </span>
              <p className="mb-4 text-sm text-slate-600">{ts("noAccess")}</p>
              <Link className="inline-flex rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700" href="/">
                {ts("goHome")}
              </Link>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
