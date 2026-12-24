// Shared by the server layout (<head>) and the client ThemeToggle. Static code only.
export const THEME_KEY = "theme";

/** Runs before the first paint so the saved light/dark choice never flashes. */
export const THEME_SCRIPT = `(function(){try{var t=localStorage.getItem("${THEME_KEY}");var d=t?t==="dark":window.matchMedia("(prefers-color-scheme: dark)").matches;document.documentElement.classList.toggle("dark",d)}catch(e){}})();`;
