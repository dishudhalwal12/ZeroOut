/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // ZeroOut mobile design language: Obsidian canvas, Soft Lavender
        // primary, Soft Sage highlights, Coral/Amber status (WCAG AA pairings
        // are asserted in src/test/contrast.test.ts).
        canvas: "#0B0B0D",
        card: "#1B1B1F",
        panel: "#242429",
        ink: "#F8F8FA",
        muted: "#B4B4BE",
        lavender: "#C7B8EA",
        lavenderhover: "#D4C8F2",
        sage: "#C8E2B1",
        coral: "#F04438",
        coraldeep: "#D92D20",
        warn: "#E6D5A7",
        // Legacy brand scale, remapped to the dark palette so any remaining
        // utility resolves to an AA-safe dark-theme value.
        brand: {
          50: "#2A2438",
          100: "#3B334D",
          200: "#C7B8EA",
          600: "#9A8BB8",
          700: "#C7B8EA",
          800: "#1B1B1F",
          900: "#09090B",
        },
        accent: {
          50: "#22301A",
          100: "#2E3D1F",
          200: "#C8E2B1",
          300: "#C8E2B1",
          500: "#C8E2B1",
          600: "#A9CC8A",
          700: "#C8E2B1",
          800: "#C8E2B1",
          900: "#DCEBC8",
        },
      },
      fontFamily: {
        sans: ["Inter", "-apple-system", "BlinkMacSystemFont", "'Segoe UI'", "Roboto", "sans-serif"],
        serif: ["'Instrument Serif'", "Georgia", "'Times New Roman'", "serif"],
      },
    },
  },
  plugins: [],
};
