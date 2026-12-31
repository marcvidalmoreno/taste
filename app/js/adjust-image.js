// Pixel work for Adjust (31 Dec 2026), without the page: what a picture is made of (analyse), and one set of shaders on the
// graphics card that draws both the preview and the saved file, so what Marc sees is what he gets.
//   const look = analyse(pixels.data);                     // once per picture, real pixels: a smoothed small copy loses
//                                                          // the grain and finds other main colours
//   const eng = engine(canvas, pixels, look);
//   eng.preview(settings, 0.5);                            // left half original, right half edited
//   eng.file(settings);                                    // {data, width, height}: the whole picture, cropped
// settings: {brightness, contrast, highlights, shadows, warmth, saturation, sharp, grain, vignette, straighten, mirror,
//            colours: [hex…] or null, mode: 'mood' | 'apart', strength, shape: width / height or 0 (the picture's own)}
// Order: palette, light, warmth, saturation, sharpness, grain, vignette, then mirror, straighten and crop.
const K = 5;           // main colours looked for in a picture; also how many of a palette the app shows
const DESIGN = 955;    // softness, sharpness and grain are set for a picture this wide and grow with it

const LINEAR = Float64Array.from({ length: 256 }, (_, i) => {
  const c = i / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
});

function toLab(r, g, b, out) {
  const R = LINEAR[r], G = LINEAR[g], B = LINEAR[b];
  const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B);
  const m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B);
  const s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
  out[0] = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s;
  out[1] = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s;
  out[2] = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s;
}

const byLight = (a, b) => a[0] - b[0];
const gap = (p, i, c) => (p[i] - c[0]) ** 2 + (p[i + 1] - c[1]) ** 2 + (p[i + 2] - c[2]) ** 2;

// The palette as OKLab colours, dark to light. Only the colours the app shows, so what Marc sees is what he gets.
function paletteLab(hexes) {
  return hexes.slice(0, K).map((x) => {
    const c = [0, 0, 0];
    toLab(...[1, 3, 5].map((i) => parseInt(x.slice(i, i + 2), 16)), c);
    return c;
  }).sort(byLight);
}

// k-means: a few seeded tries, the tightest one wins. The seed is fixed, so a picture always gives the same colours.
function mainColours(px) {
  let seed = 1;
  const rand = () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const n = px.length / 3, at = (i) => [px[i * 3], px[i * 3 + 1], px[i * 3 + 2]];
  let best = null;
  for (let run = 0; run < 6; run++) {
    const c = [at(Math.floor(rand() * n))];
    while (c.length < K) {   // next start: more likely the further a pixel is from the starts so far
      const d = new Float64Array(n);
      let sum = 0;
      for (let i = 0; i < n; i++) sum += d[i] = Math.min(...c.map((q) => gap(px, i * 3, q)));
      let r = rand() * sum, i = 0;
      while (i < n - 1 && (r -= d[i]) > 0) i++;
      c.push(at(i));
    }
    let cost = Infinity;
    for (let step = 0; step < 100; step++) {
      const sums = c.map(() => [0, 0, 0, 0]);
      let now = 0;
      for (let i = 0; i < px.length; i += 3) {
        let near = 0, d = Infinity;
        for (let k = 0; k < K; k++) { const e = gap(px, i, c[k]); if (e < d) { d = e; near = k; } }
        const s = sums[near];
        s[0] += px[i]; s[1] += px[i + 1]; s[2] += px[i + 2]; s[3]++;
        now += d;
      }
      sums.forEach((s, k) => { if (s[3]) c[k] = [s[0] / s[3], s[1] / s[3], s[2] / s[3]]; });
      if (cost - now < 1e-7 * n) { cost = now; break; }
      cost = now;
    }
    if (!best || cost < best.cost) best = { cost, c };
  }
  return best.c.sort(byLight);
}

