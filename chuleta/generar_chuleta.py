#!/usr/bin/env python3
"""
Genera la chuleta del Lily58 (una sola imagen PNG con todas las capas y los
paneles de atajos) a partir del keymap de ZMK.

Uso:
    python3 chuleta/generar_chuleta.py                       # PNG en chuleta/salida/
    python3 chuleta/generar_chuleta.py --salida /ruta/chuleta.png --version "V4 · 08/12/26"

Lee:
    config/lily58-qwerty-es.keymap   -> qué hace cada tecla (fuente de verdad)
    chuleta/leyendas.json            -> qué dibujar para cada tecla (español de Mac)
    chuleta/atajos.json              -> paneles de atajos
Necesita Google Chrome (o Chromium) instalado para convertir la página a PNG.
Solo usa la biblioteca estándar de Python.
"""
import argparse, html, json, os, re, shutil, subprocess, sys, tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(AQUI)

# ---------------------------------------------------------------- colores
GRANATE, MALVA = "#6D3746", "#67626C"
GRANATE_OSC, MALVA_OSC = "#3A2228", "#38353C"
CREMA, SECUNDARIA, FONDO = "#EDE3CC", "#CED3E0", "#1C1C20"

# Posiciones con tecla física gris malva (bordes, teclas interiores, pulgares)
FUNC = {0, 12, 24, 36, 42, 43, 49, 50, 51, 52, 53, 54, 55, 56, 57}

# Posición -> (columna, fila) en una cuadrícula de 15 columnas
#   0  1  2  3  4  5          6  7  8  9 10 11
#  12 ...                     ...            23
#  24 ...                     ...            35
#  36 37 38 39 40 41 42   43 44 45 46 47 48 49
#           50 51 52 53   54 55 56 57
def celda(i):
    if i < 36:
        fila, c = divmod(i, 12)
        return (c if c < 6 else c + 3, fila)
    if i < 50:
        c = i - 36
        return (c if c < 7 else c + 1, 3)
    c = i - 50
    return (c + 3 if c < 4 else c + 4, 4)

# Desfase vertical de cada columna (stagger del Lily58), en fracción de tecla
STAGGER = {0: .30, 1: .22, 2: .07, 3: 0, 4: .07, 5: .15, 6: .5,
           8: .5, 9: .15, 10: .07, 11: 0, 12: .07, 13: .22, 14: .30}


def leer_keymap(ruta):
    txt = open(ruta, encoding="utf-8").read()
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    txt = re.sub(r"//[^\n]*", "", txt)
    capas = []
    for m in re.finditer(r'(\w+)\s*\{[^{}]*?display-name\s*=\s*"([^"]+)"\s*;[^{}]*?bindings\s*=\s*<(.*?)>\s*;', txt, re.S):
        teclas = re.findall(r"&\w+(?:\s+(?!&)\S+)*", m.group(3))
        teclas = [" ".join(t.split()) for t in teclas]
        capas.append({"nombre": m.group(2), "teclas": teclas})
    return capas


def leyenda(b, ley):
    """Devuelve dict con t (principal), s (Shift), d (descripción), tipo."""
    kc, bind = ley["keycodes"], ley["bindings"]
    if b == "&trans":
        return {"t": "▽", "tipo": "trans"}
    if b == "&none":
        return {"t": "", "tipo": "none"}
    if b in bind:
        return dict(bind[b])
    p = b.split()
    if p[0] == "&kp" and len(p) == 2:
        return dict(kc.get(p[1], {"t": p[1]}))
    if p[0] in ("&hml", "&hmr", "&mt") and len(p) == 3:       # home row mods
        r = dict(kc.get(p[2], {"t": p[2]}))
        r["d"] = kc.get(p[1], {"t": p[1]})["t"]
        r["tipo"] = "hrm"
        return r
    if p[0] == "&sk" and len(p) == 2:
        return {"t": kc.get(p[1], {"t": p[1]})["t"], "d": "sticky"}
    return {"t": b.replace("&", "")}


ACENTO, GRIS_TXT = SECUNDARIA, "#8E8A93"
ANCHO, ALTO = 2400, 1500          # 16:10; se exporta al doble (4800 x 3000)


def lado(i):
    if 50 <= i <= 53:
        return "pulgar izq."
    if 54 <= i <= 57:
        return "pulgar dcho."
    return "izq." if celda(i)[0] < 7 else "dcha."


def teclas_de_capa(idx, base):
    """Posiciones de Base que abren la capa idx al mantenerlas."""
    return [i for i, b in enumerate(base["teclas"])
            if b.split()[0] in ("&mo", "&lt", "&spc") and b.split()[1] == str(idx)]


