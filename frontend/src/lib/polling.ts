const FAST_FOR_MS = 60_000;
const SLOW_MS = 10_000;

/** Quick during the first minute, then calmer: in a long queue, hundreds of open pages would ask for nothing. */
export const pollEvery = (elapsedMs: number, fastMs: number) => (elapsedMs < FAST_FOR_MS ? fastMs : SLOW_MS);
