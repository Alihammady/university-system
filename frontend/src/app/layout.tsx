import type { ReactNode } from "react";

// The <html> element is rendered by [locale]/layout.tsx so lang and dir follow the locale.
export default function RootLayout({ children }: { children: ReactNode }) {
  return children;
}
