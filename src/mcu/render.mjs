// Sons et images pour la carte SD de l'application VSISA (carte NiceMCU-32S, ICE BOOT).
// Appelé par src/mcu/build_sd.py ; ouvre index.html dans Chromium (Playwright) et
// utilise les mêmes générateurs que la page : les sons sont identiques au site.
//
//   node src/mcu/render.mjs <index.html> <dossier de sortie> <variantes>
//
// Pour chaque signal et chaque variante (contenu aléatoire différent) :
//   sig/<id>_<v>.wav : son, 12 000 éch./s, 16 bits, mono, crête à 0,8
//   sig/<id>_<v>.spc : spectres calculés d'avance (320 colonnes, en dB sur 8 bits)
//                      empreinte (FPH lignes sur toute la durée) puis waterfall
//                      (une ligne tous les 1/rps s, comme la page)
// et sig/index.json (liste des signaux, réglages d'affichage).
import { createRequire } from "module";
const { chromium } = createRequire(import.meta.url)("playwright");
import fs from "fs";
import path from "path";

const [, , htmlPath, outDir, nvarArg] = process.argv;
const NVAR = parseInt(nvarArg || "3", 10);
const W = 320, FPH = 120;               // largeur de l'écran ; hauteur de l'empreinte
const DB0 = -150, DBQ = 0.6;            // dB = DB0 + octet * DBQ  (-150 .. +3 dB)

let html = fs.readFileSync(htmlPath, "utf8");
const hook = "setLang(lg0);\nsetNight(NIGHT);";
if (!html.includes(hook)) throw new Error("index.html : point d'accroche introuvable");
html = html.replace(hook, "window.__V={G,MODES,SR,fftPlan,fft};\n" + hook);

const browser = await chromium.launch();
const page = await browser.newPage();
await page.setContent(html, { waitUntil: "load" });
await page.waitForFunction(() => window.__V);

const sigDir = path.join(outDir, "sig");
fs.mkdirSync(sigDir, { recursive: true });

function wav(int16) {
  const n = int16.length, b = Buffer.alloc(44 + n * 2);
  b.write("RIFF", 0); b.writeUInt32LE(36 + n * 2, 4); b.write("WAVE", 8);
  b.write("fmt ", 12); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22);
  b.writeUInt32LE(12000, 24); b.writeUInt32LE(24000, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34);
  b.write("data", 36); b.writeUInt32LE(n * 2, 40);
  Buffer.from(int16.buffer, int16.byteOffset, n * 2).copy(b, 44);
  return b;
}

