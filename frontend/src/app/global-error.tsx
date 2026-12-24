"use client";

import { useEffect } from "react";

// A new build replaces the script files an already open tab expects. Reload once so the tab
// picks up the new build instead of showing a blank error page.
function isStaleBuild(error: Error) {
  return /ChunkLoadError|Loading chunk|Loading CSS chunk|Failed to fetch dynamically imported module/i.test(
    `${error.name} ${error.message}`,
  );
}

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    if (isStaleBuild(error) && !sessionStorage.getItem("reloaded-after-build")) {
      sessionStorage.setItem("reloaded-after-build", "1");
      window.location.reload();
    }
  }, [error]);
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", padding: "3rem", textAlign: "center" }}>
        <h1>Something went wrong / حدث خطأ</h1>
        <p>Reload the page. If it happens again, sign in again.</p>
        <button onClick={() => (isStaleBuild(error) ? window.location.reload() : reset())} style={{ padding: "0.5rem 1rem" }}>
          Reload / إعادة التحميل
        </button>
      </body>
    </html>
  );
}
