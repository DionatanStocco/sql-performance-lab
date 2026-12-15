import { describe, expect, it } from "vitest";
import { barHeight, formatNumber, formatTimestamp } from "./format";

describe("dashboard formatting", () => {
  it("formats numeric benchmark metrics and missing values", () => {
    expect(formatNumber(2.589, 4)).toBe("2.589");
    expect(formatNumber(null)).toBe("—");
    expect(formatNumber(Number.NaN)).toBe("—");
  });

  it("formats timestamps and handles invalid values", () => {
    expect(formatTimestamp("not-a-date")).toBe("—");
    expect(formatTimestamp(undefined)).toBe("—");
    expect(formatTimestamp("2026-12-15T04:00:00Z")).not.toBe("—");
  });

  it("keeps timing bars within the chart range", () => {
    expect(barHeight(5, 10)).toBe(50);
    expect(barHeight(0, 10)).toBe(0);
    expect(barHeight(1, 0)).toBe(0);
    expect(barHeight(100, 10)).toBe(100);
  });
});
