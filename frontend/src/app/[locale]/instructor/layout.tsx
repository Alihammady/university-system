import type { ReactNode } from "react";
import { PortalShell } from "@/components/shell";

export default function Layout({ children }: { children: ReactNode }) {
  return <PortalShell portal="instructor">{children}</PortalShell>;
}
