import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import manifest from "@/app/manifest";
import { registerPwaServiceWorker, serviceWorkerScriptUrl } from "@/lib/pwa";

describe("PWA configuration", () => {
  it("provides an installable manifest and real 192px and 512px icons", () => {
    const appManifest = manifest();
    expect(appManifest).toMatchObject({
      name: "Krikbuzz Live",
      short_name: "Krikbuzz",
      theme_color: "#0d5734",
      background_color: "#f4f7f4",
      display: "standalone",
      start_url: "/",
    });

    for (const [iconPath, size] of [
      ["/icons/icon-192.png", 192],
      ["/icons/icon-512.png", 512],
    ] as const) {
      const filePath = path.resolve("public", `.${iconPath}`);
      expect(existsSync(filePath)).toBe(true);
      const png = readFileSync(filePath);
      expect(png.subarray(0, 8)).toEqual(
        Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
      );
      expect(png.readUInt32BE(16)).toBe(size);
      expect(png.readUInt32BE(20)).toBe(size);
    }
    expect(appManifest.icons?.some((icon) => icon.purpose?.includes("maskable")))
      .toBe(true);
  });

  it("registers the root-scoped service worker with the configured public API origin", async () => {
    const register = vi.fn().mockResolvedValue({});
    await expect(registerPwaServiceWorker({ register })).resolves.toBe(true);

    expect(register).toHaveBeenCalledWith(serviceWorkerScriptUrl(), {
      scope: "/",
    });
    expect(serviceWorkerScriptUrl()).toContain(
      "apiOrigin=http%3A%2F%2Flocalhost%3A8000",
    );
  });

});
