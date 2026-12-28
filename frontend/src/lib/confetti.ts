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

/** A paper plane crosses the screen: an application is on its way. */
export function sendPlane() {
  if (prefersStill() || typeof document.body.animate !== "function") return;
  const plane = document.createElement("div");
  plane.className = "plane";
  plane.setAttribute("aria-hidden", "true");
  plane.innerHTML = '<svg viewBox="0 0 64 56"><path fill="#4c5df6" d="M62 2 2 26l18 9z"/><path fill="#1d2cb8" d="M62 2 20 35l3 19z"/><path fill="#ffcf4a" d="M62 2 23 54l12-14z"/></svg>';
  document.body.append(plane);
  const { innerWidth: width, innerHeight: height } = window;
  const at = (x: number, y: number, turn: number, scale: number) => `translate(${x * width}px, ${y * height}px) rotate(${turn}deg) scale(${scale})`;
  void plane
    .animate(
      [
        { transform: at(-0.12, 0.86, 8, 0.7), easing: "cubic-bezier(.3, 0, .5, 1)" },
        { transform: at(0.34, 0.5, 2, 1.25), offset: 0.42, easing: "cubic-bezier(.5, 0, .7, 1)" },
        { transform: at(0.52, 0.56, 22, 1.2), offset: 0.6, easing: "cubic-bezier(.4, 0, 1, .6)" },
        { transform: at(1.1, -0.15, -14, 0.6) },
      ],
      { duration: 1700, fill: "both" },
    )
    .finished.catch(() => undefined)
    .then(() => plane.remove());
}

const SPARKS = 9;

/** A few sparks around a button that has just been switched on. */
export function sparkle(from: Element) {
  if (prefersStill() || typeof document.body.animate !== "function") return;
  const { left, top, width, height } = from.getBoundingClientRect();
  const layer = document.createElement("div");
  layer.className = "sparks";
  layer.setAttribute("aria-hidden", "true");
  layer.style.left = `${left + width / 2}px`;
  layer.style.top = `${top + height / 2}px`;
  document.body.append(layer);
  const flights = Array.from({ length: SPARKS }, (_, index) => {
    const spark = document.createElement("i");
    spark.style.background = COLOURS[index % COLOURS.length];
    layer.append(spark);
    const angle = (index / SPARKS) * 2 * Math.PI;
    const [x, y] = [Math.cos(angle) * 34, Math.sin(angle) * 34];
    return spark.animate(
      [{ transform: "translate(0, 0) scale(1)" }, { transform: `translate(${x}px, ${y}px) scale(1)`, offset: 0.6 }, { transform: `translate(${x * 1.25}px, ${y * 1.25}px) scale(0)` }],
      { duration: 620, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "both" },
    ).finished;
  });
  void Promise.allSettled(flights).then(() => layer.remove());
}
