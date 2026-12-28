import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { loadSoon } from "./pages";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

it("downloads the other pages later, even when one of them fails", async () => {
  const failing = { load: vi.fn().mockRejectedValue(new Error("offline")) };
  const other = { load: vi.fn().mockResolvedValue(null) };
  loadSoon([failing, other]);
  expect(failing.load).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(3000);
  expect(other.load).toHaveBeenCalledOnce();

  loadSoon([failing])(); // the person signed out
  await vi.advanceTimersByTimeAsync(3000);
  expect(failing.load).toHaveBeenCalledOnce();
});