const modes = await page.evaluate(() => window.__V.MODES.map(m => ({ id: m.id, gi: m.gi, span: m.span, nfft: m.nfft, rps: m.rps, scale: m.scale, ref: m.ref })));
const index = [];
let total = 0;
for (const m of modes) {
  const entry = { id: m.id, gi: m.gi, f0: m.span[0], f1: m.span[1], scale: m.scale, rps: m.rps, ref: m.ref, nvar: NVAR, dur: [] };
  for (let v = 0; v < NVAR; v++) {
    const r = await page.evaluate(([id, W, FPH, DB0, DBQ]) => {
      const { G, MODES, SR, fftPlan, fft } = window.__V;
      const m = MODES.find(x => x.id === id);
      const raw = Float32Array.from(G[id]());
      let pk = 0; for (const x of raw) if (Math.abs(x) > pk) pk = Math.abs(x);
      const sig = new Float32Array(raw.length); for (let i = 0; i < raw.length; i++) sig[i] = raw[i] * 0.8 / (pk || 1);
      const n = m.nfft, P = fftPlan(n), re = P.re, im = P.im, norm = P.ws * P.ws, [f0, f1] = m.span, binHz = SR / n;
      let w2 = 0; for (let i = 0; i < n; i++) w2 += P.win[i] * P.win[i];
      // même calcul que spectrumRaw() de la page, sur W colonnes
      function row(center) {
        const st = center - (n >> 1), out = new Float32Array(W);
        for (let i = 0; i < n; i++) { const j = st + i; re[i] = (j >= 0 && j < sig.length ? sig[j] : 0) * P.win[i]; im[i] = 0; }
        fft(re, im, P.rev);
        const pw = b => (re[b] * re[b] + im[b] * im[b]) / norm;
        for (let x = 0; x < W; x++) {
          const fa = f0 + (x / W) * (f1 - f0), fb = f0 + ((x + 1) / W) * (f1 - f0), ba = fa / binHz, bb = fb / binHz; let p;
          if (bb - ba < 1) { const c = (ba + bb) / 2, i0 = Math.floor(c), u = c - i0; p = pw(i0) * (1 - u) + pw(Math.min(n / 2, i0 + 1)) * u; }
          else { p = 0; for (let b = Math.floor(ba); b <= Math.floor(bb) && b <= n / 2; b++) { const q = pw(b); if (q > p) p = q; } }
          out[x] = 10 * Math.log10(p + 1e-15);
        }
        return out;
      }
      const q = d => Math.max(0, Math.min(255, Math.round((d - DB0) / DBQ)));
      const dur = sig.length / SR, nrows = Math.ceil(dur * m.rps);
      const fp = new Uint8Array(FPH * W), all = [];
      for (let y = 0; y < FPH; y++) { const r = row(Math.round((y + 0.5) / FPH * sig.length)); for (let x = 0; x < W; x++) { fp[y * W + x] = q(r[x]); all.push(r[x]); } }
      all.sort((a, b) => a - b);
      const vmax = all[Math.floor(all.length * 0.997)];
      const wf = new Uint8Array(nrows * W);
      for (let k = 0; k < nrows; k++) { const r = row(Math.round(k / m.rps * SR)); for (let x = 0; x < W; x++) wf[k * W + x] = q(r[x]); }
      const pcm = new Int16Array(sig.length); for (let i = 0; i < sig.length; i++) pcm[i] = Math.round(sig[i] * 32767);
      const b64 = a => { let s = ""; const u = new Uint8Array(a.buffer, a.byteOffset, a.byteLength); for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(s); };
      // nw : puissance du bruit blanc par case de FFT, pour un écart-type de 1 (bruit ajouté en direct)
      return { pcm: b64(pcm), fp: b64(fp), wf: b64(wf), nrows, vmax, nw: w2 / norm, dur };
    }, [m.id, W, FPH, DB0, DBQ]);
    const pcm = Buffer.from(r.pcm, "base64");
    fs.writeFileSync(path.join(sigDir, `${m.id}_${v}.wav`), wav(new Int16Array(pcm.buffer, pcm.byteOffset, pcm.length / 2)));
    // en-tête .spc (16 octets, petit-boutiste) : "VSP1", W, nrows, FPH, vmax x10, nw x1e6 (u16 : réservé 0)
    const h = Buffer.alloc(16);
    h.write("VSP1", 0); h.writeUInt16LE(W, 4); h.writeUInt16LE(r.nrows, 6); h.writeUInt16LE(FPH, 8);
    h.writeInt16LE(Math.round(r.vmax * 10), 10); h.writeUInt32LE(Math.round(r.nw * 1e9), 12);
    const spc = Buffer.concat([h, Buffer.from(r.fp, "base64"), Buffer.from(r.wf, "base64")]);
    fs.writeFileSync(path.join(sigDir, `${m.id}_${v}.spc`), spc);
    entry.dur.push(Math.round(r.dur * 10) / 10);
    total += pcm.length + 44 + spc.length;
  }
  index.push(entry);
  process.stdout.write(`${m.id} ${entry.dur.join("/")} s\n`);
}
fs.writeFileSync(path.join(sigDir, "index.json"), JSON.stringify(index));
await browser.close();
console.log(`sons et spectres : ${index.length} signaux x ${NVAR}, ${(total / 1048576).toFixed(1)} Mo`);
