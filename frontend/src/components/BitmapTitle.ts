import fontUrl from "../../../firmware_esp32/vendor/unifont-14-12917-16.v3.bmf?url";

// The OFL font is the only shared binary asset. This renderer draws the same 16px glyphs as the board.
let source: Promise<DataView> | undefined;
export function loadDisplayFont() {
  source ??= fetch(fontUrl)
    .then(async (response) => {
      if (!response.ok) throw Error("OLED 字库加载失败");
      const view = new DataView(await response.arrayBuffer());
      if (view.getUint16(0) !== 0x424d || view.getUint8(2) !== 3 || view.getUint8(7) !== 16)
        throw Error("OLED 字库格式错误");
      return view;
    })
    .catch((error) => {
      source = undefined;
      throw error;
    });
  return source;
}

function glyphOffset(data: DataView, code: number) {
  const start = data.getUint16(4) * 256 + data.getUint8(6);
  let low = 0,
    high = (start - 16) / 2 - 1;
  while (low <= high) {
    const mid = (low + high) >>> 1,
      found = data.getUint16(16 + 2 * mid);
    if (found === code) return start + mid * data.getUint8(8);
    if (found < code) low = mid + 1;
    else high = mid - 1;
  }
  return -1;
}

export function bitmapTitle(data: DataView, text: string): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  const chars = Array.from(text).slice(0, 96);
  const advance = (char: string) => (char.codePointAt(0)! < 128 ? 8 : 16);
  canvas.width = Math.max(
    1,
    chars.reduce((w, char) => w + advance(char), 0),
  );
  canvas.height = 16;
  const brush = canvas.getContext("2d")!;
  brush.fillStyle = "#d7f9d5";
  let x = 0;
  for (const char of chars) {
    const point = glyphOffset(data, char.codePointAt(0)!);
    if (point < 0) {
      brush.fillRect(x + 2, 4, 8, 1);
      brush.fillRect(x + 2, 12, 8, 1);
      brush.fillRect(x + 2, 4, 1, 9);
      brush.fillRect(x + 9, 4, 1, 9);
    } else {
      for (let y = 0; y < 16; y++) {
        const bits = data.getUint16(point + y * 2);
        for (let col = 0; col < 16; col++) if (bits & (0x8000 >> col)) brush.fillRect(x + col, y, 1, 1);
      }
    }
    x += advance(char);
  }
  return canvas;
}
