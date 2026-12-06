import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { createServer } from "vite";

test("OLED preview loads the board catalog and plays every packed frame at its scheduled time", async () => {
  const vite = await createServer({
    configFile: false,
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, hmr: false, watch: null },
  });
  try {
    const { taffyClips, frameAt, decodeTaffy } = await vite.ssrLoadModule("/src/components/TaffyFrames.ts");
    const packed = await readFile(new URL("../../firmware_esp32/taffy_frames.bin", import.meta.url));
    assert.ok(taffyClips.has("standby"));
    let frame = 0;
    for (const clip of taffyClips.values()) {
      assert.equal(clip.first, frame);
      let elapsed = 0;
      for (const hold of clip.holds) {
        assert.equal(frameAt(clip, elapsed), frame);
        elapsed += hold;
        assert.equal(frameAt(clip, elapsed - 1), frame);
        frame++;
      }
      assert.equal(frameAt(clip, elapsed), clip.first);
    }
    assert.equal(frame * (128 * 64 / 8), packed.length);
    const image = { data: new Uint8ClampedArray(128 * 64 * 4) };
    for (const name of ["smile", "cry"]) {
      const clip = taffyClips.get(name);
      for (let frame = clip.first; frame < clip.first + clip.holds.length; frame++) {
        decodeTaffy(packed, frame, image, "playing");
        for (let y = 0; y < 64; y++) {
          for (let x = 0; x < 128; x++) {
            const sx = 32 + Math.floor((x + 0.5) * 72 / 64);
            const bit = x < 64 && (packed[frame * 1024 + (y >> 3) * 128 + sx] & (1 << (y % 8))) !== 0;
            assert.equal(image.data[(y * 128 + x) * 4], bit ? 215 : 10);
          }
        }
      }
    }
  } finally {
    await vite.close();
  }
});
