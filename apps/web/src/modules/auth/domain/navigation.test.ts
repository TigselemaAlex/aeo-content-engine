import { describe, expect, it } from "vitest";
import { navFor } from "./navigation";

const titles = (role: Parameters<typeof navFor>[0]) =>
  navFor(role).map((group) => [
    group.label ?? null,
    group.items.map((item) => item.title),
  ]);

describe("navFor", () => {
  it("shows the admin every group", () => {
    expect(titles("admin")).toEqual([
      ["Work", ["New video", "Review"]],
      [null, ["Clients"]],
      ["Admin", ["Users", "Baseline rules", "Metrics"]],
    ]);
  });

  it("hides Admin from the operator", () => {
    expect(titles("operator")).toEqual([
      ["Work", ["New video", "Review"]],
      [null, ["Clients"]],
    ]);
  });

  it("gives the video reviewer only Review and Clients", () => {
    expect(titles("video_reviewer")).toEqual([
      ["Work", ["Review"]],
      [null, ["Clients"]],
    ]);
  });
});
