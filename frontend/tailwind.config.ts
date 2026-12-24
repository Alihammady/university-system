import type { Config } from "tailwindcss";

// Design tokens. Colours are CSS variables (src/app/globals.css) so light and dark themes swap
// the whole palette at once; components keep plain classes such as bg-white or text-slate-700.
// Layout uses logical properties only (ms/me/ps/pe/start/end) for RTL (ADR-011).
const scale = (name: string, steps: number[]) =>
  Object.fromEntries(steps.map((step) => [step, `rgb(var(--${name}-${step}) / <alpha-value>)`]));
const STEPS = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950];

export default {
  content: ["./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        slate: scale("slate", STEPS),
        brand: scale("brand", STEPS),
        red: scale("red", STEPS),
        amber: scale("amber", STEPS),
        emerald: scale("emerald", STEPS),
        page: "rgb(var(--page) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI Variable Text", "Segoe UI", "Noto Sans Arabic", "Tahoma", "system-ui", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px 0 rgb(var(--shadow) / 0.05), 0 2px 6px -1px rgb(var(--shadow) / 0.07)",
        lift: "0 16px 40px -16px rgb(var(--shadow) / 0.35)",
      },
    },
  },
  plugins: [],
} satisfies Config;