def ayuda_capa(idx, base, ley):
    if idx == 0:
        return "Toque = tecla · abajo, en pequeño, lo que hace si la mantienes · ⇪ = Hyper de Raycast (⌃⌥⇧⌘)"
    partes = [f'{leyenda(base["teclas"][i], ley).get("t", "")} ({lado(i)})' for i in teclas_de_capa(idx, base)]
    return "Mantén " + " o ".join(partes) if partes else ""


def html_capa(capa, idx, base, ley):
    sostenidas = set(teclas_de_capa(idx, base)) if idx > 0 else set()
    piezas = []
    for i, b in enumerate(capa["teclas"]):
        if i > 57:
            break
        if i in sostenidas:
            L = leyenda(base["teclas"][i], ley)
        else:
            L = leyenda(b, ley)
        col, fila = celda(i)
        if fila == 4:   # pulgares: en línea, los dos interiores un poco más bajos
            top = (4.35 + (0.25 if col in (6, 8) else 0)) * 74
        else:
            top = (fila + STAGGER.get(col, 0)) * 74
        left = col * 74
        func = i in FUNC
        tipo = L.get("tipo")
        if i in sostenidas:
            bg, cls = (MALVA if func else GRANATE), "key held"
        elif tipo in ("trans", "none"):
            bg, cls = (MALVA_OSC if func else GRANATE_OSC), "key vacia"
        else:
            bg, cls = (MALVA if func else GRANATE), "key"
        t = "·" if tipo == "trans" else L.get("t", "")
        largo = " largo" if len(t) > 3 else ""
        s = f'<span class="s">{html.escape(L["s"])}</span>' if L.get("s") else ""
        d = f'<span class="d">{html.escape(L["d"])}</span>' if L.get("d") else ""
        piezas.append(f'<div class="{cls}" style="left:{left}px;top:{top}px;background:{bg}">'
                      f'{s}<span class="t{largo}">{html.escape(t)}</span>{d}</div>')
    ayuda = ayuda_capa(idx, base, ley)
    return (f'<section class="capa"><h2>{idx} · {html.escape(capa["nombre"])}</h2>'
            f'<p class="ayuda">{html.escape(ayuda)}</p>'
            f'<div class="teclado">{"".join(piezas)}</div></section>')


def html_atajos(atajos, columnas):
    out = []
    for g in atajos.get("grupos", []):
        filas = "".join(f'<div class="fila"><span class="kbd">{html.escape(it["teclas"])}</span>'
                        f'<span class="txt">{html.escape(it["texto"])}</span></div>' for it in g["items"])
        sub = f'<p class="ayuda">{html.escape(g["subtitulo"])}</p>' if g.get("subtitulo") else ""
        out.append(f'<div class="grupo"><h2>{html.escape(g["titulo"])}</h2>{sub}{filas}</div>')
    return f'<section class="atajos" style="column-count:{columnas}">{"".join(out)}</section>'


