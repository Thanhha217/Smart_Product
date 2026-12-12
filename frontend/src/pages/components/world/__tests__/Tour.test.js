// The guided explanation walks the lifecycle and stops at end of life (no formula page).
import { describe, expect, it } from "vitest";
import { TOUR_STEPS } from "../Tour";

describe("guided tour", () => {
  it("ends at end of life and has no formula step", () => {
    expect(TOUR_STEPS).toEqual(["materials", "materials_production", "transport", "use", "end_of_life"]);
    expect(TOUR_STEPS).not.toContain("formula");
  });
});
