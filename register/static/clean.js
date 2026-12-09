/* Aangan: making a photo of a paper look like a scan. Used by Add document on the clinic PC and on the phone (the
 * same screens), and by the page a phone opens from the QR code.
 *
 *   1. find the paper: the biggest bright area that stands out from what it lies on;
 *   2. cut it out and straighten it (its four corners become a rectangle);
 *   3. make the paper white and the writing dark, evening out shadows.
 * When no paper edge is found (a scan, a screenshot, a paper filling the photo) the page is only whitened.
 * Everything happens on this device; the original is kept so "Undo clean-up" can bring it back.
 */
"use strict";
var AC = (function () {
  const MAX_SIDE = 2400;

  async function toCanvas(blob, maxSide = MAX_SIDE) {
    const bmp = await createImageBitmap(blob);
    const k = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    if (bmp.close) bmp.close();
    return c;
  }
  const toBlob = (c, q = 0.85) => new Promise((res) => c.toBlob(res, "image/jpeg", q));

  function grayOf(c, maxSide) {
    const k = Math.min(1, maxSide / Math.max(c.width, c.height));
    const w = Math.max(1, Math.round(c.width * k)), h = Math.max(1, Math.round(c.height * k));
    const s = document.createElement("canvas"); s.width = w; s.height = h;
    const x = s.getContext("2d"); x.drawImage(c, 0, 0, w, h);
    const d = x.getImageData(0, 0, w, h).data, g = new Uint8Array(w * h);
    for (let i = 0; i < g.length; i++) g[i] = (d[i * 4] * 299 + d[i * 4 + 1] * 587 + d[i * 4 + 2] * 114) / 1000;
    return { g, w, h, k: c.width / w };
  }
  function otsu(g) {
    const hist = new Array(256).fill(0); for (const v of g) hist[v]++;
    let sum = 0; for (let i = 0; i < 256; i++) sum += i * hist[i];
    let sB = 0, wB = 0, best = 0, t = 128;
    for (let i = 0; i < 256; i++) {
      wB += hist[i]; if (!wB) continue;
      const wF = g.length - wB; if (!wF) break;
      sB += i * hist[i];
      const mB = sB / wB, mF = (sum - sB) / wF, between = wB * wF * (mB - mF) * (mB - mF);
      if (between > best) { best = between; t = i; }
    }
    return t;
  }

  // the paper's four corners in the photo, or null
  function findPaper(c) {
    const { g, w, h, k } = grayOf(c, 320);
    const t = otsu(g), seen = new Uint8Array(w * h);
    let bestPix = null;
    for (let i = 0; i < g.length; i++) {
      if (seen[i] || g[i] <= t) continue;
      const stack = [i], pix = []; seen[i] = 1;
      while (stack.length) {
        const p = stack.pop(); pix.push(p);
        const x = p % w, y = (p / w) | 0;
        for (const q of [x > 0 ? p - 1 : -1, x < w - 1 ? p + 1 : -1, y > 0 ? p - w : -1, y < h - 1 ? p + w : -1])
          if (q >= 0 && !seen[q] && g[q] > t) { seen[q] = 1; stack.push(q); }
      }
      if (!bestPix || pix.length > bestPix.length) bestPix = pix;
    }
    if (!bestPix) return null;
    const frac = bestPix.length / (w * h);
    if (frac < 0.12) return null;
    let tl, tr, br, bl, a = Infinity, b = -Infinity, cc = -Infinity, dd = Infinity;
    for (const p of bestPix) {
      const x = p % w, y = (p / w) | 0;
      if (x + y < a) { a = x + y; tl = [x, y]; }
      if (x + y > b) { b = x + y; br = [x + 1, y + 1]; }
      if (x - y > cc) { cc = x - y; tr = [x + 1, y]; }
      if (x - y < dd) { dd = x - y; bl = [x, y + 1]; }
    }
    const quad = [tl, tr, br, bl];
    let area = 0;
    for (let i = 0; i < 4; i++) { const [x1, y1] = quad[i], [x2, y2] = quad[(i + 1) % 4]; area += x1 * y2 - x2 * y1; }
    area = Math.abs(area) / 2;
    // the paper fills the photo (a scan, a close photo): nothing to cut
    const touches = quad.filter(([x, y]) => x <= 1 || y <= 1 || x >= w - 1 || y >= h - 1).length;
    if (area > 0.9 * w * h || touches >= 3) return null;
    if (area < 0.12 * w * h || bestPix.length / area < 0.55) return null;  // not a four-cornered paper
    // a little inside the edge, so no strip of table is left along it
    const cx = quad.reduce((s, q) => s + q[0], 0) / 4, cy = quad.reduce((s, q) => s + q[1], 0) / 4;
    return quad.map(([x, y]) => [(x + (cx - x) * 0.012) * k, (y + (cy - y) * 0.012) * k]);
  }

  // the paper cut out and made rectangular
  function straighten(c, quad) {
    const [tl, tr, br, bl] = quad, d = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);
    let W = Math.round(Math.max(d(tl, tr), d(bl, br))), H = Math.round(Math.max(d(tl, bl), d(tr, br)));
    const k = Math.min(1, Math.sqrt(6e6 / (W * H))); W = Math.round(W * k); H = Math.round(H * k);
    const m = homography([[0, 0], [W, 0], [W, H], [0, H]], quad);
    const src = c.getContext("2d").getImageData(0, 0, c.width, c.height), sd = src.data, sw = c.width, sh = c.height;
    const out = document.createElement("canvas"); out.width = W; out.height = H;
    const ox = out.getContext("2d"), od = ox.createImageData(W, H), o = od.data;
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const z = m[6] * x + m[7] * y + 1, u = (m[0] * x + m[1] * y + m[2]) / z, v = (m[3] * x + m[4] * y + m[5]) / z;
        const x0 = Math.max(0, Math.min(sw - 2, u | 0)), y0 = Math.max(0, Math.min(sh - 2, v | 0));
        const fx = Math.max(0, Math.min(1, u - x0)), fy = Math.max(0, Math.min(1, v - y0));
        const i = (y0 * sw + x0) * 4, j = (y * W + x) * 4;
        for (let ch = 0; ch < 3; ch++) {
          const top = sd[i + ch] * (1 - fx) + sd[i + 4 + ch] * fx, bot = sd[i + sw * 4 + ch] * (1 - fx) + sd[i + sw * 4 + 4 + ch] * fx;
          o[j + ch] = top * (1 - fy) + bot * fy;
        }
        o[j + 3] = 255;
      }
    }
    ox.putImageData(od, 0, 0);
    return out;
  }
  // the 3x3 matrix taking points a[i] to b[i] (four pairs)
  function homography(a, b) {
    const A = [], B = [];
    for (let i = 0; i < 4; i++) {
      const [x, y] = a[i], [u, v] = b[i];
      A.push([x, y, 1, 0, 0, 0, -u * x, -u * y]); B.push(u);
      A.push([0, 0, 0, x, y, 1, -v * x, -v * y]); B.push(v);
    }
    for (let col = 0; col < 8; col++) {  // Gaussian elimination
      let piv = col; for (let r = col + 1; r < 8; r++) if (Math.abs(A[r][col]) > Math.abs(A[piv][col])) piv = r;
      [A[col], A[piv]] = [A[piv], A[col]]; [B[col], B[piv]] = [B[piv], B[col]];
      for (let r = 0; r < 8; r++) {
        if (r === col) continue;
        const f = A[r][col] / A[col][col];
        for (let k = col; k < 8; k++) A[r][k] -= f * A[col][k];
        B[r] -= f * B[col];
      }
    }
    return B.map((v, i) => v / A[i][i]);
  }

  // white paper, dark writing: each part of the page divided by how bright its paper is
  function whiten(c) {
    const x = c.getContext("2d"), W = c.width, H = c.height, img = x.getImageData(0, 0, W, H), d = img.data;
    const cell = Math.max(8, Math.round(Math.max(W, H) / 40)), gw = Math.ceil(W / cell), gh = Math.ceil(H / cell);
    const bg = new Float32Array(gw * gh);
    for (let gy = 0; gy < gh; gy++) for (let gx = 0; gx < gw; gx++) {
      const vals = [];
      for (let y = gy * cell; y < Math.min(H, (gy + 1) * cell); y += 2) for (let xx = gx * cell; xx < Math.min(W, (gx + 1) * cell); xx += 2) {
        const i = (y * W + xx) * 4; vals.push((d[i] * 299 + d[i + 1] * 587 + d[i + 2] * 114) / 1000);
      }
      vals.sort((p, q) => p - q);
      bg[gy * gw + gx] = Math.max(40, vals[Math.floor(vals.length * 0.9)] || 255);  // the paper, not the writing
    }
    const sm = new Float32Array(gw * gh);  // smoothed, so shadows fade gently
    for (let gy = 0; gy < gh; gy++) for (let gx = 0; gx < gw; gx++) {
      let s = 0, n = 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const yy = gy + dy, xx = gx + dx; if (yy < 0 || xx < 0 || yy >= gh || xx >= gw) continue; s += bg[yy * gw + xx]; n++;
      }
      sm[gy * gw + gx] = s / n;
    }
    for (let y = 0; y < H; y++) {
      const fy = Math.min(gh - 1.001, Math.max(0, y / cell - 0.5)), y0 = fy | 0, ty = fy - y0;
      for (let xx = 0; xx < W; xx++) {
        const fx = Math.min(gw - 1.001, Math.max(0, xx / cell - 0.5)), x0 = fx | 0, tx = fx - x0;
        const y1 = Math.min(gh - 1, y0 + 1), x1 = Math.min(gw - 1, x0 + 1);
        const b = (sm[y0 * gw + x0] * (1 - tx) + sm[y0 * gw + x1] * tx) * (1 - ty) + (sm[y1 * gw + x0] * (1 - tx) + sm[y1 * gw + x1] * tx) * ty;
        const i = (y * W + xx) * 4;
        for (let ch = 0; ch < 3; ch++) {
          let v = d[i + ch] / b * 255;
          v = (v - 25) * 255 / 220;  // a little more contrast: grey writing becomes dark
          d[i + ch] = v < 0 ? 0 : v > 255 ? 255 : v;
        }
      }
    }
    x.putImageData(img, 0, 0);
    return c;
  }

  // a photo of a paper -> { blob, cut } (cut: the paper's edges were found and it was straightened)
  async function clean(blob) {
    const c = await toCanvas(blob);
    const quad = findPaper(c);
    const page = quad ? straighten(c, quad) : c;
    return { blob: await toBlob(whiten(page)), cut: !!quad };
  }
  // only made smaller (for "Undo clean-up", and before sending from a phone)
  async function shrink(blob, maxSide = MAX_SIDE) {
    const c = await toCanvas(blob, maxSide);
    return toBlob(c, 0.88);
  }
  async function rotate(blob, quarterTurns = 1) {
    const c = await toCanvas(blob, 10000), o = document.createElement("canvas"), t = ((quarterTurns % 4) + 4) % 4;
    o.width = t % 2 ? c.height : c.width; o.height = t % 2 ? c.width : c.height;
    const x = o.getContext("2d");
    x.translate(o.width / 2, o.height / 2); x.rotate(t * Math.PI / 2); x.drawImage(c, -c.width / 2, -c.height / 2);
    return toBlob(o, 0.9);
  }
  return { clean, shrink, rotate, findPaper, toCanvas, MAX_SIDE };
})();
