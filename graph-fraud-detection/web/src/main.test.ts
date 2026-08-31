import { describe, expect, it } from "vitest";

import { percent } from "./format";

describe("number formatting", () => {
  it("formats low base rates without hiding them", () => {
    expect(percent(0.0012, 2)).toBe("0.12%");
  });
});