// What the palette modes need to know about a picture (RGBA bytes): lightness range, main colours, and how soft
// the borders between those colours are.
export function analyse(data) {
  const n = data.length / 4, every = Math.max(1, Math.round(n / 8000)), px = [], c = [0, 0, 0];
  let min = Infinity, max = -Infinity;
  for (let i = 0; i < n; i++) {
    toLab(data[i * 4], data[i * 4 + 1], data[i * 4 + 2], c);
    if (c[0] < min) min = c[0];
    if (c[0] > max) max = c[0];
    if (i % every === 0) px.push(...c);
  }
  const colours = mainColours(Float64Array.from(px));
  let sum = 0;
  for (let i = 0; i < K; i++) for (let j = 0; j < i; j++) sum += gap(colours[i], 0, colours[j]);
  return { min, max, colours, soft: Math.max(1e-6, (sum / (K * (K - 1) / 2)) * 0.18) };
}

// A main colour as hex, for the "Original" strip.
export function hexOf([L, a, b]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
  return '#' + [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s].map((x) => {
    const v = x <= 0 ? 0 : x >= 1 ? 1 : x <= 0.0031308 ? x * 12.92 : 1.055 * x ** (1 / 2.4) - 0.055;
    return Math.round(v * 255).toString(16).padStart(2, '0');
  }).join('');
}

// A palette as the shader reads it. line: its colours from dark to light (One mood: colour follows lightness).
// move: where each main colour goes, to the palette colour of the same rank, dark to light (Keep colours apart).
function paletteFor(look, hexes) {
  const pal = paletteLab(hexes), last = pal.length - 1;
  const blend = (t) => {
    const x = t * last, i = Math.min(Math.max(0, last - 1), Math.floor(x)), j = Math.min(last, i + 1), f = x - i;
    return [pal[i][1] + (pal[j][1] - pal[i][1]) * f, pal[i][2] + (pal[j][2] - pal[i][2]) * f];
  };
  return { last, line: Array.from({ length: K }, (_, i) => pal[Math.min(i, last)].slice(1)).flat(),
    move: look.colours.flatMap((c, k) => { const [a, b] = blend(k / (K - 1)); return [a - c[1], b - c[2]]; }) };
}

// The crop, in whole pixels, centred. shape 0 (or the picture's own): all of it.
export function cropBox(W, H, shape) {
  if (!shape || Math.abs(W / H / shape - 1) < 0.01) return { x: 0, y: 0, w: W, h: H };
  const w = Math.min(W, Math.round(H * shape)), h = Math.min(H, Math.round(W / shape));
  return { x: Math.floor((W - w) / 2), y: Math.floor((H - h) / 2), w, h };
}

// ------------------------------------------------------------------ shaders

