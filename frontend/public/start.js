// Before the first drawing, so that a dark page never flashes white. See src/lib/theme.ts.
document.documentElement.dataset.theme = localStorage.getItem("dowsonbost.theme") === "dark" ? "dark" : "light";
document.documentElement.dataset.motion = localStorage.getItem("dowsonbost.motion") === "off" ? "off" : "on"; // src/lib/motion.ts
