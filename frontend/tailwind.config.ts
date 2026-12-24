import type { Config } from "tailwindcss";

// Design tokens. Layout uses logical properties only (ms/me/ps/pe/start/end) for RTL (ADR-011).
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: { 50: "#eef5ff", 100: "#d9e8ff", 500: "#2f6fdb", 600: "#2459b8", 700: "#1d4893", 900: "#132c58" },
      },
      fontFamily: {
        sans: ["Segoe UI", "Tahoma", "Noto Sans Arabic", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
} satisfies Config;
