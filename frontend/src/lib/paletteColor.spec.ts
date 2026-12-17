import { describe, expect, it } from "vitest";
import { PALETTE_SWATCHES, hexToHsv, hsvToHex, isHex } from "./paletteColor";

describe("paletteColor", () => {
  it("has ten valid ready colours", () => {
    expect(PALETTE_SWATCHES).toHaveLength(10);
    for (const item of PALETTE_SWATCHES) expect(isHex(item.hex)).toBe(true);
  });

  it("converts hue and saturation to hex", () => {
    expect(hsvToHex(0, 1)).toBe("#ff0000");
    expect(hsvToHex(120, 1)).toBe("#00ff00");
    expect(hsvToHex(240, 1)).toBe("#0000ff");
    expect(hsvToHex(200, 0)).toBe("#ffffff");
  });

  it("round-trips a saturated colour", () => {
    const { h, s, v } = hexToHsv("#0000ff");
    expect(Math.round(h)).toBe(240);
    expect(s).toBe(1);
    expect(v).toBe(1);
    expect(hsvToHex(h, s, v)).toBe("#0000ff");
  });

  it("rejects non-hex input", () => {
    expect(isHex("red")).toBe(false);
    expect(isHex("#12345")).toBe(false);
  });
});
