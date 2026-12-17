import createMiddleware from "next-intl/middleware";
import { NextResponse, type NextRequest } from "next/server";
import { routing } from "./i18n/routing";

const intl = createMiddleware(routing);
const PORTALS = ["student", "instructor", "admin"];

// Convenience only: unauthenticated visitors are sent to the login page. The Core API checks
// every request again, so this is never the security boundary (architecture §3).
export default function middleware(request: NextRequest) {
  const [, locale, section] = request.nextUrl.pathname.split("/");
  const signedIn = request.cookies.has("access") || request.cookies.has("refresh");
  if (PORTALS.includes(section) && !signedIn) {
    const url = request.nextUrl.clone();
    url.pathname = `/${routing.locales.includes(locale as never) ? locale : "en"}/login`;
    url.searchParams.set("next", request.nextUrl.pathname);
    return NextResponse.redirect(url);
  }
  return intl(request);
}

export const config = { matcher: ["/((?!api|_next|_vercel|.*\\..*).*)"] };
