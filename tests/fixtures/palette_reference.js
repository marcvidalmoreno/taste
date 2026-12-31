// The two palette modes of Adjust as Marc approved them (31 Dec 2026), pixel by pixel in plain JavaScript. The page draws them
// on the graphics card (app/js/adjust-image.js); tests/e2e/test_9o_adjust.py checks that both give the same colours.
// look: what analyse() returns. Changes `data` (RGBA bytes) in place. mode: 'mood' or 'apart'; strength 0 to 1.
const K = 5;
const linear = (v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const toByte = (l) => 255 * (l <= 0 ? 0 : l >= 1 ? 1 : l <= 0.0031308 ? l * 12.92 : 1.055 * l ** (1 / 2.4) - 0.055);

function toLab(r, g, b) {
  const R = linear(r), G = linear(g), B = linear(b);
  const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B);
  const m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B);
  const s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
  return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
}

function toRgb(L, a, b) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
  return [toByte(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s), toByte(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    toByte(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)];
}

export function recolour(data, look, hexes, mode, strength = 1) {
  const pal = hexes.slice(0, K).map((x) => toLab(...[1, 3, 5].map((i) => parseInt(x.slice(i, i + 2), 16)))).sort((a, b) => a[0] - b[0]);
  const last = pal.length - 1;
  const blend = (t) => {   // the palette as a line from dark (0) to light (1)
    const x = Math.min(1, Math.max(0, t)) * last, i = Math.min(Math.max(0, last - 1), Math.floor(x)), j = Math.min(last, i + 1), f = x - i;
    return [pal[i][1] + (pal[j][1] - pal[i][1]) * f, pal[i][2] + (pal[j][2] - pal[i][2]) * f];
  };
  // One mood: colour follows lightness, 512 steps from darkest to lightest.
  const line = Array.from({ length: 513 }, (_, i) => blend(i / 512));
  const range = Math.max(1e-6, look.max - look.min);
  // Keep colours apart: each main colour moves to the palette colour of the same rank, dark to light.
  const move = look.colours.map((c, k) => { const [a, b] = blend(k / (K - 1)); return [a - c[1], b - c[2]]; });
  for (let i = 0; i < data.length; i += 4) {
    const lab = toLab(data[i], data[i + 1], data[i + 2]);
    let a, b;
    if (mode === 'mood') {
      [a, b] = line[Math.round(Math.min(1, Math.max(0, (lab[0] - look.min) / range)) * 512)];
    } else {
      const d = look.colours.map((c) => (lab[0] - c[0]) ** 2 + (lab[1] - c[1]) ** 2 + (lab[2] - c[2]) ** 2), least = Math.min(...d);
      let sum = 0, da = 0, db = 0;
      d.forEach((e, k) => { const w = Math.exp((least - e) / (2 * look.soft)); sum += w; da += w * move[k][0]; db += w * move[k][1]; });
      a = lab[1] + da / sum; b = lab[2] + db / sum;
    }
    const rgb = toRgb(lab[0], a, b);
    for (let j = 0; j < 3; j++) data[i + j] = Math.round(data[i + j] + (rgb[j] - data[i + j]) * strength);
  }
  return data;
}
