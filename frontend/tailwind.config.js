/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // Primary brand — Minimal Obsidian / Carbon Ink (AA-safe on white)
        brand: {
          50: "#f4f4f5",
          100: "#e4e4e7",
          200: "#d4d4d8",
          600: "#7a7a85",
          700: "#27272a",
          800: "#18181b",
          900: "#09090b",
        },
        // Secondary accent — refined teal
        accent: {
          50: "#f0fdfa",
          100: "#ccfbf1",
          200: "#99f6e4",
          300: "#5eead4",
          500: "#14b8a6",
          600: "#0d9488",
          700: "#0f766e",
          800: "#115e59",
          900: "#134e4a",
        },
      },
    },
  },
  plugins: [],
};
