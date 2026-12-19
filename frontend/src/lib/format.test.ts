import { describe, expect, it } from "vitest";
import { detectPlatform, fmtTime, parseTime } from "./format";

describe("format", () => {
  it("formats times", () => {
    expect(fmtTime(65)).toBe("1:05");
    expect(fmtTime(3725)).toBe("1:02:05");
    expect(fmtTime(5.37, true)).toBe("0:05.3");
  });
  it("parses times", () => {
    expect(parseTime("1:02:05")).toBe(3725);
    expect(parseTime("90")).toBe(90);
    expect(parseTime("a:b")).toBeNull();
  });
  it("detects platforms", () => {
    expect(detectPlatform("https://youtu.be/abc")).toBe("youtube");
    expect(detectPlatform("twitch.tv/videos/1")).toBe("twitch");
    expect(detectPlatform("C:\\Videos\\a.mp4")).toBe("local");
    expect(detectPlatform("vimeo.com")).toBeNull();
  });
});
