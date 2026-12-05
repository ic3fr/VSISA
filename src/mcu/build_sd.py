# Prepare le dossier "vsisa" de la carte microSD pour l'application VSISA de la carte
# NiceMCU-32S-DEV 2,8" IPS (lanceur ICE BOOT, depot ic3fr/icemcu-visio).
#
#   python3 src/mcu/build_sd.py [dossier de sortie] [variantes]
#   (par defaut : dist/sd, 3 variantes de chaque son)
#
# Copier ensuite le dossier <sortie>/vsisa a la racine de la carte SD.
# Necessite : Node.js + Playwright (Chromium), Python 3 + Pillow,
#             polices DejaVu Sans et WenQuanYi Zen Hei (paquets fonts-dejavu, fonts-wqy-zenhei).
#
# Contenu de /vsisa :
#   sig/index.json            liste des signaux (groupe, bande affichee, lignes/s, fiche du livre)
#   sig/<id>_<v>.wav          son (12 000 ech./s, 16 bits, mono), identique a la page web
#   sig/<id>_<v>.spc          empreinte et waterfall calcules d'avance (render.mjs)
#   lang/langs.txt            code, nom, police de chaque langue
#   lang/<l>/ui.txt           textes de l'interface et noms des groupes
#   lang/<l>/names.txt        nom et sigle de chaque signal (liste)
#   lang/<l>/<id>.txt         fiche de chaque signal (nom, titre, principe, ecran, details)
#   font/<police>.vlw         polices lissees (TFT_eSPI), avec seulement les caracteres utilises
#   web/index.html            la page complete (pour un telephone, plus tard en WiFi)
import json, os, shutil, struct, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(H))
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "dist", "sd")
NVAR = int(sys.argv[2]) if len(sys.argv) > 2 else 3
V = os.path.join(OUT, "vsisa")

LANGS = [("fr", "Français"), ("en", "English"), ("es", "Español"), ("de", "Deutsch"), ("nl", "Nederlands"),
         ("cs", "Čeština"), ("pt", "Português"), ("it", "Italiano"), ("pl", "Polski"), ("ru", "Русский"),
         ("uk", "Українська"), ("zh", "中文"), ("ja", "日本語")]
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
WQY = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"
FONT_OF = {"ru": "cyr", "uk": "cyr", "zh": "zh", "ja": "ja"}          # les autres : "latin"
FONT_FILE = {"latin": DEJAVU, "cyr": DEJAVU, "zh": WQY, "ja": WQY}
SIZE = 16                                                            # hauteur des polices (pixels)
# caracteres toujours presents (chiffres, unites, symboles de l'interface)
BASE = "".join(chr(c) for c in range(32, 127)) + "°±µ·×–—…«»“”„‘’▶■◀▲▼✓✗→←"

def cjk(cp):
    return 0x2E80 <= cp <= 0x9FFF or 0xF900 <= cp <= 0xFAFF or 0xFE30 <= cp <= 0xFE4F or 0xFF00 <= cp <= 0xFFEF

def vlw(path, ttf, chars, size):
    """Police lissee au format .vlw de Processing, lue par TFT_eSPI (loadFont).
    ttf = WQY : ideogrammes et kana en WenQuanYi, le reste en DejaVu (accents, cyrillique)."""
    dv = ImageFont.truetype(DEJAVU, size)
    wq = ImageFont.truetype(WQY, size, index=0) if ttf == WQY else None
    asc, desc = (wq or dv).getmetrics()
    glyphs = []
    for ch in sorted(set(chars)):
        cp = ord(ch)
        if cp < 32 or cp > 0xFFFF or ch in "\n\r\t":
            continue
        f = wq if wq and cjk(cp) else dv
        l, t, r, b = f.getbbox(ch, anchor="ls")
        w, h = max(0, r - l), max(0, b - t)
        adv = int(round(f.getlength(ch)))
        if w == 0 or h == 0:
            w = h = 0; t = l = 0
            bmp = b""
        else:
            im = Image.new("L", (w, h), 0)
            ImageDraw.Draw(im).text((-l, -t), ch, font=f, fill=255, anchor="ls")
            bmp = im.tobytes()
        glyphs.append((cp, h, w, adv, -t, l, bmp))
    out = [struct.pack(">6i", len(glyphs), 11, size, 0, asc, desc)]
    out += [struct.pack(">7i", cp, h, w, adv, dy, dx, 0) for cp, h, w, adv, dy, dx, _ in glyphs]
    out += [g[6] for g in glyphs]
    name = os.path.basename(path).encode()
    out += [bytes([len(name)]), name, b"\0", bytes([len(name)]), name, b"\0", b"\1"]
    data = b"".join(out)
    open(path, "wb").write(data)
    return len(glyphs), len(data)

