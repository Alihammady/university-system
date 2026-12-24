import type { Config } from "tailwindcss";

// Design tokens. Layout uses logical properties only (ms/me/ps/pe/start/end) for RTL (ADR-011).
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eef4ff",
          100: "#dbe6fe",
          200: "#bfd3fe",
          300: "#93b4fd",
          400: "#608bfa",
          500: "#3b65f5",
          600: "#2547ea",
          700: "#1d36d7",
          800: "#1e2fae",
          900: "#1e2d89",
          950: "#161d53",
        },
        ink: { 950: "#0b1220" },
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI Variable Text", "Segoe UI", "Noto Sans Arabic", "Tahoma", "system-ui", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px 0 rgb(15 23 42 / 0.04), 0 1px 3px 0 rgb(15 23 42 / 0.06)",
        lift: "0 10px 30px -12px rgb(15 23 42 / 0.25)",
      },
    },
  },
  plugins: [],
} satisfies Config;
