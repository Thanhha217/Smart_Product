// The guided explanation walks the lifecycle and stops at end of life; the world has no formula scene
// (the formula is explained on the CO₂ method page).
import { describe, expect, it } from "vitest";
import { TOUR_STEPS } from "../Tour";
import { SCENE_OF_STAGE, SCENE_OF_TOPIC, TOP, isValid } from "../scenes/sceneGraph";

describe("guided tour", () => {
  it("ends at end of life and has no formula step", () => {
    expect(TOUR_STEPS).toEqual(["materials", "materials_production", "transport", "use", "end_of_life"]);
  });

  it("the world has no formula scene, so an old ?scene=formula link falls back to the overview", () => {
    expect(TOP).not.toContain("formula");
    expect(isValid("formula")).toBe(false);
    expect(SCENE_OF_TOPIC.formula).toBeUndefined();
    expect(SCENE_OF_STAGE.formula).toBeUndefined();
  });
});