def clean(s):
    return str(s).replace("\r", " ").replace("\n", " ").strip()

def main():
    subprocess.run([sys.executable, os.path.join(ROOT, "src", "build.py")], check=True)
    if os.path.isdir(V):
        shutil.rmtree(V)
    os.makedirs(V)
    # 1. sons et spectres (memes generateurs que la page)
    subprocess.run(["node", os.path.join(H, "render.mjs"), os.path.join(ROOT, "index.html"), V, str(NVAR)], check=True)
    index = json.load(open(os.path.join(V, "sig", "index.json"), encoding="utf-8"))
    ids = [m["id"] for m in index]
    # 2. textes
    data = {l: json.load(open(os.path.join(ROOT, "src", "i18n", l + ".json"), encoding="utf-8")) for l, _ in LANGS}
    ui_mcu = json.load(open(os.path.join(H, "ui_mcu.json"), encoding="utf-8"))
    used = {}                                                    # caracteres utilises par police
    fr = data["fr"]
    for l, name in LANGS:
        d, fam = data[l], FONT_OF.get(l, "latin")
        chars = used.setdefault(fam, set(BASE))
        chars.update(name)                                       # nom de la langue (reglages)
        os.makedirs(os.path.join(V, "lang", l))
        ui = dict(fr["ui"]); ui.update(d.get("ui", {}))
        ui.update(ui_mcu["fr"]); ui.update(ui_mcu[l])
        groups = d.get("groups") or fr["groups"]
        lines = [f"{k}={clean(v)}" for k, v in ui.items()] + [f"g{i}={clean(g)}" for i, g in enumerate(groups)]
        txt = "\n".join(lines) + "\n"
        open(os.path.join(V, "lang", l, "ui.txt"), "w", encoding="utf-8").write(txt)
        chars.update(txt)
        names = []
        for mid in ids:
            f0 = fr["modes"][mid]; o = dict(f0); o.update(d.get("modes", {}).get(mid, {}))
            names.append(f"{mid}\t{clean(o.get('nm') or f0['nm'])}\t{clean(o.get('sh') or f0.get('sh', ''))}")
            lines = [f"nm={clean(o.get('nm') or f0['nm'])}", f"sh={clean(o.get('sh') or f0.get('sh', ''))}",
                     f"t={clean(o.get('t', ''))}", f"h={clean(o.get('h', ''))}", f"l={clean(o.get('l', ''))}"]
            if o.get("n"):
                lines.append(f"n={clean(o['n'])}")
            lines += [f"r={clean(k)}\t{clean(v)}" for k, v in (o.get("r") or [])]
            txt = "\n".join(lines) + "\n"
            open(os.path.join(V, "lang", l, mid + ".txt"), "w", encoding="utf-8").write(txt)
            chars.update(txt)
        open(os.path.join(V, "lang", l, "names.txt"), "w", encoding="utf-8").write("\n".join(names) + "\n")
    open(os.path.join(V, "lang", "langs.txt"), "w", encoding="utf-8").write(
        "".join(f"{l}\t{n}\t{FONT_OF.get(l, 'latin')}\n" for l, n in LANGS))
    # 3. polices
    os.makedirs(os.path.join(V, "font"))
    for fam, chars in used.items():
        n, size = vlw(os.path.join(V, "font", fam + ".vlw"), FONT_FILE[fam], chars, SIZE)
        print(f"police {fam} : {n} caracteres, {size // 1024} Ko")
    n, size = vlw(os.path.join(V, "font", "langs.vlw"), WQY, set(BASE + "".join(n for _, n in LANGS)), SIZE)
    print(f"police langs : {n} caracteres, {size // 1024} Ko")
    # 4. la page complete
    os.makedirs(os.path.join(V, "web"))
    shutil.copy(os.path.join(ROOT, "index.html"), os.path.join(V, "web", "index.html"))
    open(os.path.join(V, "LISEZMOI.txt"), "w", encoding="utf-8").write(
        "VSISA pour la carte NiceMCU-32S-DEV 2,8\" IPS (ICE BOOT)\n"
        "Copier ce dossier \"vsisa\" a la racine de la carte microSD, avec le firmware\n"
        "vsisa-x.y.bin dans /firmware, puis toucher l'icone VSISA dans le lanceur.\n"
        "https://github.com/ic3fr/VSISA  -  licence CC BY-NC-SA 4.0, ne pas vendre.\n")
    total = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(V) for f in fs)
    nfiles = sum(len(fs) for _, _, fs in os.walk(V))
    print(f"ok {V} : {nfiles} fichiers, {total / 1048576:.1f} Mo")

if __name__ == "__main__":
    main()
