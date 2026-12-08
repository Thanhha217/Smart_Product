// @vitest-environment jsdom
// Photo search input checks (T17): file type and size limits, the downscale box, and the fallback when
// the browser cannot redraw the picture.
import { describe, expect, it } from "vitest";
import { checkImageFile, fitWithin, ImageInputError, MAX_INPUT_BYTES, MAX_RAW_BYTES, MAX_SIDE, prepareImage, stripDataUrl } from "../imageSearch";

const fileOf = (bytes, type = "image/jpeg", name = "photo.jpg") => new File([bytes], name, { type });

describe("checkImageFile", () => {
  it("accepts images up to the limit", () => {
    expect(checkImageFile(fileOf(new Uint8Array(10)))).toBe(null);
  });
  it("refuses other file types and missing files", () => {
    expect(checkImageFile(fileOf("hello", "text/plain", "a.txt"))).toBe("type");
    expect(checkImageFile(null)).toBe("type");
  });
  it("refuses files over 15 MB before opening them", () => {
    const big = { type: "image/jpeg", size: MAX_INPUT_BYTES + 1 };
    expect(checkImageFile(big)).toBe("too_large");
  });
});

describe("fitWithin", () => {
  it("shrinks the long side to MAX_SIDE and keeps the ratio", () => {
    expect(fitWithin(4032, 3024)).toEqual({ width: MAX_SIDE, height: 768 });
    expect(fitWithin(3000, 6000, 1000)).toEqual({ width: 500, height: 1000 });
  });
  it("never enlarges a small picture", () => {
    expect(fitWithin(300, 200)).toEqual({ width: 300, height: 200 });
  });
});

describe("prepareImage", () => {
  it("returns the redrawn JPEG", async () => {
    const out = await prepareImage(fileOf(new Uint8Array(10)), { redrawFn: async () => ({ base64: "QUJD", width: 10, height: 5 }) });
    expect(out).toEqual({ base64: "QUJD", width: 10, height: 5 });
  });
  it("sends a small file as it is when the browser cannot redraw it", async () => {
    const out = await prepareImage(fileOf("ABC"), { redrawFn: async () => { throw new Error("no canvas"); } });
    expect(out.base64).toBe("QUJD");
  });
  it("gives up on a large file it cannot redraw", async () => {
    const bytes = new Uint8Array(MAX_RAW_BYTES + 1);
    await expect(prepareImage(fileOf(bytes), { redrawFn: async () => { throw new Error("no canvas"); } }))
      .rejects.toMatchObject({ code: "unreadable" });
  });
  it("throws a coded error for a wrong type", async () => {
    const err = await prepareImage(fileOf("x", "application/pdf", "a.pdf")).catch((e) => e);
    expect(err).toBeInstanceOf(ImageInputError);
    expect(err.code).toBe("type");
  });
});

describe("stripDataUrl", () => {
  it("drops the data: prefix", () => {
    expect(stripDataUrl("data:image/jpeg;base64,AAAA")).toBe("AAAA");
    expect(stripDataUrl("BBBB")).toBe("BBBB");
  });
});
