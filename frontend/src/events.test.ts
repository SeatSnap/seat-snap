import { afterEach, expect, it, vi } from "vitest";
import { listConcerts } from "./events";

afterEach(() => {
  vi.unstubAllGlobals();
});

it("uses the same events path as NGINX and accepts an empty list", async () => {
  const request = vi.fn().mockResolvedValue(Response.json([]));
  vi.stubGlobal("fetch", request);
  await expect(listConcerts()).resolves.toEqual([]);
  expect(request).toHaveBeenCalledWith("/api/events");
});

it("keeps a failed request distinct from an empty list", async () => {
  vi.stubGlobal("fetch", async () => new Response(null, { status: 503 }));
  await expect(listConcerts()).rejects.toThrow("Could not load concerts");
});

it("rejects incomplete concert rows", async () => {
  vi.stubGlobal("fetch", async () => Response.json([{ city: "Bucharest" }]));
  await expect(listConcerts()).rejects.toThrow("Unexpected concert format");
});
