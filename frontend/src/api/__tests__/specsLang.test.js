// The spec rows of a product: English mode asks the API for ?lang=en (the shop's Vietnamese rows
// translated by db-search), every other language asks for the rows as the shop wrote them.
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../client";

afterEach(() => { vi.unstubAllGlobals(); });

const stubFetch = () => {
  const fetchMock = vi.fn(() => Promise.resolve(new Response(JSON.stringify({ count: 0 }), {
    status: 200, headers: { "Content-Type": "application/json" } })));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
};

describe("api.getProductSpecs", () => {
  it("adds lang=en in English", async () => {
    const fetchMock = stubFetch();
    await api.getProductSpecs("102", "en");
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/api\/products\/102\/specs\?lang=en$/);
  });

  it("asks for the shop's own words otherwise", async () => {
    const fetchMock = stubFetch();
    await api.getProductSpecs("102", "vi");
    await api.getProductSpecs("102");
    for (const call of fetchMock.mock.calls) expect(call[0]).toMatch(/\/api\/products\/102\/specs$/);
  });
});