const HEAD = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
in vec2 at; out vec4 o;
`;

// One triangle over the whole target. at: 0 to 1, from the top left; flip only for the canvas, whose rows run upwards.
const VERTEX = `#version 300 es
uniform bool flip; out vec2 at;
void main() {
  vec2 p = vec2(gl_VertexID == 1 ? 2. : 0., gl_VertexID == 2 ? 2. : 0.);
  at = vec2(p.x, flip ? 1. - p.y : p.y);
  gl_Position = vec4(p * 2. - 1., 0., 1.);
}`;

// Palette (in OKLab: lightness stays, only the colour changes, so shapes, light and texture stay), light, warmth, saturation.
const COLOUR = `${HEAD}
uniform sampler2D src;
uniform int mode, last;   // mode 0 no palette, 1 one mood, 2 keep colours apart
uniform float low, range, soft, strength, brightness, contrast, highlights, shadows, warmth, saturation;
uniform vec3 mains[${K}];
uniform vec2 move[${K}], line[${K}];
vec3 lab(vec3 c) {
  vec3 l = mix(c / 12.92, pow((c + .055) / 1.055, vec3(2.4)), step(.04045, c));
  vec3 r = pow(vec3(dot(l, vec3(.4122214708, .5363325363, .0514459929)), dot(l, vec3(.2119034982, .6806995451, .1073969566)),
    dot(l, vec3(.0883024619, .2817188376, .6299787005))), vec3(1. / 3.));
  return vec3(dot(r, vec3(.2104542553, .7936177850, -.0040720468)), dot(r, vec3(1.9779984951, -2.4285922050, .4505937099)),
    dot(r, vec3(.0259040371, .7827717662, -.8086757660)));
}
vec3 rgb(vec3 c) {
  vec3 r = vec3(c.x + .3963377774 * c.y + .2158037573 * c.z, c.x - .1055613458 * c.y - .0638541728 * c.z, c.x - .0894841775 * c.y - 1.2914855480 * c.z);
  r = r * r * r;
  vec3 l = clamp(vec3(dot(r, vec3(4.0767416621, -3.3077115913, .2309699292)), dot(r, vec3(-1.2684380046, 2.6097574011, -.3413193965)),
    dot(r, vec3(-.0041960863, -.7034186147, 1.7076147010))), 0., 1.);
  return mix(l * 12.92, 1.055 * pow(l, vec3(1. / 2.4)) - .055, step(.0031308, l));
}
void main() {
  vec3 x = texture(src, at).rgb;
  if (mode > 0) {
    vec3 c = lab(x);
    vec2 ab;
    if (mode == 1) {
      float t = clamp((c.x - low) / range, 0., 1.) * float(last);
      int i = min(max(0, last - 1), int(t));
      ab = mix(line[i], line[min(last, i + 1)], t - float(i));
    } else {
      float d[${K}], least = 1e9, sum = 0.;
      vec2 by = vec2(0.);
      for (int k = 0; k < ${K}; k++) { vec3 e = c - mains[k]; d[k] = dot(e, e); least = min(least, d[k]); }
      for (int k = 0; k < ${K}; k++) { float w = exp((least - d[k]) / (2. * soft)); sum += w; by += w * move[k]; }
      ab = c.yz + by / sum;
    }
    x = mix(x, rgb(vec3(c.x, ab)), strength);
  }
  x = (x - .5) * (1. + contrast * .008) + .5 + brightness * .0035;
  vec3 c = clamp(x, 0., 1.);
  x += shadows * .004 * (1. - c) * (1. - c) + highlights * .003 * c * c;
  x = clamp(x * (1. + warmth * vec3(.002, .0003, -.0025)), 0., 1.);
  float s = 1. + saturation / 100.;   // the same as CSS saturate()
  x = mix(vec3(dot(x, vec3(.213, .715, .072))), x, s);
  o = vec4(clamp(x, 0., 1.), 1.);
}`;

const BLUR = `${HEAD}
uniform sampler2D src; uniform vec2 dir; uniform float sigma;
void main() {
  int n = int(ceil(sigma * 3.));
  vec3 sum = vec3(0.); float all = 0.;
  for (int i = -n; i <= n; i++) { float w = exp(-float(i * i) / (2. * sigma * sigma)); sum += w * texture(src, at + dir * float(i)).rgb; all += w; }
  o = vec4(sum / all, 1.);
}`;

// Sharp, grain, vignette. The grain is made from a fixed table of noise, laid over the picture at its design size.
const FINISH = `${HEAD}
uniform sampler2D src; uniform vec2 near, cells; uniform float sharp, grain, vignette;
float hash(ivec2 p) {
  uvec2 v = uvec2(p + 4096) * 1664525u + 1013904223u;
  v.x += v.y * 1664525u; v.y += v.x * 1664525u; v ^= v >> 16u; v.x += v.y * 1664525u; v.y += v.x * 1664525u; v ^= v >> 16u;
  return float(v.x >> 8u) / 16777215.;
}
float noise(vec2 p) {
  ivec2 i = ivec2(floor(p)); vec2 f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + ivec2(1, 0)), f.x), mix(hash(i + ivec2(0, 1)), hash(i + ivec2(1, 1)), f.x), f.y);
}
void main() {
  vec3 x = texture(src, at).rgb;
  if (sharp > 0.) {
    float k = sharp * .012;
    x = x * (1. + 4. * k) - k * (texture(src, at + vec2(near.x, 0.)).rgb + texture(src, at - vec2(near.x, 0.)).rgb
      + texture(src, at + vec2(0., near.y)).rgb + texture(src, at - vec2(0., near.y)).rgb);
  }
  if (grain > 0.) x += ((noise(at * cells) * 2. + noise(at * cells * 2. + 31.)) / 3. - .5) * .6 * grain / 100.;
  float far = length(at * 2. - 1.) / sqrt(2.);
  x = clamp(x, 0., 1.) * (1. - .85 * clamp((far - .45) / .55, 0., 1.) * vignette / 100.);
  o = vec4(x, 1.);
}`;

// Mirror and straighten, for both pictures, and the divider. taps: samples per side of a pixel, so a smaller preview is
// an average of the full-size picture and not a rougher one.
const VIEW = `${HEAD}
uniform sampler2D before, after; uniform vec2 size, px; uniform float angle, zoom, mirror, split; uniform int taps;
void main() {
  float c = cos(angle), s = sin(angle);
  vec3 sum = vec3(0.);
  for (int i = 0; i < taps; i++) for (int j = 0; j < taps; j++) {
    vec2 q = (at + ((vec2(i, j) + .5) / float(taps) - .5) * px - .5) * size;
    q = vec2(c * q.x + s * q.y, c * q.y - s * q.x) / zoom;
    q = vec2(q.x * mirror, q.y) / size + .5;
    sum += at.x < split ? texture(before, q).rgb : texture(after, q).rgb;
  }
  o = vec4(sum / float(taps * taps), 1.);
}`;

function program(gl, fragment) {
  const p = gl.createProgram();
  for (const [type, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, fragment]]) {
    const s = gl.createShader(type);
    gl.shaderSource(s, text);
    gl.compileShader(s);
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) {
    throw new Error('Adjust could not start: ' + (gl.getProgramInfoLog(p) || gl.getAttachedShaders(p).map((s) => gl.getShaderInfoLog(s)).join(' ')));
  }
  const at = {};
  for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) {
    const u = gl.getActiveUniform(p, i), name = u.name.replace('[0]', '');
    at[name] = { place: gl.getUniformLocation(p, u.name), type: u.type };
  }
  return { p, set(values) {
    gl.useProgram(p);
    for (const [k, v] of Object.entries(values)) {
      if (!at[k]) continue;
      const { place, type } = at[k];
      if (type === gl.FLOAT) gl.uniform1f(place, v);
      else if (type === gl.FLOAT_VEC2) gl.uniform2fv(place, v);
      else if (type === gl.FLOAT_VEC3) gl.uniform3fv(place, v);
      else gl.uniform1i(place, v);
    }
  } };
}

// source: {data (RGBA bytes), width, height}. canvas: where preview() draws; its size is the caller's.
export function engine(canvas, source, look) {
  const { data, width: W, height: H } = source;
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false });
  if (!gl) throw new Error('Adjust needs the graphics card (WebGL), and this browser has it switched off.');
  if (Math.max(W, H) > gl.getParameter(gl.MAX_TEXTURE_SIZE)) throw new Error('This picture is too large for Adjust.');
  const unit = W / DESIGN;
  const texture = (w, h, bytes = null) => {
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, bytes);
    for (const [k, v] of [['MIN_FILTER', 'LINEAR'], ['MAG_FILTER', 'LINEAR'], ['WRAP_S', 'CLAMP_TO_EDGE'], ['WRAP_T', 'CLAMP_TO_EDGE']]) gl.texParameteri(gl.TEXTURE_2D, gl['TEXTURE_' + k], gl[v]);
    return t;
  };
  const target = (w, h) => {   // a picture the shaders can draw into
    const t = texture(w, h), f = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    return { t, f };
  };
  const original = texture(W, H, new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
  let a = target(W, H), b = target(W, H);
  const colour = program(gl, COLOUR), blur = program(gl, BLUR), finish = program(gl, FINISH), view = program(gl, VIEW);
  const mains = look.colours.flat();

  const draw = (prog, values, tex, into, box = [0, 0, W, H]) => {
    prog.set({ src: 0, before: 0, after: 1, flip: !into, ...values });
    tex.forEach((t, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t); });
    gl.bindFramebuffer(gl.FRAMEBUFFER, into ? into.f : null);
    gl.viewport(...box);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  // The edited picture at full size, before mirror, straighten and crop. Returns its texture.
  function edited(s) {
    const pal = s.colours?.length && s.strength > 0 ? paletteFor(look, s.colours) : null;
    draw(colour, { mode: !pal ? 0 : s.mode === 'mood' ? 1 : 2, last: pal?.last ?? 0, line: pal?.line ?? new Array(K * 2).fill(0), move: pal?.move ?? new Array(K * 2).fill(0),
      mains, low: look.min, range: Math.max(1e-6, look.max - look.min), soft: look.soft, strength: s.strength / 100,
      brightness: s.brightness, contrast: s.contrast, highlights: s.highlights, shadows: s.shadows, warmth: s.warmth, saturation: s.saturation }, [original], a);
    if (s.sharp < 0) {
      const sigma = -s.sharp * 0.05 * unit;
      draw(blur, { sigma, dir: [1 / W, 0] }, [a.t], b);
      draw(blur, { sigma, dir: [0, 1 / H] }, [b.t], a);
    }
    draw(finish, { sharp: s.sharp, grain: s.grain, vignette: s.vignette, near: [unit / W, unit / H], cells: [DESIGN * 0.8, DESIGN * 0.8 * H / W] }, [a.t], b);
    return b.t;
  }

  // The frame drawn w × h pixels large; box: where it lands in the target.
  function frame(s, after, split, into, w, h, box) {
    const angle = s.straighten * Math.PI / 180, turn = Math.abs(angle), r = Math.max(W, H) / Math.min(W, H);
    const zoom = turn ? Math.cos(turn) + r * Math.sin(turn) : 1;   // no empty corners
    draw(view, { size: [W, H], px: [1 / w, 1 / h], angle, zoom, mirror: s.mirror ? -1 : 1, split,
      taps: Math.min(8, Math.max(1, Math.ceil(W / w / zoom - 0.01))) }, [original, after], into, box);
  }

  function read(s, split, w, h, crop) {   // draws into a spare picture and reads it back
    const out = target(crop.w, crop.h), bytes = new Uint8Array(crop.w * crop.h * 4);
    frame(s, edited(s), split, out, w, h, [-crop.x, -crop.y, w, h]);
    gl.readPixels(0, 0, crop.w, crop.h, gl.RGBA, gl.UNSIGNED_BYTE, bytes);
    gl.deleteFramebuffer(out.f);
    gl.deleteTexture(out.t);
    return { data: new Uint8ClampedArray(bytes.buffer), width: crop.w, height: crop.h };
  }

  return {
    preview(s, split) { frame(s, edited(s), split, null, canvas.width, canvas.height, [0, 0, canvas.width, canvas.height]); },
    file: (s) => read(s, 0, W, H, cropBox(W, H, s.shape)),
    small(s, w, h) {   // the middle of the picture, filling w × h
      const k = Math.max(w / W, h / H), fw = Math.round(W * k), fh = Math.round(H * k);
      return read(s, 0, fw, fh, { x: Math.floor((fw - w) / 2), y: Math.floor((fh - h) / 2), w, h });
    },
    wait: () => gl.finish(),
    stop: () => gl.getExtension('WEBGL_lose_context')?.loseContext(),
  };
}