CSS = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{width:{ANCHO}px;height:{ALTO}px;overflow:hidden;background:{FONDO}}}
body{{color:{CREMA};font-family:-apple-system,"SF Pro Text","Helvetica Neue","DejaVu Sans",sans-serif}}
#todo{{width:{ANCHO}px;padding:44px 48px;transform-origin:top left}}
header{{display:flex;align-items:flex-end;gap:24px;margin-bottom:34px}}
header h1{{font-size:36px;font-weight:600}}
header .sub{{font-size:19px;color:{GRIS_TXT};margin-top:8px}}
header .v{{color:{ACENTO};font-weight:500}}
header .leyenda{{margin-left:auto;display:flex;gap:20px;font-size:16px;color:{GRIS_TXT};align-items:center}}
.sw{{display:inline-block;width:16px;height:16px;border-radius:4px;vertical-align:-2px;margin-right:6px}}
.sw.held{{background:transparent;border:2.5px solid {ACENTO}}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:40px 0}}
.grid>section:nth-child(odd){{padding-right:36px;border-right:2px solid #34333A}}
.grid>section:nth-child(even){{padding-left:36px}}
.capa h2,.atajos h2{{font-size:22px;font-weight:600;color:{ACENTO}}}
.ayuda{{font-size:15px;color:{GRIS_TXT};margin:5px 0 16px}}
.teclado{{position:relative;width:{15*74}px;height:{5*74+50}px}}
.key{{position:absolute;width:68px;height:68px;border-radius:10px;display:flex;flex-direction:column;
  align-items:center;justify-content:center;border:1px solid rgba(255,255,255,.07);
  box-shadow:inset 0 -3px 0 rgba(0,0,0,.25)}}
.key .t{{font-size:24px;line-height:1}}
.key .t.largo{{font-size:15px}}
.key .s{{position:absolute;top:5px;right:8px;font-size:13px;color:{SECUNDARIA}}}
.key .d{{font-size:11.5px;color:{SECUNDARIA};margin-top:6px;text-align:center;line-height:1.05;padding:0 3px}}
.key.vacia{{border-color:rgba(255,255,255,.03);box-shadow:none}}
.key.vacia .t{{color:#7A6C73;font-size:22px}}
.key.held{{border:3px solid {ACENTO}}}
.key.held .t{{font-size:15px;font-weight:600}}
.atajos{{column-gap:44px}}
.atajos .grupo{{break-inside:avoid;margin-bottom:26px}}
.atajos .grupo h2{{margin-bottom:12px}}
.atajos .grupo .ayuda{{margin-top:-6px}}
.atajos .fila{{display:flex;align-items:center;gap:14px;font-size:18px;margin-bottom:8px}}
.kbd{{flex:none;min-width:58px;padding:5px 10px;border-radius:7px;background:{MALVA};
  border:1px solid rgba(255,255,255,.08);text-align:center;font-size:16px;font-weight:600}}
.txt{{font-weight:500}}
"""

AJUSTE = f"""<script>
const t = document.getElementById('todo');
const h = t.scrollHeight;
if (h > {ALTO}) t.style.transform = 'scale(' + ({ALTO} / h) + ')';
</script>"""


def generar_html(capas, ley, atajos, version):
    base = capas[0]
    bloques = [html_capa(c, i, base, ley) for i, c in enumerate(capas)]
    if len(capas) % 2:      # queda un hueco al lado de la última capa: ahí van los atajos
        bloques.append(html_atajos(atajos, 2))
        abajo = ""
    else:                   # si no, debajo, a todo el ancho
        abajo = f'<div style="margin-top:40px">{html_atajos(atajos, 4)}</div>'
    leyenda_col = (f'<span><span class="sw" style="background:{GRANATE}"></span>letras</span>'
                   f'<span><span class="sw" style="background:{MALVA}"></span>función</span>'
                   f'<span><span class="sw held"></span>tecla que mantienes</span>'
                   f'<span>· igual que en Base</span>')
    v = f' · <span class="v">{html.escape(version)}</span>' if version else ""
    return (f'<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>{CSS}</style></head><body>'
            f'<div id="todo"><header><div><h1>Lily58 · macOS Español ISO</h1>'
            f'<p class="sub">⌃⌥⌘M (tecla Mapa) abre y cierra esta chuleta · Esc o clic para cerrar{v}</p></div>'
            f'<span class="leyenda">{leyenda_col}</span></header>'
            f'<div class="grid">{"".join(bloques)}</div>{abajo}</div>{AJUSTE}</body></html>')


def buscar_chrome():
    for c in ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium",
              shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser")]:
        if c and os.path.exists(c):
            return c
    sys.exit("No encuentro Google Chrome ni Chromium para convertir a PNG.")


def a_png(html_txt, salida):
    with tempfile.TemporaryDirectory() as tmp:
        ruta = os.path.join(tmp, "chuleta.html")
        open(ruta, "w", encoding="utf-8").write(html_txt)
        cmd = [buscar_chrome(), "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
               f"--window-size={ANCHO},{ALTO}", "--force-device-scale-factor=2", "--virtual-time-budget=2000",
               f"--screenshot={os.path.abspath(salida)}", "file://" + ruta]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keymap", default=os.path.join(REPO, "config", "lily58-qwerty-es.keymap"))
    ap.add_argument("--salida", default=os.path.join(AQUI, "salida", "lily58-chuleta.png"))
    ap.add_argument("--version", default="")
    ap.add_argument("--html", action="store_true", help="guardar también el HTML (para revisar)")
    a = ap.parse_args()
    ley = json.load(open(os.path.join(AQUI, "leyendas.json"), encoding="utf-8"))
    atajos = json.load(open(os.path.join(AQUI, "atajos.json"), encoding="utf-8"))
    capas = leer_keymap(a.keymap)
    if not capas:
        sys.exit("No he encontrado capas con display-name en el keymap.")
    doc = generar_html(capas, ley, atajos, a.version)
    os.makedirs(os.path.dirname(os.path.abspath(a.salida)), exist_ok=True)
    if a.html:
        open(os.path.splitext(a.salida)[0] + ".html", "w", encoding="utf-8").write(doc)
    a_png(doc, a.salida)
    print(f"Chuleta generada: {a.salida}  ({len(capas)} capas)")


if __name__ == "__main__":
    main()
