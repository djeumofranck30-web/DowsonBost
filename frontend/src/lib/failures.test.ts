import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setToken } from "../api/client";

const send = vi.fn();

function broken(message: string, from = window.location.origin): Error {
  const error = new TypeError(message);
  error.stack = `TypeError: ${message}\n    at click (${from}/assets/page.js:1:20)`;
  return error;
}

const throwInPage = (error: unknown) => window.dispatchEvent(new ErrorEvent("error", { error, cancelable: true }));

beforeEach(() => {
  setToken("token");
  send.mockReset().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", send);
  vi.resetModules();
});
afterEach(() => vi.unstubAllGlobals());

it("tells a page that stops once, with its address and the place in the code", async () => {
  const { tellFailure } = await import("./failures");
  tellFailure(broken("a is undefined"));
  tellFailure(broken("a is undefined"));
  expect(send).toHaveBeenCalledOnce();
  const [address, { body }] = send.mock.calls[0];
  expect(address).toBe("/api/api/support/failures");
  expect(JSON.parse(body)).toEqual({
    page: "/",
    error: "TypeError: a is undefined",
    place: `at click (${window.location.origin}/assets/page.js:1:20)`,
  });
});

it("stays quiet about a visitor, a new version of the site, and too many failures", async () => {
  const { tellFailure } = await import("./failures");
  tellFailure(broken("Failed to fetch dynamically imported module: /assets/a.js"));
  setToken(null);
  tellFailure(broken("visitor"));
  expect(send).not.toHaveBeenCalled();
  setToken("token");
  for (let n = 0; n < 9; n++) tellFailure(broken(`failure ${n}`));
  expect(send).toHaveBeenCalledTimes(5);
});

it("hears a button that breaks, but neither an extension nor an answer of the server", async () => {
  const { tellFailure, watchFailures } = await import("./failures");
  const { ApiError } = await import("../api/client");
  watchFailures();
  throwInPage(broken("extension", "chrome-extension://abc"));
  throwInPage(new DOMException("refused", "NotAllowedError"));
  tellFailure(new ApiError(500, "server"));
  expect(send).not.toHaveBeenCalled();
  throwInPage(broken("button"));
  expect(send).toHaveBeenCalledOnce();
});
