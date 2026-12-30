import type { ReactNode, SVGProps } from "react";

// A small, consistent outline icon set (24×24, 1.75 stroke). Decorative: hidden from assistive tech.
const shapes: Record<string, ReactNode> = {
  dashboard: (<><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="4.5" rx="1.5" /><rect x="13.5" y="11" width="7" height="9.5" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /></>),
  courses: (<><path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v15H5.5A1.5 1.5 0 0 0 4 20.5z" /><path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H13v15h5.5a1.5 1.5 0 0 1 1.5 1.5z" /></>),
  assessments: (<><rect x="5" y="4" width="14" height="17" rx="2" /><path d="M9 4.5h6V7H9z" /><path d="m9 13 2 2 4-4" /></>),
  grades: (<><path d="M4 20h16" /><rect x="5.5" y="11" width="3" height="7" rx="0.75" /><rect x="10.5" y="7" width="3" height="11" rx="0.75" /><rect x="15.5" y="4" width="3" height="14" rx="0.75" /></>),
  attendance: (<><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 9.5h17M8 3v4M16 3v4" /><path d="m9 15 2 2 4-4" /></>),
  registration: (<><rect x="4" y="4" width="16" height="16" rx="3" /><path d="M12 8.5v7M8.5 12h7" /></>),
  schedule: (<><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>),
  requests: (<><path d="M4 13.5 6.5 5h11L20 13.5V19a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19z" /><path d="M4 13.5h4.5l1 2h5l1-2H20" /></>),
  calendar: (<><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 9.5h17M8 3v4M16 3v4" /><path d="M8 13h.01M12 13h.01M16 13h.01M8 16.5h.01M12 16.5h.01" /></>),
  messages: (<><path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 3.5V17A2.5 2.5 0 0 1 4 14.5z" /><path d="M8.5 9.5h7M8.5 12.5h4.5" /></>),
  profile: (<><circle cx="12" cy="8.5" r="3.75" /><path d="M4.75 20a7.25 7.25 0 0 1 14.5 0" /></>),
  questionBanks: (<><path d="m12 3.5 8.5 4.5-8.5 4.5L3.5 8z" /><path d="m3.5 12 8.5 4.5 8.5-4.5" /><path d="m3.5 16 8.5 4.5 8.5-4.5" /></>),
  overview: (<><path d="M4 19.5h16" /><path d="m5 15 4.5-4.5 3.5 3 6-6.5" /><path d="M15 7h4v4" /></>),
  users: (<><circle cx="9" cy="8.5" r="3.25" /><path d="M3 19.5a6 6 0 0 1 12 0" /><circle cx="17" cy="9.5" r="2.5" /><path d="M16.5 14.6a4.5 4.5 0 0 1 4.5 4.9" /></>),
  catalog: (<><path d="M4 9.5 12 4.5l8 5" /><path d="M5.5 10v7.5M9.5 10v7.5M14.5 10v7.5M18.5 10v7.5" /><path d="M3.5 19.5h17" /></>),
  students: (<><path d="m2.5 9.5 9.5-4.5 9.5 4.5-9.5 4.5z" /><path d="M6.5 11.5v4.5c1.5 1.5 3.5 2.25 5.5 2.25s4-.75 5.5-2.25v-4.5" /><path d="M21.5 9.5v5" /></>),
  gradePublication: (<><circle cx="12" cy="9.5" r="5.5" /><path d="m9.5 9.5 1.75 1.75 3.25-3.25" /><path d="m8.5 14.5-1.5 6 5-2.5 5 2.5-1.5-6" /></>),
  approvals: (<><circle cx="12" cy="12" r="8.5" /><path d="m8.5 12 2.5 2.5 4.5-5" /></>),
  audit: (<><path d="M12 3.5 19 6v5.5c0 4.5-3 8-7 9.5-4-1.5-7-5-7-9.5V6z" /><path d="M9 12h6M9 15h4" /></>),
  riskAlerts: (<><path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" /><path d="M18.5 15.5 19.25 17.75 21.5 18.5 19.25 19.25 18.5 21.5 17.75 19.25 15.5 18.5 17.75 17.75z" /></>),
  mySections: (<><path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v15H5.5A1.5 1.5 0 0 0 4 20.5z" /><path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H13v15h5.5a1.5 1.5 0 0 1 1.5 1.5z" /></>),
  bell: (<><path d="M6 10a6 6 0 1 1 12 0c0 4 1.5 6 2 6.5H4c.5-.5 2-2.5 2-6.5z" /><path d="M10 19.5a2 2 0 0 0 4 0" /></>),
  globe: (<><circle cx="12" cy="12" r="8.5" /><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.5s-1 6-3.5 8.5c-2.5-2.5-3.5-5.5-3.5-8.5s1-6 3.5-8.5z" /></>),
  logout: (<><path d="M14 4.5h3.5A1.5 1.5 0 0 1 19 6v12a1.5 1.5 0 0 1-1.5 1.5H14" /><path d="M10 8 6 12l4 4M6 12h9.5" /></>),
  menu: (<><path d="M4 7h16M4 12h16M4 17h16" /></>),
  close: (<><path d="m6 6 12 12M18 6 6 18" /></>),
  chevron: (<><path d="m9 6 6 6-6 6" /></>),
  check: (<><path d="m5 12.5 4.5 4.5L19 7.5" /></>),
  file: (<><path d="M14 3.5H7A1.5 1.5 0 0 0 5.5 5v14A1.5 1.5 0 0 0 7 20.5h10a1.5 1.5 0 0 0 1.5-1.5V8z" /><path d="M14 3.5V8h4.5" /><path d="M9 13h6M9 16.5h4" /></>),
  paperclip: (<><path d="m19.5 11.5-7.4 7.4a4.75 4.75 0 0 1-6.7-6.7l7.75-7.75a3.25 3.25 0 0 1 4.6 4.6l-7.6 7.6a1.75 1.75 0 0 1-2.5-2.5l6.85-6.85" /></>),
  sun: (<><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4" /></>),
  play: (<><circle cx="12" cy="12" r="8.5" /><path d="m10.5 9 4.5 3-4.5 3z" /></>),
  moon: (<><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" /></>),
};

export type IconName = keyof typeof shapes;

export function Icon({ name, className = "h-5 w-5", ...props }: { name: string } & SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" aria-hidden focusable="false" className={className} {...props}>
      {shapes[name] ?? shapes.dashboard}
    </svg>
  );
}

/** Layered pages in a rounded square. */
export function LogoMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden focusable="false" className={className}>
      <rect width="32" height="32" rx="9" fill="currentColor" />
      <path d="m6 12 10-5 10 5-10 5z" fill="#e3f2be" />
      <path d="m6 16 10 5 10-5M6 20l10 5 10-5" fill="none" stroke="#e3f2be" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
