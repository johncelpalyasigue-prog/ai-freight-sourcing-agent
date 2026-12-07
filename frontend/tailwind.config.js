/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#F7F7F5",
        ledger: "#FFFFFF",
        recessed: "#EFEFEC",
        rule: "#E2E2DC",
        hull: "#14171A",
        deck: "#1D2227",
        ink: {
          DEFAULT: "#14171A",
          muted: "#555C65",
          subtle: "#7A828C",
        },
        harbor: {
          DEFAULT: "#0F6B6B",
          hover: "#0B5555",
          tint: "#EAF4F4",
          border: "#B7D9D9",
        },
      },
      fontFamily: {
        sans: ["'Geist'", "system-ui", "-apple-system", "sans-serif"],
        mono: ["'JetBrains Mono'", "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};
