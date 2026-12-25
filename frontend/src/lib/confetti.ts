import { prefersStill } from "./motion";

const COLOURS = ["#ffcf4a", "#2b3ff2", "#ff6b4a", "#0b9a69", "#8f9bff"];
const PIECES = 70;

/** Confetti for good news: an interview, an offer, an application sent. */
export function celebrate() {
  if (prefersStill() || typeof document.body.animate !== "function") return;
  const layer = document.createElement("div");
  layer.className = "confetti";
  layer.setAttribute("aria-hidden", "true");
  document.body.append(layer);
  const falls = Array.from({ length: PIECES }, (_, index) => {
    const piece = document.createElement("i");
    piece.style.background = COLOURS[index % COLOURS.length];
    layer.append(piece);
    const side = index % 2 ? 1 : -1; // thrown from both lower corners
    const x = side * (window.innerWidth / 2);
    const reach = -side * Math.random() * window.innerWidth * 0.6;
    const height = -window.innerHeight * (0.45 + Math.random() * 0.45);
    const turn = 360 + Math.random() * 900;
    return piece.animate(
      [
        { transform: `translate(${x}px, 0) rotate(0)`, easing: "cubic-bezier(.1, .7, .4, 1)" },
        { transform: `translate(${x + reach * 0.75}px, ${height}px) rotate(${turn / 2}deg)`, offset: 0.4, easing: "cubic-bezier(.5, 0, .8, .6)" },
        { transform: `translate(${x + reach}px, 40px) rotate(${turn}deg)` },
      ],
      { duration: 1800 + Math.random() * 900, delay: Math.random() * 180, fill: "both" },
    ).finished;
  });
  void Promise.allSettled(falls).then(() => layer.remove());
}
