/** Tailwind is used for layout/shell/landing; preflight is off so the console's own reset in aeris.css stays in charge. */
module.exports = {
  content: ["./*.html", "./scripts/**/*.js", "./tools/pages/*.html"],
  corePlugins: { preflight: false },
  theme: {
    extend: {
      colors: {
        space: "#060A12", deep: "#03070D", panel: "#0C1523", ink: "#E6F0FA", muted: "#8EA3B8", dim: "#5C7189",
        cyan: { DEFAULT: "#00D5FF", 2: "#59E4FF" }, signal: "#2EF29A", amber: "#FFB020", alert: "#FF4D5E",
      },
      fontFamily: {
        display: ['"Orbitron"', "system-ui", "sans-serif"],
        sans: ['"Exo 2"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"Share Tech Mono"', "ui-monospace", "Consolas", "monospace"],
      },
    },
  },
};
