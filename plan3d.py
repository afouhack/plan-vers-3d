#!/usr/bin/env python3
"""plan3d — plans 2D (DXF / DWG / PDF vectoriel) -> maquette 3D (GLB, OBJ, DAE, FBX, BLEND).

Sous-commandes :
  inspect  <plan.dxf|.dwg> [--out DIR] [--clip x0 y0 x1 y1] [--layers A,B]
  pdf2dxf  <plan.pdf> --scale 100 [--page 1] [--out plan.dxf]
  build    <config.json>
  blender  --glb in.glb [--fbx out.fbx] [--blend out.blend] [--render out.png]
"""
import sys, os, re, json, math, argparse, fnmatch, shutil, subprocess, tempfile
from collections import Counter, defaultdict

UNIT_M = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0}
UNIT_NAMES = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254, "ft": 0.3048}
# Matériaux par défaut : couleur sRGB 0-255, texture ('brick', 'tile', 'roughcast' ou None), rugosité, métal, alpha.
MATERIALS = {
    "Murs": {"color": [142, 64, 46], "texture": "brick", "mortar": [150, 146, 138], "rough": 0.9},
    "Brique_rouge": {"color": [142, 64, 46], "texture": "brick", "mortar": [150, 146, 138], "rough": 0.9},
    "Brique_creme": {"color": [226, 205, 164], "texture": "brick", "mortar": [176, 172, 160], "rough": 0.9},
    "Crepi_blanc": {"color": [236, 233, 225], "texture": "roughcast", "rough": 0.95},
    "Joint_mortier": {"color": [170, 162, 156], "rough": 0.95},
    "Enduit_interieur": {"color": [245, 245, 241], "rough": 0.95},
    "Toiture": {"color": [58, 58, 64], "texture": "tile", "rough": 0.6},
    "Toit_plat": {"color": [40, 40, 44], "rough": 0.8},
    "Couvre_mur": {"color": [158, 153, 148], "rough": 0.6},
    "Dalle": {"color": [115, 115, 110], "rough": 0.9},
    "Seuils": {"color": [153, 153, 148], "rough": 0.7},
    "Menuiseries": {"color": [97, 61, 38], "rough": 0.5},
    "Chassis_RAL7039": {"color": [108, 105, 97], "rough": 0.4, "metal": 0.2},
    "Chassis_blanc": {"color": [235, 235, 232], "rough": 0.4},
    "Chassis_anthracite": {"color": [56, 60, 64], "rough": 0.4, "metal": 0.2},
    "Portes": {"color": [92, 56, 33], "rough": 0.5},
    "Poignees": {"color": [150, 150, 155], "rough": 0.3, "metal": 1.0},
    "Tirant_noir": {"color": [18, 18, 20], "rough": 0.5},
    "Vitrage": {"color": [150, 200, 240], "rough": 0.05, "alpha": 0.25},
    "Vitrage_depoli": {"color": [240, 245, 250], "rough": 0.5, "alpha": 0.7},
    "Rives": {"color": [77, 77, 84], "rough": 0.5, "metal": 0.2},
    "Zinc": {"color": [84, 87, 94], "rough": 0.4, "metal": 0.8},
    "Pelouse": {"color": [38, 77, 15], "rough": 0.95},
    "Voirie": {"color": [31, 31, 31], "rough": 0.9},
    "Paves": {"color": [140, 97, 71], "rough": 0.9},
    "Gravier": {"color": [128, 122, 112], "rough": 0.95},
    "Haie": {"color": [15, 41, 10], "rough": 0.8},
    "Cloture": {"color": [5, 5, 6], "rough": 0.35, "metal": 0.8},
    "Pierre_bleue": {"color": [140, 138, 133], "rough": 0.6},
    "Voisins": {"color": [128, 60, 44], "texture": "brick", "mortar": [150, 146, 138], "rough": 0.9},
    "VoisinsToit": {"color": [50, 50, 55], "texture": "tile", "rough": 0.7},
    "Arbres": {"color": [40, 80, 30], "rough": 0.8},
    "Tronc": {"color": [90, 64, 46], "rough": 0.9},
}

# ----------------------------------------------------------------- lecture DXF
def dwg_to_dxf(path):
    out = os.path.join(tempfile.mkdtemp(), os.path.splitext(os.path.basename(path))[0] + ".dxf")
    try:
        from ezdxf.addons import odafc
        if odafc.is_installed():
            odafc.convert(path, out, version="R2013")
            return out
    except Exception:
        pass
    if shutil.which("dwg2dxf"):
        subprocess.run(["dwg2dxf", "-y", "-o", out, path], check=False, capture_output=True)
        if os.path.exists(out):
            return out
    sys.exit("DWG non lisible ici (ni ODA File Converter ni LibreDWG). Demander un export DXF "
             "(AutoCAD/BricsCAD : Enregistrer sous > DXF 2013) ou le PDF vectoriel du plan.")

def read_doc(path):
    import ezdxf
    from ezdxf import recover
    if path.lower().endswith(".dwg"):
        path = dwg_to_dxf(path)
    try:
        doc, _ = recover.readfile(path)
    except Exception:
        doc = ezdxf.readfile(path)
    return doc

def guess_unit(doc, extent_span):
    code = doc.header.get("$INSUNITS", 0)
    if code in UNIT_M:
        return UNIT_M[code], f"$INSUNITS={code}"
    if extent_span > 2000: return 0.001, "devinée (mm)"
    if extent_span > 200: return 0.01, "devinée (cm)"
    return 1.0, "devinée (m)"

def iter_entities(entities, depth=0, parent_layer=None, block=None):
    for e in entities:
        t = e.dxftype()
        layer = e.dxf.get("layer", "0")
        if layer == "0" and parent_layer:
            layer = parent_layer
        if t == "INSERT":
            name = e.dxf.name
            yield t, layer, name, e
            if depth < 8:
                try:
                    subs = list(e.virtual_entities())
                except Exception:
                    continue
                yield from iter_entities(subs, depth + 1, layer, block or name)
        else:
            yield t, layer, block, e

def entity_polylines(t, e, tol):
    from ezdxf import path as ezpath
    try:
        if t == "LINE":
            s, n = e.dxf.start, e.dxf.end
            return [([(s.x, s.y), (n.x, n.y)], False)]
        if t == "HATCH":
            return [([(v.x, v.y) for v in p.flattening(tol)], True) for p in ezpath.from_hatch(e)]
        if t in ("TEXT", "MTEXT", "DIMENSION", "POINT", "ATTRIB", "ATTDEF", "VIEWPORT", "IMAGE"):
            return []
        p = ezpath.make_path(e)
        pts = [(v.x, v.y) for v in p.flattening(tol)]
        if len(pts) < 2:
            return []
        closed = bool(getattr(e, "closed", False) or getattr(e, "is_closed", False)
                      or t in ("CIRCLE", "SOLID", "TRACE")
                      or math.dist(pts[0], pts[-1]) < tol)
        return [(pts, closed)]
    except Exception:
        return []

def entity_text(t, e):
    try:
        if t == "TEXT": return e.dxf.text, e.dxf.insert
        if t == "MTEXT": return e.plain_text(), e.dxf.insert
    except Exception:
        pass
    return None

NORTH_RE = __import__("re").compile(r"(?i)(^|[^a-z])(nord|north|rose[ _-]?des[ _-]?vents|boussole)([^a-z]|$)")

def collect(path, unit=None, tol_m=0.01):
    """Renvoie {'unit','unit_src','items':[(layer, block, pts_m, closed)], 'texts', 'blocks'}.
    La lecture d'un gros DXF prend souvent 20–30 s : le résultat est gardé en cache (clé : chemin, taille, date, unité),
    si bien que les reconstructions suivantes ne relisent plus le fichier."""
    import pickle, hashlib
    try:
        st_ = os.stat(path)
        key = hashlib.sha1(f"{os.path.abspath(path)}|{st_.st_size}|{st_.st_mtime_ns}|{unit}|{tol_m}|v2".encode()).hexdigest()[:16]
        cdir = os.path.join(os.path.expanduser("~"), ".cache", "plan3d"); cf = os.path.join(cdir, key + ".pkl")
        if os.path.exists(cf):
            with open(cf, "rb") as f: return pickle.load(f)
    except OSError:
        cf = None
    res = _collect(path, unit, tol_m)
    if cf:
        try:
            os.makedirs(cdir, exist_ok=True)
            with open(cf, "wb") as f: pickle.dump(res, f)
        except Exception: pass
    return res

def _collect(path, unit=None, tol_m=0.01):
    doc = read_doc(path)
    msp = doc.modelspace()
    raw, texts, blocks = [], [], Counter()
    ext = doc.header.get("$EXTMAX", (0, 0, 0)), doc.header.get("$EXTMIN", (0, 0, 0))
    span = max(abs(ext[0][0] - ext[1][0]), abs(ext[0][1] - ext[1][1]))
    if span <= 0 or span > 1e8:
        span = 0
    u, src = (UNIT_NAMES[unit], "config") if unit else guess_unit(doc, span or 10000)
    tol = tol_m / u
    north = []
    for t, layer, block, e in iter_entities(msp):
        if t == "INSERT":
            blocks[(e.dxf.name, layer)] += 1
            if NORTH_RE.search(e.dxf.name) or NORTH_RE.search(layer):
                ip = e.dxf.insert
                north.append({"source": "bloc", "block": e.dxf.name, "layer": layer, "xy_m": [round(ip.x, 3), round(ip.y, 3)],
                              "rotation": round(float(e.dxf.get("rotation", 0.0)) % 360, 2)})
            continue
        tx = entity_text(t, e)
        if tx:
            texts.append((layer, tx[0], tx[1].x * u, tx[1].y * u))
            continue
        for pts, closed in entity_polylines(t, e, tol):
            raw.append((layer, block, t, [(x * u, y * u) for x, y in pts], closed))
    for n_ in north: n_["xy_m"] = [round(n_["xy_m"][0] * u, 2), round(n_["xy_m"][1] * u, 2)]
    for l_, s_, x_, y_ in texts:
        if s_.strip().upper() in ("N", "NORD", "NORTH", "N.") or NORTH_RE.search(l_):
            north.append({"source": "texte", "text": s_.strip()[:20], "layer": l_, "xy_m": [round(x_, 2), round(y_, 2)]})
    return {"unit": u, "unit_src": src, "items": raw, "texts": texts, "blocks": blocks, "north": north}

def bbox_of(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)

def clip_items(items, clip):
    if not clip:
        return items
    x0, y0, x1, y1 = clip
    out = []
    for it in items:
        b = bbox_of(it[3])
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            out.append(it)
    return out

# ----------------------------------------------------------------- inspect
def find_zones(items, gap=1.5):
    from shapely.geometry import box
    from shapely.ops import unary_union
    boxes = []
    for it in items:
        b = bbox_of(it[3])
        boxes.append(box(b[0] - gap, b[1] - gap, b[2] + gap, b[3] + gap))
    if not boxes:
        return []
    u = unary_union(boxes)
    geoms = list(getattr(u, "geoms", [u]))
    zones = []
    for g in geoms:
        x0, y0, x1, y1 = g.bounds
        zones.append([x0 + gap, y0 + gap, x1 - gap, y1 - gap])
    zones.sort(key=lambda z: -(z[2] - z[0]) * (z[3] - z[1]))
    res = []
    for i, z in enumerate(zones):
        n = sum(1 for it in items if z[0] - 1e-6 <= bbox_of(it[3])[0] and bbox_of(it[3])[2] <= z[2] + 1e-6
                and z[1] - 1e-6 <= bbox_of(it[3])[1] and bbox_of(it[3])[3] <= z[3] + 1e-6)
        res.append({"id": f"Z{i+1}", "bbox_m": [round(v, 3) for v in z],
                    "size_m": [round(z[2] - z[0], 2), round(z[3] - z[1], 2)], "entities": n})
    return res

def draw_plan(items, png, title="", zones=None, highlight=None, max_layers_legend=40):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    by_layer = defaultdict(list)
    for layer, block, t, pts, closed in items:
        seg = pts + [pts[0]] if closed else pts
        by_layer[layer].append(seg)
    cmap = plt.get_cmap("tab20")
    fig, ax = plt.subplots(figsize=(16, 11), dpi=130)
    for i, (layer, segs) in enumerate(sorted(by_layer.items(), key=lambda kv: -len(kv[1]))):
        col = cmap(i % 20)
        lw = 0.6
        if highlight is not None:
            if layer in highlight:
                lw = 1.2
            else:
                col, lw = (0.75, 0.75, 0.75, 0.6), 0.3
        ax.add_collection(LineCollection(segs, colors=[col], linewidths=lw,
                                         label=f"{layer} ({len(segs)})" if i < max_layers_legend else None))
    for z in zones or []:
        x0, y0, x1, y1 = z["bbox_m"]
        ax.add_patch(plt.Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="red", lw=1.2, ls="--"))
        ax.text(x0, y1, z["id"], color="red", fontsize=12, va="bottom", weight="bold")
    ax.autoscale(); ax.set_aspect("equal"); ax.grid(alpha=0.25)
    ax.set_title(title + "  (coordonnées en m)")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=7, frameon=False)
    fig.tight_layout(); fig.savefig(png); plt.close(fig)

def cmd_inspect(a):
    data = collect(a.plan, a.unit)
    items = data["items"]
    clip = [float(v) for v in a.clip] if a.clip else None
    items = clip_items(items, clip)
    layers = {}
    agg = defaultdict(lambda: {"types": Counter(), "length_m": 0.0, "closed": 0, "bbox": None})
    for layer, block, t, pts, closed in items:
        d = agg[layer]
        d["types"][t] += 1
        d["length_m"] += sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        d["closed"] += int(closed)
        b = bbox_of(pts)
        d["bbox"] = b if d["bbox"] is None else (min(d["bbox"][0], b[0]), min(d["bbox"][1], b[1]),
                                                   max(d["bbox"][2], b[2]), max(d["bbox"][3], b[3]))
    for k, d in sorted(agg.items(), key=lambda kv: -kv[1]["length_m"]):
        layers[k] = {"types": dict(d["types"]), "length_m": round(d["length_m"], 1),
                     "closed": d["closed"], "bbox_m": [round(v, 2) for v in d["bbox"]]}
    zones = find_zones(items) if not clip else []
    os.makedirs(a.out, exist_ok=True)
    png = os.path.join(a.out, "apercu_plan.png")
    hl = set(a.layers.split(",")) if a.layers else None
    draw_plan(items, png, os.path.basename(a.plan), zones, hl)
    rep = {"unit_m": data["unit"], "unit_source": data["unit_src"], "layers": layers,
           "blocks": [{"name": n, "layer": l, "count": c} for (n, l), c in data["blocks"].most_common(60)],
           "zones": zones,
           "nord_candidats": data.get("north", [])[:20],
           "texts": [{"layer": l, "text": s[:60], "xy_m": [round(x, 2), round(y, 2)]}
                     for l, s, x, y in data["texts"]
                     if not clip or (clip[0] <= x <= clip[2] and clip[1] <= y <= clip[3])][:150],
           "preview": png}
    with open(os.path.join(a.out, "inspection.json"), "w") as f:
        json.dump(rep, f, indent=1, ensure_ascii=False)
    print(json.dumps(rep, indent=1, ensure_ascii=False)[:12000])

# ----------------------------------------------------------------- pdf -> dxf
def cmd_pdf2dxf(a):
    import pymupdf as fitz, ezdxf
    pdf = fitz.open(a.pdf)
    page = pdf[a.page - 1]
    H = page.rect.height
    k = 25.4 / 72.0 * a.scale  # points -> mm réels
    doc = ezdxf.new("R2013"); doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    def P(p): return (p.x * k, (H - p.y) * k)
    def lay(name):
        if name not in doc.layers: doc.layers.add(name)
        return name
    def hexcol(c): return "".join(f"{int(v*255):02X}" for v in c) if c else "NONE"
    n = 0
    for d in page.get_drawings():
        w = d.get("width") or 0
        stroke, fill = d.get("color"), d.get("fill")
        if stroke is not None:
            layer = lay(f"W{w * 25.4 / 72:.2f}mm_C{hexcol(stroke)}")
        else:
            layer = lay(f"FILL_C{hexcol(fill)}")
        for it in d["items"]:
            op = it[0]
            if op == "l":
                pts = [P(it[1]), P(it[2])]
            elif op == "c":
                p0, p1, p2, p3 = it[1:5]
                pts = []
                for i in range(9):
                    t = i / 8; mt = 1 - t
                    x = mt**3*p0.x + 3*mt*mt*t*p1.x + 3*mt*t*t*p2.x + t**3*p3.x
                    y = mt**3*p0.y + 3*mt*mt*t*p1.y + 3*mt*t*t*p2.y + t**3*p3.y
                    pts.append((x * k, (H - y) * k))
            elif op == "re":
                r = it[1]
                pts = [P(r.tl), P(r.tr), P(r.br), P(r.bl), P(r.tl)]
            elif op == "qu":
                q = it[1]
                pts = [P(q.ul), P(q.ur), P(q.lr), P(q.ll), P(q.ul)]
            else:
                continue
            msp.add_lwpolyline(pts, dxfattribs={"layer": layer}); n += 1
    for b in page.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            for sp in line["spans"]:
                if sp["text"].strip():
                    x, y = sp["bbox"][0], sp["bbox"][3]
                    msp.add_text(sp["text"], dxfattribs={"layer": lay("TEXTE_PDF"), "height": sp["size"] * k * 0.8,
                                                        "insert": (x * k, (H - y) * k)})
    out = a.out or os.path.splitext(a.pdf)[0] + ".dxf"
    doc.saveas(out)
    print(json.dumps({"dxf": out, "segments": n, "page_size_mm": [page.rect.width * 25.4 / 72, H * 25.4 / 72],
                      "scale": a.scale, "note": "calques = épaisseur de trait + couleur ; vérifier une cote connue"}))
    if n == 0:
        print("AUCUN VECTEUR : PDF scanné (image). Il faut le DXF/DWG ou un PDF exporté depuis le logiciel de DAO.")

# ----------------------------------------------------------------- build
def layer_match(layer, block, patterns_layers, patterns_blocks):
    if any(fnmatch.fnmatch(layer.upper(), p.upper()) for p in patterns_layers or []):
        return True
    if block and any(fnmatch.fnmatch(block.upper(), p.upper()) for p in patterns_blocks or []):
        return True
    return False

def lines_of(items):
    from shapely.geometry import LineString
    out = []
    for layer, block, t, pts, closed in items:
        seg = pts + [pts[0]] if closed and pts[0] != pts[-1] else pts
        if len(seg) >= 2:
            ls = LineString(seg)
            if ls.length > 1e-4:
                out.append(ls)
    return out

def as_polys(g):
    from shapely.geometry import Polygon, MultiPolygon
    if g is None or g.is_empty: return []
    if isinstance(g, Polygon): return [g]
    return [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon) and p.area > 1e-6] + \
           [q for p in getattr(g, "geoms", []) if isinstance(p, MultiPolygon) for q in p.geoms]

def analyse_level(items, lv, origin):
    import shapely
    from shapely.geometry import Polygon, LineString
    from shapely.ops import unary_union, polygonize
    from shapely import affinity
    maxt = lv.get("max_wall_thickness", 0.6)
    snap = lv.get("snap", 0.005)
    def shift(g): return affinity.translate(g, -origin[0], -origin[1])
    wall_items = [it for it in items if layer_match(it[0], it[1], lv.get("wall_layers"), lv.get("wall_blocks"))]
    op_cfgs = lv.get("openings", [])
    op_items = []
    for k, oc in enumerate(op_cfgs):
        op_items.append([it for it in items if layer_match(it[0], it[1], oc.get("layers"), oc.get("blocks"))])
    wl = [shift(g) for g in lines_of(wall_items)]
    ol = [[shift(g) for g in lines_of(its)] for its in op_items]
    arcs = [[shift(g) for g in lines_of([it for it in its if it[2] in ("ARC", "CIRCLE", "ELLIPSE")])] for its in op_items]
    warn = []
    if not wl:
        warn.append("aucune géométrie sur les calques murs")
    # zones d'ouverture : groupes connexes de chaque type
    zones = []
    for k, lines in enumerate(ol):
        if not lines: continue
        rad = lv.get("opening_cluster", 0.2)  # regroupe les traits d'une même baie (jusqu'à 2*rad d'écart)
        blob = unary_union([l.buffer(rad) for l in lines])
        for g in as_polys(blob):
            mine = [l for l in lines if l.intersects(g)]
            hull = unary_union(mine).convex_hull
            if hull.area < 0.01:
                hull = unary_union([l.buffer(0.03) for l in mine]).convex_hull
            if hull.area > 0.01:
                zones.append({"kind": k, "hull": hull, "has_arc": any(a.intersects(g) for a in arcs[k])})
    mode = lv.get("wall_mode", "auto")
    walls, openings, rooms, wall_pieces = None, defaultdict(list), [], []
    if mode in ("auto", "faces") and wl:
        merged = unary_union(wl + [l for ls in ol for l in ls])
        if snap: merged = shapely.set_precision(merged, snap)
        faces = [f for f in polygonize(merged) if f.area > 0.002]
        thin, fat = [], []
        for f in faces:
            (thin if f.buffer(-maxt / 2).is_empty else fat).append(f)
        # faces fermées par les SEULS traits de murs (trumeaux entre deux fenêtres proches) : toujours du mur
        mw = unary_union(wl)
        if snap: mw = shapely.set_precision(mw, snap)
        wonly = [g for g in polygonize(mw) if g.area > 0.002 and g.buffer(-maxt / 2).is_empty]
        from shapely.strtree import STRtree
        wtree = STRtree(wonly) if wonly else None
        def is_pier(f):
            if wtree is None: return False
            for j in wtree.query(f):
                g = wonly[j]
                if g.symmetric_difference(f).area < 0.08 * f.area: return True
            return False
        wall_faces = []
        for f in thin:
            pt = f.representative_point()
            hit = None
            for zi, z in enumerate(zones):
                if z["hull"].buffer(0.02).contains(pt):
                    hit = zi; break
            if hit is not None and is_pier(f): hit = None
            if hit is None: wall_faces.append(f)
            else: openings[hit].append(f)
        rooms = fat
        walls = unary_union(wall_faces) if wall_faces else None
        wall_pieces = wall_faces
        # une vraie baie relie deux bouts de mur : au-delà de ses deux extrémités (dans l'axe), on retombe sur du mur.
        # Les débattements de porte, marches d'escalier, etc. ne passent pas ce test et sont écartés.
        if walls is not None:
            from shapely.geometry import Point as _Pt
            for zi in list(openings):
                faces = openings[zi]
                support = unary_union([walls] + faces).buffer(0.015)
                keep = []
                for f in faces:
                    r_ = f.minimum_rotated_rectangle; cc = list(r_.exterior.coords)[:4]
                    e1 = (cc[1][0] - cc[0][0], cc[1][1] - cc[0][1]); e2 = (cc[2][0] - cc[1][0], cc[2][1] - cc[1][1])
                    l1, l2 = math.hypot(*e1), math.hypot(*e2)
                    ax_, L_ = (e1, l1) if l1 >= l2 else (e2, l2)
                    if L_ < 1e-6: continue
                    ux_, uy_ = ax_[0] / L_, ax_[1] / L_; c_ = r_.centroid; d_ = L_ / 2 + 0.08
                    T_ = min(l1, l2); vx_, vy_ = -uy_, ux_
                    def hit(sg):
                        return any(support.contains(_Pt(c_.x + sg * ux_ * d_ + vx_ * k * T_ / 4, c_.y + sg * uy_ * d_ + vy_ * k * T_ / 4))
                                   for k in (-1, 0, 1))
                    if hit(1) and hit(-1):
                        keep.append(f)
                del openings[zi]
                # une baie par morceau connexe (une fenêtre voisine d'un escalier dessiné sur le même calque reste une fenêtre)
                eps = max(0.002, (snap or 0) * 1.5)   # les faces sont sur la grille 'snap' : un tampon plus petit s'annule
                for k, comp in enumerate(as_polys(unary_union([f.buffer(eps) for f in keep]))):
                    openings[(zi, k)] = [f for f in keep if f.intersects(comp)]
            # baie sans face exploitable (porte dont le débattement découpe tout) : trou entre deux bouts de mur alignés
            used = {k[0] if isinstance(k, tuple) else k for k in openings}
            for zi, z in enumerate(zones):
                if zi in used: continue
                near = walls.intersection(z["hull"].buffer(0.35))
                if near.is_empty: continue
                eps = max(0.002, (snap or 0) * 1.5)
                gap = near.convex_hull.difference(walls.buffer(eps)).buffer(-0.01 - eps, join_style=2).buffer(0.01 + eps, join_style=2)
                gp = max(as_polys(gap), key=lambda g: g.area, default=None)
                if gp is None or gp.area < 0.05: continue
                rr = gp.minimum_rotated_rectangle; cc = list(rr.exterior.coords)[:4]
                ls_ = sorted([math.dist(cc[0], cc[1]), math.dist(cc[1], cc[2])])
                if ls_[0] <= maxt + 0.05 and 0.4 <= ls_[1] <= 4.0 and gp.area >= 0.85 * rr.area:
                    openings[(zi, "gap")] = [gp]
                    walls = walls.difference(gp.buffer(eps))
        # baies dessinées par-dessus un mur continu (pas de tableaux) : on découpe le mur avec l'emprise de la baie
        if walls is not None:
            used_ = {k[0] if isinstance(k, tuple) else k for k in openings}
            for zi, z in enumerate(zones):
                if zi in used_: continue
                cut = walls.intersection(z["hull"])
                if cut.area > 0.02:
                    openings[zi] = as_polys(cut)
                    walls = walls.difference(z["hull"])
        if walls is None or walls.area < 0.5:
            if mode == "faces": warn.append("peu ou pas de faces de murs fermées : essayer snap plus grand ou wall_mode=axis")
            else: walls = None
    if walls is None and wl:
        mode_used = "axis"
        t = lv.get("wall_thickness", 0.3)
        wp = unary_union([l.buffer(t / 2, cap_style=2, join_style=2) for l in wl])
        openings = defaultdict(list)
        for zi, z in enumerate(zones):
            inter = wp.intersection(z["hull"])
            if inter.area > 0.01:
                openings[zi] = as_polys(inter)
        walls = wp.difference(unary_union([z["hull"] for z in zones])) if zones else wp
    else:
        mode_used = "faces"
    cg = lv.get("close_gaps", 0.12)   # recolle les bouts de mur qui ne se touchent pas (mur creux en hachure, angles mal fermés)
    if walls is not None and cg > 0:
        ophull = unary_union([z["hull"] for z in zones]).buffer(0.02) if zones else None
        closed = walls.buffer(cg, join_style=2).buffer(-cg, join_style=2)
        if rooms: closed = closed.difference(unary_union(rooms).buffer(-0.01))
        if ophull is not None: closed = closed.difference(ophull)
        walls = unary_union([walls, closed])
    all_parts = [walls] + [unary_union(v) for v in openings.values()] + rooms
    fp = unary_union([g.buffer(0.002) for g in all_parts if g is not None and not g.is_empty])
    footprint = unary_union([Polygon(p.exterior) for p in as_polys(fp) if p.area > 1.0])
    # liste d'ouvertures
    ops = []
    for zkey, faces in openings.items():
        zi = zkey[0] if isinstance(zkey, tuple) else zkey
        reg = unary_union(faces)
        if reg.is_empty or reg.area < 0.01: continue
        rect = reg.minimum_rotated_rectangle
        c = list(rect.exterior.coords)[:4]
        e1 = (c[1][0] - c[0][0], c[1][1] - c[0][1]); e2 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
        l1, l2 = math.hypot(*e1), math.hypot(*e2)
        axis = e1 if l1 >= l2 else e2
        L, T = max(l1, l2), min(l1, l2)
        ux, uy = axis[0] / (L or 1), axis[1] / (L or 1)
        cen = rect.centroid
        ops.append({"kind": zones[zi]["kind"], "has_arc": zones[zi]["has_arc"], "region": reg, "center": (cen.x, cen.y),
                    "u": (ux, uy), "width": L, "depth": T})
    ops.sort(key=lambda o: (round(-o["center"][1], 0), o["center"][0]))
    for o in [o for o in ops if o["depth"] > maxt + 0.05]:
        warn.append(f"baie écartée près de {tuple(round(v,1) for v in o['center'])} ({o['depth']:.2f} m de profondeur) : "
                    "ce n'est pas un trou dans un mur (escalier, débattement…) ; vérifier analyse_plans.png")
        ops.remove(o)
    counters = Counter()
    for o in ops:
        pref = op_cfgs[o["kind"]].get("prefix", "O%d" % o["kind"])
        counters[pref] += 1
        o["id"] = f"{lv.get('name','N')}-{pref}{counters[pref]}"
    # murs intérieurs : morceaux de mur qui ne touchent pas le contour extérieur
    interior = None
    if wall_pieces and not footprint.is_empty and lv.get("interior_white", True):
        edge = footprint.boundary.buffer(0.03)
        inn = [f for f in wall_pieces if not f.intersects(edge)]
        if inn: interior = unary_union(inn).intersection(walls) if walls is not None else None
    return {"walls": walls, "ops": ops, "rooms": rooms, "footprint": footprint, "mode": mode_used,
            "warnings": warn, "zones": zones, "interior": interior}

def zone_geom(spec):
    """Polygone d'une zone : 'polygon' [[x,y],...] ou 'region' [x0,y0,x1,y1] (coordonnées maquette, m)."""
    from shapely.geometry import Polygon, box
    if spec.get("polygon"): return Polygon(spec["polygon"]).buffer(0)
    if spec.get("region"): return box(*spec["region"])
    return None

def extrude(poly_or_multi, z0, z1):
    import trimesh
    res = []
    if z1 - z0 < 1e-4: return res
    for p in as_polys(poly_or_multi):
        p = p.buffer(0)
        for q in as_polys(p):
            if q.area < 1e-5: continue
            try:
                m = trimesh.creation.extrude_polygon(q, z1 - z0)
                m.apply_translation((0, 0, z0)); res.append(m)
            except Exception:
                pass
    return res

def profile_mesh(poly, depth, center, u, off=0.0):
    """Extrude un profil (s le long de u, z vertical) sur 'depth' perpendiculairement au mur, centré à 'off' de l'axe."""
    import trimesh, numpy as np
    out = []
    for q in as_polys(poly.buffer(0)):
        if q.area < 1e-6: continue
        try:
            m = trimesh.creation.extrude_polygon(q, depth)
        except Exception:
            continue
        ux, uy = u; vx, vy = -uy, ux
        M = np.eye(4)
        M[:3, 0] = (ux, uy, 0); M[:3, 1] = (0, 0, 1); M[:3, 2] = (vx, vy, 0)
        M[:3, 3] = (center[0] + vx * (off - depth / 2), center[1] + vy * (off - depth / 2), 0)
        m.apply_transform(M)
        if m.volume < 0: m.invert()   # trimesh corrige déjà les miroirs ; garde-fou seulement
        out.append(m)
    return out

def exterior_sign(footprint, center, u):
    """+1 si l'extérieur est du côté +v du mur (v = u tourné de 90°), -1 du côté -v, 0 si baie intérieure."""
    from shapely.geometry import Point
    vx, vy = -u[1], u[0]
    a = footprint.contains(Point(center[0] + vx * 0.6, center[1] + vy * 0.6))
    b = footprint.contains(Point(center[0] - vx * 0.6, center[1] - vy * 0.6))
    if a and not b: return -1
    if b and not a: return 1
    return 0

def zone_value(zones, pt, key, default):
    from shapely.geometry import Point
    for z in zones:
        g = z.get("_geom")
        if g is not None and key in z and g.contains(Point(*pt)):
            return z[key]
    return default

FACADE_DIR = {"avant": (0, -1), "arriere": (0, 1), "gauche": (-1, 0), "droite": (1, 0)}

def level_marks(items, texts, clip):
    """Cotes de niveau d'une façade (« +/- 2.60 », « 0.00 ») : valeur lue et altitude de la pointe du triangle sous le texte."""
    import re
    x0, y0, x1, y1 = clip; out = []
    small = [it for it in items if it[2] != "HATCH"]
    for l, t, tx, ty in texts:
        if not (x0 <= tx <= x1 and y0 <= ty <= y1): continue
        m = re.fullmatch(r"\s*(?:\+/-|±|\+|-)?\s*(\d{1,2}[.,]\d{2})\s*(?:m)?\s*", t)
        if not m: continue
        # le triangle de cote : petite forme entièrement sous le texte ; sa pointe est son point le plus bas
        tri = []
        for it in small:
            b = bbox_of(it[3])
            if b[2] - b[0] < 0.45 and b[3] - b[1] < 0.35 and tx - 0.5 <= b[0] and b[2] <= tx + 0.9 and ty - 0.5 <= b[1] and b[3] <= ty + 0.02:
                tri.append(b[1])
        tip = min(tri, default=None)
        out.append({"value": float(m.group(1).replace(",", ".")), "text": t.strip(), "y": tip if tip is not None else ty - 0.12, "tip": tip is not None})
    return out

def read_facades(cfg, lv, an, origin, items_all, texts):
    """Lit sur les façades du DXF l'allège et le linteau de chaque baie extérieure du plan.
    Recale la façade sur le plan (décalage qui superpose le plus de bords de baies aux montants dessinés), prend le niveau 0,00
    (cote de niveau, sinon pied des montants de porte) et mesure les montants verticaux au droit de chaque bord de baie.
    Résultat dans o["facade"] (valeurs par défaut, sous les overrides) et dans le rapport."""
    import numpy as np
    from collections import Counter
    fp = an["footprint"]; recs = []; levels_read = []
    sheets = [sh for sh in cfg.get("sheets", []) if sh.get("view") in FACADE_DIR and sh.get("clip") and sh.get("read", True)]
    done_views = set()
    for k, sh in enumerate(cfg.get("sheets", [])):
        if sh not in sheets or sh["view"] in done_views: continue
        v = sh["view"]; dx, dy = FACADE_DIR[v]
        side = []
        for o in an["ops"]:
            es = exterior_sign(fp, o["center"], o["u"])
            if es == 0: continue
            nx, ny = -o["u"][1] * es, o["u"][0] * es            # normale sortante (es = +1 : l'extérieur est du côté +v)
            if nx * dx + ny * dy > 0.9: side.append(o)
        if not side: continue
        # abscisse de façade : à droite de l'observateur qui regarde la façade
        rx, ry = -dy, dx
        def fx(x, y): return (x + origin[0]) * rx + (y + origin[1]) * ry
        its = clip_items(items_all, sh["clip"])
        H, V = [], []
        for it in its:
            for a, b in zip(it[3], it[3][1:]):
                if abs(a[1] - b[1]) < 0.005 and abs(a[0] - b[0]) > 0.02: H.append((min(a[0], b[0]), max(a[0], b[0]), a[1]))
                elif abs(a[0] - b[0]) < 0.005 and abs(a[1] - b[1]) > 0.02: V.append((a[0], min(a[1], b[1]), max(a[1], b[1])))
        if not V or not H: continue
        span = sh["clip"][2] - sh["clip"][0]
        longH = [h for h in H if h[1] - h[0] > 0.5 * span]
        g = min(h[2] for h in (longH or H))
        marks = level_marks(its, texts, sh["clip"])
        zero = [m_ for m_ in marks if m_["value"] == 0.0 and m_["tip"]]
        jamb = Counter(round(s_[1], 2) for s_ in V if s_[2] - s_[1] > 1.6 and g - 0.02 <= s_[1] <= g + 0.35)
        # niveau 0,00 : médiane de (pointe − valeur) sur toutes les cotes, plus sûr qu'une seule cote mal posée
        offs = sorted(m_["y"] - m_["value"] for m_ in marks if m_["tip"])
        z0 = offs[len(offs) // 2] if len(offs) >= 2 else (zero[0]["y"] if zero else (jamb.most_common(1)[0][0] if jamb else g))
        xs = sorted({round(s_[0], 3) for s_ in V if s_[2] - s_[1] > 0.3 and s_[1] > z0 - 0.3})
        xa = np.array(xs)
        # baie de façade = paire de montants symétriques autour du centre de la baie du plan, un peu plus étroite que la baie du plan
        # (le plan donne la baie avec ses battées, la façade le tableau) : W − 0,25 … W + 0,05
        def pairs(o):
            W = o["width"]; out = []
            for i_, xl in enumerate(xs):
                d = xa[i_ + 1:] - xl
                for j_ in np.nonzero((d >= W - 0.25) & (d <= W + 0.05))[0]:
                    out.append((xl, xs[i_ + 1 + j_]))
            return out
        P_ = {o["id"]: pairs(o) for o in side}
        def score(shift):
            n_ = 0
            for o in side:
                c = fx(*o["center"]) + shift
                n_ += any(abs((l_ + r_) / 2 - c) < 0.04 for l_, r_ in P_[o["id"]])
            return n_
        shifts = {round((l_ + r_) / 2 - fx(*o["center"]), 2) for o in side for l_, r_ in P_[o["id"]]}
        if not shifts: continue
        best = max(shifts, key=lambda sh_: (score(sh_), -abs(sh_ - np.median(list(shifts))))); sc = score(best)
        rate = sc / len(side)
        if os.environ.get("PLAN3D_DEBUG"): print("façade", v, "décalage", best, sc, len(side))
        lv_rec = {"sheet": k, "name": sh.get("name"), "view": v, "match": round(rate, 2), "floor_y": round(z0, 3),
                  "levels": [{"text": m_["text"], "value": m_["value"], "measured": round(m_["y"] - z0, 2)} for m_ in marks if m_["tip"]]}
        levels_read.append(lv_rec)
        if rate < 0.5:
            an["warnings"].append(f"façade {sh.get('name')} : recalage incertain sur le plan ({sc}/{len(side)} baies retrouvées), allèges et linteaux non lus")
            continue
        done_views.add(v)
        arcs = [it for it in its if it[2] == "ARC"]
        for o in side:
            c = fx(*o["center"]) + best
            cand = [(l_, r_) for l_, r_ in P_[o["id"]] if abs((l_ + r_) / 2 - c) < 0.04]
            if not cand:
                recs.append({"id": o["id"], "view": v, "found": False}); continue
            L, R = max(cand, key=lambda p_: p_[1] - p_[0])
            def near(x): return sorted([s_ for s_ in V if abs(s_[0] - x) < 0.005 and s_[2] - s_[1] > 0.3 and s_[1] > z0 - 0.05], key=lambda s_: -(s_[2] - s_[1]))
            nl, nr = near(L), near(R)
            if not nl or not nr:
                recs.append({"id": o["id"], "view": v, "found": False}); continue
            el = lv.get("elevation", 0.0)
            yb = min(nl[0][1], nr[0][1]); yt = max(nl[0][2], nr[0][2])
            # un montant peut filer jusqu'à la baie du dessus : le linteau est le premier trait horizontal qui traverse toute la baie
            cross = [h for h in H if h[0] <= L + 0.01 and h[1] >= R - 0.01 and yb + 0.4 < h[2] < yt - 0.05]
            if cross and yt - yb > 2.9: yt = min(h[2] for h in cross)
            bot = round(yb - z0 - el, 2); top = round(yt - z0 - el, 2)
            # un arc dessiné juste au-dessus, centré sur la baie → baie cintrée
            arch = any(abs((min(p[0] for p in a_[3]) + max(p[0] for p in a_[3])) / 2 - (L + R) / 2) < 0.1
                       and min(p[1] for p in a_[3]) >= z0 + el + top - 0.1 and max(p[0] for p in a_[3]) - min(p[0] for p in a_[3]) > 0.6 * (R - L)
                       for a_ in arcs)
            f = {"sill": max(0.0, bot), "head": top}
            if bot < 0.08: f["sill"] = 0.0
            if arch: f["arch"] = True
            o["facade"] = f
            recs.append({"id": o["id"], "view": v, "found": True, "at": "@%.2f,%.2f" % o["center"], **f})
    return {"facades": levels_read, "openings": recs}

def override_for(o, overrides):
    """Réglages d'une baie : par identifiant (« RDC-F3 ») ou par position (« @12.85,2.29 », baie la plus proche à moins de 0,6 m)."""
    if o["id"] in overrides: return overrides[o["id"]]
    best, bd = None, 0.6
    for k, v in overrides.items():
        if k.startswith("@"):
            try: x, y = [float(t) for t in k[1:].split(",")]
            except ValueError: continue
            d = math.dist((x, y), o["center"])
            if d < bd: best, bd = v, d
    return best or {}

def build_openings(lv, an, z0, H, overrides, add, zones=()):
    """Allège, linteau (béton ou briques en soldat), arc, châssis à vantaux, vitrage, porte, poignée, seuil."""
    from shapely.geometry import box, Point, LineString
    from shapely.ops import unary_union
    cfgs = lv.get("openings", [])
    for o in an["ops"]:
        oc = dict(cfgs[o["kind"]]); oc.update(o.get("facade", {})); oc.update(override_for(o, overrides))
        cx, cy = o["center"]; u = o["u"]; W = o["width"]; T = o["depth"]
        Ht = zone_value(zones, (cx, cy), "wall_height", H)
        wmat = zone_value(zones, (cx, cy), "wall_material", lv.get("wall_material", "Murs"))
        fmat = oc.get("frame_material") or zone_value(zones, (cx, cy), "frame_material", "Menuiseries")
        dmat = oc.get("door_material") or zone_value(zones, (cx, cy), "door_material", "Portes")
        if oc.get("ignore"): add(wmat, extrude(o["region"], z0, z0 + Ht)); continue
        fill = oc.get("fill", "glass")
        ov = dict(o.get("facade", {})); ov.update(override_for(o, overrides))
        if fill == "auto":
            fill = "door" if o.get("has_arc") else "glass"
        if fill == "door" and cfgs[o["kind"]].get("fill") != "door":
            # porte (reconnue à son arc ou imposée) dans un groupe réglé pour des fenêtres : hauteurs de porte sauf réglage explicite
            oc["sill"] = ov.get("sill", oc.get("door_sill", 0.0)); oc["head"] = ov.get("head", oc.get("door_head", 2.15))
        sill = oc.get("sill", 0.0 if fill == "door" else 0.9)
        head = min(oc.get("head", 2.15), Ht)
        o["sill"], o["head"], o["fill"] = sill, head, fill
        es = exterior_sign(an["footprint"], (cx, cy), u)
        if es == 0 and an.get("interior") is not None and not o.get("extra"):
            wmat = "Enduit_interieur"; oc.setdefault("lintel", "none")
        Hcap = oc.get("wall_top", Ht)       # hauteur réelle du mur à cet endroit (mur qui monte sous le toit)
        arch = oc.get("arch", False) and head + W / 2 + 0.27 <= Hcap
        if oc.get("arch") and not arch:
            an["warnings"].append(f"{o['id']} : arc impossible sous {Hcap:.2f} m (linteau + demi-largeur + 0,27 m) : baisser 'head' ou donner 'wall_top'")
        if arch and head + W / 2 + 0.25 > Ht - z0 + z0:   # l'arc dépasse le haut du niveau : on le découpera dans le mur sous toit
            from shapely.geometry import Point as _Pt
            PENDING_CUTS.append(profile_mesh(unary_union([box(-W / 2 - 0.01, z0 + head - 0.01, W / 2 + 0.01, z0 + head + 0.01),
                                                         _Pt(0, z0 + head).buffer(W / 2 + 0.25, 48)]).intersection(
                                                         box(-W, z0 + head, W, z0 + head + W)), T + 0.3, (cx, cy), u)[0])
        lintel = oc.get("lintel", lv.get("lintel", "soldiers" if MATERIALS.get(wmat, {}).get("texture") == "brick" else "none"))
        if o.get("extra"):
            es = o.get("es", es); arch = False
            if lintel == "soldiers" and es != 0:
                hl = 0.215
                add("Joint_mortier", profile_mesh(box(-W / 2 - 0.015, z0 + head, W / 2 + 0.015, z0 + head + hl), T + 0.01, (cx, cy), u))
                nb = max(1, round((W + 0.03) / 0.075)); p = (W + 0.03) / nb
                for i in range(nb):
                    s0 = -W / 2 - 0.015 + i * p
                    add(f"{wmat}_var{(i * 7 + 3) % 4 + 1}",
                        profile_mesh(box(s0 + 0.005, z0 + head + 0.005, s0 + p - 0.005, z0 + head + hl - 0.003), T + 0.03, (cx, cy), u))
            lintel = "done"
        else:
            add(wmat, extrude(o["region"], z0, z0 + sill))
        # --- au-dessus de la baie
        if lintel == "done":
            pass
        elif arch:
            r = W / 2
            upper = box(-W / 2, z0 + head, W / 2, z0 + max(Ht, head + 0.01)).difference(Point(0, z0 + head).buffer(r + 0.25, 48))
            add(wmat, profile_mesh(upper, T, (cx, cy), u))
            rin, rout, n = r - 0.015, r + 0.25, 36
            for i in range(n):
                a0 = math.pi * i / n + 0.004 / rin; a1 = math.pi * (i + 1) / n - 0.004 / rin
                pts = [(rin * math.cos(t), z0 + head + rin * math.sin(t)) for t in [a0 + (a1 - a0) * k / 3 for k in range(4)]] + \
                      [(rout * math.cos(t), z0 + head + rout * math.sin(t)) for t in [a1 - (a1 - a0) * k / 3 for k in range(4)]]
                from shapely.geometry import Polygon as _P
                add(f"{wmat}_var{i % 4 + 1}", profile_mesh(_P(pts), T + 0.03, (cx, cy), u))
        elif lintel == "soldiers" and es != 0:
            hl = 0.215
            add(wmat, extrude(o["region"], z0 + head + hl, z0 + Ht))
            add("Joint_mortier", profile_mesh(box(-W / 2 - 0.015, z0 + head, W / 2 + 0.015, z0 + head + hl), T + 0.01, (cx, cy), u))
            nb = max(1, round((W + 0.03) / 0.075)); p = (W + 0.03) / nb
            for i in range(nb):
                s0 = -W / 2 - 0.015 + i * p
                add(f"{wmat}_var{(i * 7 + 3) % 4 + 1}",
                    profile_mesh(box(s0 + 0.005, z0 + head + 0.005, s0 + p - 0.005, z0 + head + hl - 0.003), T + 0.03, (cx, cy), u))
        elif lintel == "concrete" and es != 0:
            add(wmat, extrude(o["region"], z0 + head + 0.2, z0 + Ht))
            add("Seuils", profile_mesh(box(-W / 2 - 0.1, z0 + head, W / 2 + 0.1, z0 + head + 0.2), T, (cx, cy), u))
        else:
            add(wmat, extrude(o["region"], z0 + head, z0 + Ht))
        if fill == "none":
            continue
        # --- châssis
        fw = oc.get("frame", 0.06); fd = 0.09
        off = oc.get("setback", -es * 0.03)        # légèrement vers l'intérieur
        zb, zt = z0 + sill, z0 + head
        if arch:
            outer = unary_union([box(-W / 2, zb, W / 2, zt), Point(0, zt).buffer(W / 2, 48).intersection(box(-W, zt, W, zt + W))])
        else:
            outer = box(-W / 2, zb, W / 2, zt)
        if arch:
            inner = outer.buffer(-fw, join_style=1)
            if fill == "door" or sill == 0: inner = inner.union(box(-W / 2 + fw, zb, W / 2 - fw, zb + fw + 0.01))
        elif fill != "door" or sill > 0:
            inner = outer.buffer(-fw, join_style=2)
        else:
            inner = box(-W / 2 + fw, zb, W / 2 - fw, zt - fw)
        rings, glass, frost, panels, handles = [outer.difference(inner)], [], [], [], []
        flats, pulls = [], []
        ib = inner.bounds; top_leaf = min(ib[3], zt - fw) if arch else ib[3]
        if arch:
            fan = inner.intersection(box(-W, zt + 0.025, W, zt + W))
            bars = unary_union([LineString([(0, zt), (3 * math.cos(math.radians(a)), zt + 3 * math.sin(math.radians(a)))]).buffer(0.0125, cap_style=2)
                                for a in [22.5 * i for i in range(1, 8)]]).intersection(fan)
            rings += [box(ib[0], zt - 0.025, ib[2], zt + 0.025), bars]; glass.append(fan.difference(bars))
            top_leaf = zt - 0.025
        tr = oc.get("transom", 0)
        if tr and not arch:
            rings.append(box(ib[0], top_leaf - tr - 0.025, ib[2], top_leaf - tr + 0.025))
            glass.append(box(ib[0] + 0.04, top_leaf - tr + 0.065, ib[2] - 0.04, top_leaf - 0.04))
            top_leaf = top_leaf - tr - 0.025
        wi = ib[2] - ib[0]
        # composition : g = vitrage fixe, f = dépoli, p = porte pleine (lames), e = porte pleine lisse à tirant intégré,
        # d = porte vitrée ; largeurs relatives optionnelles
        lay = oc.get("layout")
        if lay:
            items_ = [(x.split(":")[0], float(x.split(":")[1]) if ":" in x else 1.0) for x in lay.split()]
        else:
            n = oc.get("leaves") or ((1 if wi < 1.3 else 2) if fill == "door" else (1 if wi < 1.1 else (2 if wi < 2.1 else 3)))
            kd = ("d" if oc.get("glazed_door") else "p") if fill == "door" else ("f" if fill == "frosted" else "g")
            items_ = [(kd, 1.0)] * n
        tot = sum(w_ for _, w_ in items_); xa = ib[0]
        doors_ = [i for i, (k_, _) in enumerate(items_) if k_ in ("p", "d", "e")]
        for k, (kd, w_) in enumerate(items_):
            xb = xa + wi * w_ / tot
            lf = box(xa, ib[1], xb, top_leaf)
            rings.append(lf.difference(lf.buffer(-0.04, join_style=2)))
            inn = lf.buffer(-0.04, join_style=2)
            if kd == "p":
                ny = max(2, round((inn.bounds[3] - inn.bounds[1]) / 0.22)); hh = (inn.bounds[3] - inn.bounds[1]) / ny
                panels.append(unary_union([box(inn.bounds[0], inn.bounds[1] + j * hh + 0.006, inn.bounds[2], inn.bounds[1] + (j + 1) * hh - 0.006) for j in range(ny)]))
            elif kd == "e":   # panneau lisse + rainure verticale noire côté serrure (tirant intégré), serrure inox
                flats.append(inn)
                ib2 = inn.bounds; right_ = (k == doors_[-1] and len(doors_) > 1) is False
                if oc.get("lock_side") in ("left", "right"): right_ = oc["lock_side"] == "right"
                gx = ib2[2] - 0.17 if right_ else ib2[0] + 0.07
                pulls.append(box(gx, ib2[1] + 0.12, gx + 0.10, ib2[3] - 0.12))
                lx = gx - 0.035 if right_ else gx + 0.115
                handles.append(box(lx, zb + 1.02, lx + 0.02, zb + 1.10))
            elif kd == "f":
                frost.append(inn)
            else:
                glass.append(inn)
            if kd in ("p", "d"):   # poignée côté du vantail voisin (ou côté droit si porte seule)
                right = (k == doors_[-1] and len(doors_) > 1) is False
                hx = xb - 0.11 if right else xa + 0.08
                if len(doors_) == 1 or k == doors_[0]:
                    handles.append(box(hx, zb + 0.95, hx + 0.03, zb + 1.75 if oc.get("bar_handle", True) else zb + 1.1))
            xa = xb
        add(fmat, profile_mesh(unary_union(rings), fd, (cx, cy), u, off))
        for g in glass: add("Vitrage", profile_mesh(g, 0.012, (cx, cy), u, off))
        for g in frost: add("Vitrage_depoli", profile_mesh(g, 0.012, (cx, cy), u, off))
        for g in panels:
            add(dmat, profile_mesh(g, 0.05, (cx, cy), u, off))
            add(dmat, profile_mesh(g.envelope, 0.04, (cx, cy), u, off))
        for g in flats: add(dmat, profile_mesh(g, 0.06, (cx, cy), u, off))
        for g in pulls: add("Tirant_noir", profile_mesh(g, 0.064, (cx, cy), u, off))
        for g in handles: add("Poignees", profile_mesh(g, 0.10, (cx, cy), u, off))
        # --- seuil / appui
        if es != 0 and oc.get("sill_stone", True):
            # seuil de porte : du châssis au nu extérieur + 3 cm de débord, 2 cm au-dessus du sol
            # appui de fenêtre : 5 cm d'épaisseur, 4 cm de débord, légère pente vers l'extérieur
            dep = T / 2 - off * es + oc.get("sill_projection", 0.03 if (fill == "door" or sill == 0) else 0.04)
            mid = es * (T / 2 + oc.get("sill_projection", 0.03 if (fill == "door" or sill == 0) else 0.04) - dep / 2)
            if fill == "door" or sill == 0:
                add("Seuils", profile_mesh(box(-W / 2 - 0.02, z0 - 0.02, W / 2 + 0.02, z0 + 0.02), dep, (cx, cy), u, mid))
            else:
                add("Seuils", profile_mesh(box(-W / 2 - 0.03, zb - 0.05, W / 2 + 0.03, zb + 0.005), dep, (cx, cy), u, mid))

def hull_mesh(points):
    import trimesh
    return [trimesh.convex.convex_hull(points)]

def seg_box(p0, p1, out, z0, z1, thick, extend=0.0):
    """Planche verticale le long du segment p0-p1 (2D), décalée vers l'extérieur 'out'."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]; L = math.hypot(dx, dy) or 1
    ux, uy = dx / L, dy / L
    a = (p0[0] - ux * extend, p0[1] - uy * extend); b = (p1[0] + ux * extend, p1[1] + uy * extend)
    pts = []
    for p in (a, b):
        for k in (0, thick):
            for z in (z0, z1):
                pts.append((p[0] + out[0] * k, p[1] + out[1] * k, z))
    return hull_mesh(pts)

def gutter(p0, p1, out, ztop, add, mats, r=0.075, downspouts=True, ground=0.0, back=0.0):
    """Gouttière demi-ronde devant le bandeau + descentes d'eau pluviale aux extrémités."""
    import trimesh, numpy as np
    from shapely.geometry import Point, box
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]; L = math.hypot(dx, dy)
    if L < 0.2: return
    ux, uy = dx / L, dy / L
    ring = Point(0, 0).buffer(r, 24).difference(Point(0, 0).buffer(r - 0.007, 24)).intersection(box(-r, -r, r, 0.0))
    m = trimesh.creation.extrude_polygon(ring, L)
    X = np.array([out[0], out[1], 0.0]); Y = np.array([0, 0, 1.0]); Z = np.array([ux, uy, 0.0])
    c = (p0[0] + out[0] * r, p0[1] + out[1] * r, ztop)
    M = np.eye(4); M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = X, Y, Z, c
    m.apply_transform(M)
    if m.volume < 0: m.invert()
    add(mats["zinc"], [m])
    if downspouts and ztop - ground > 0.5:
        # 'back' = distance entre le bord de la gouttière et la façade : la descente revient contre le mur
        inset = back + 0.25                                # en retrait de l'angle du bâtiment
        ends = [inset, L - inset] if L > 2 * inset + 0.5 else ([L / 2] if L > 0.6 else [])
        for t in ends[:2]:
            gx, gy = p0[0] + ux * t + out[0] * r, p0[1] + uy * t + out[1] * r      # sous la gouttière
            wx, wy = p0[0] + ux * t - out[0] * (back - 0.06), p0[1] + uy * t - out[1] * (back - 0.06)  # contre le mur
            zb = ztop - r - 0.04
            def pipe(a, b_):
                seg = np.array(b_) - np.array(a); h = float(np.linalg.norm(seg))
                if h < 1e-3: return
                cyl = trimesh.creation.cylinder(radius=0.04, height=h, sections=16)
                cyl.apply_transform(trimesh.geometry.align_vectors([0, 0, 1], seg / h))
                cyl.apply_translation((np.array(a) + np.array(b_)) / 2); add(mats["zinc"], [cyl])
            zk = zb - 0.10 - 0.6 * (back + r)                 # coude (col de cygne)
            pipe((gx, gy, zb + 0.02), (gx, gy, zb - 0.10))
            pipe((gx, gy, zb - 0.10), (wx, wy, zk))
            pipe((wx, wy, zk), (wx, wy, ground + 0.05))
            for zc in (zk - 0.4, (zk + ground) / 2, ground + 0.4):   # colliers
                ring_ = trimesh.creation.cylinder(radius=0.048, height=0.025, sections=16)
                ring_.apply_translation((wx, wy, zc)); add(mats["zinc"], [ring_])

def build_roof(rf, footprint, T, add, mats=None, ground=0.0):
    from shapely.geometry import box
    mats = dict(mats or {"wall": "Murs", "roof": "Toiture", "trim": "Rives", "zinc": "Zinc"})
    mats.setdefault("flat", "Toit_plat"); mats.setdefault("cap", "Couvre_mur")
    if rf.get("wall_material"): mats["wall"] = rf["wall_material"]
    if rf.get("roof_material"): mats["roof"] = mats["flat"] = rf["roof_material"]
    typ = rf.get("type", "flat")
    region = footprint
    zg = zone_geom(rf)
    if zg is not None:
        region = footprint.intersection(zg) if not rf.get("exact") else zg
    from shapely.ops import unary_union as _uu
    region = _uu([p for p in as_polys(region) if not p.buffer(-0.15).is_empty])   # écarte les éclats de découpe
    cl = rf.get("close", 0.08)   # bouche les encoches et fentes < 2×cl (murs creux, hachure qui ne touche pas le mur)
    if cl > 0: region = region.buffer(cl, join_style=2).buffer(-cl, join_style=2)
    if region.is_empty: return "région de toiture vide"
    T = rf.get("base", T)
    t = rf.get("thickness", 0.25)
    trims = rf.get("trims", True)
    hb = rf.get("bargeboard_height", 0.22); tb = rf.get("bargeboard_thickness", 0.03)
    hf = rf.get("fascia_height", 0.18); tf = rf.get("fascia_thickness", 0.025)
    if typ == "flat":
        pa = rf.get("parapet", 0.4); pt = rf.get("parapet_thickness", 0.2)
        add(mats["flat"], extrude(region.buffer(-pt * 0.5, join_style=2) if pa > 0 else region, T, T + t))
        if pa > 0:
            add(mats["wall"], extrude(region.difference(region.buffer(-pt, join_style=2)), rf.get("parapet_from", T + t), T + t + pa))
            if trims:
                cap = region.buffer(0.03, join_style=2).difference(region.buffer(-pt - 0.03, join_style=2))
                add(mats["cap"], extrude(cap, T + t + pa, T + t + pa + 0.06))
        return None
    rect = region.minimum_rotated_rectangle
    c = list(rect.exterior.coords)[:4]
    e1 = (c[1][0] - c[0][0], c[1][1] - c[0][1]); e2 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
    l1, l2 = math.hypot(*e1), math.hypot(*e2)
    long_is_e1 = l1 >= l2
    if rf.get("ridge_axis", "long") == "short": long_is_e1 = not long_is_e1
    ax = e1 if long_is_e1 else e2
    a = (l1 if long_is_e1 else l2) / 2; b = (l2 if long_is_e1 else l1) / 2
    ux, uy = ax[0] / (2 * a), ax[1] / (2 * a); vx, vy = -uy, ux
    if vy < -1e-9 or (abs(vy) <= 1e-9 and vx < 0):   # v vers +y (ou +x) : eaves = [côté y min, côté y max]
        vx, vy, ux, uy = -vx, -vy, -ux, -uy
    cx, cy = rect.centroid.x, rect.centroid.y
    if rf.get("flip"): vx, vy = -vx, -vy
    o = rf.get("overhang", 0.3); og = rf.get("gable_overhang", min(o, 0.15))
    eaves = rf.get("eaves")          # égouts de hauteurs différentes [côté -v, côté +v] (pignon uniquement)
    if eaves and typ == "gable" and "ridge_height" in rf and "pitch" not in rf:
        tp = (2 * rf["ridge_height"] - eaves[0] - eaves[1]) / (2 * b)
    elif "ridge_height" in rf and not eaves:
        tp = (rf["ridge_height"] - T) / (2 * b if typ == "shed" else b)
    else:
        tp = math.tan(math.radians(rf.get("pitch", 35)))
    def W(u, v, z=None):
        p = (cx + ux * u + vx * v, cy + uy * u + vy * v)
        return p if z is None else (p[0], p[1], z)
    def D(du, dv): return (ux * du + vx * dv, uy * du + vy * dv)
    def panel(top):
        return hull_mesh([W(*p) for p in top] + [W(p[0], p[1], p[2] - t) for p in top])
    def rake(u, v0, z0, v1, z1, s):
        """planche de rive sur un bord rampant (pignon), s = sens extérieur selon u"""
        pts = []
        for v, z in ((v0, z0), (v1, z1)):
            for k in (0, tb):
                for dz in (0.03, -hb):
                    pts.append(W(u + s * k, v, z + dz))
        add(mats["trim"], hull_mesh(pts))
    def eave(u0, v0, u1, v1, out, z, gut=True, spouts=True):
        """bandeau (plaque derrière la gouttière) + gouttière le long d'un égout"""
        p0, p1 = W(u0, v0), W(u1, v1)
        add(mats["trim"], seg_box(p0, p1, out, z - hf, z + 0.01, tf))
        if gut:
            off = (p0[0] + out[0] * tf, p0[1] + out[1] * tf), (p1[0] + out[0] * tf, p1[1] + out[1] * tf)
            gutter(off[0], off[1], out, z - 0.04, add, mats, downspouts=spouts and rf.get("downspouts", True), ground=ground, back=o + tf)
    gut = rf.get("gutters", True)
    if rf.get("fit", "footprint") == "footprint" and typ in ("gable", "hip", "shed"):
        return roof_on_footprint(rf, typ, region, T, t, tp, eaves, (cx, cy), (ux, uy), (vx, vy), a, b, o,
                                 mats, add, trims, gut, ground, rake_dims=(tb, hb), fascia_dims=(tf, hf),
                                 walls_region=rf.get("_walls_region"))
    if typ == "gable":
        e1, e2 = eaves if eaves else (T, T)
        off = (e2 - e1) / (2 * tp)                    # faîtage décalé si les égouts diffèrent
        zr = (e1 + e2) / 2 + b * tp
        A = a + og; B = b + o
        ze = {-1: e1 - o * tp, 1: e2 - o * tp}
        add(mats["roof"], panel([(-A, -B, ze[-1]), (A, -B, ze[-1]), (A, off, zr), (-A, off, zr)]))
        add(mats["roof"], panel([(-A, off, zr), (A, off, zr), (A, B, ze[1]), (-A, B, ze[1])]))
        add(mats["wall"], hull_mesh([W(su * a, sv * b, T) for su in (1, -1) for sv in (1, -1)] +
                                    [W(su * a, -b, max(T, e1 - t)) for su in (1, -1)] + [W(su * a, b, max(T, e2 - t)) for su in (1, -1)] +
                                    [W(su * a, off, zr - t) for su in (1, -1)]))
        if trims:
            for su in (1, -1):
                for sv in (1, -1):
                    rake(su * A, sv * B, ze[sv], off, zr, su)
            for sv in (1, -1):
                eave(-A - tb, sv * B, A + tb, sv * B, D(0, sv), ze[sv], gut)
            add(mats["roof"], hull_mesh([W(su * (A + tb), off, zr + dz) for su in (1, -1) for dz in (0.0, 0.07)] +
                                        [W(su * (A + tb), off + sv * 0.13, zr - 0.06) for su in (1, -1) for sv in (1, -1)]))
    elif typ == "hip":
        zr = T + b * tp; ze = T - o * tp; A, B = a + o, b + o; r = max(a - b, 0)
        for s in (1, -1):
            add(mats["roof"], panel([(-A, s * B, ze), (A, s * B, ze), (r, 0, zr), (-r, 0, zr)]))
            add(mats["roof"], panel([(s * A, -B, ze), (s * A, B, ze), (s * r, 0, zr)]))
        add(mats["wall"], hull_mesh([W(su * a, sv * b, T) for su in (1, -1) for sv in (1, -1)] +
                                    [W(su * r, 0, zr - t) for su in (1, -1)]))
        if trims:
            for s in (1, -1):
                eave(-A, s * B, A, s * B, D(0, s), ze, gut)
                eave(s * A, -B, s * A, B, D(s, 0), ze, gut, spouts=False)
    elif typ == "shed":
        A = a + og; B = b + o; zl = T - o * tp; zh = T + (2 * b + o) * tp
        add(mats["roof"], panel([(-A, -B, zl), (A, -B, zl), (A, B, zh), (-A, B, zh)]))
        add(mats["wall"], hull_mesh([W(su * a, sv * b, T) for su in (1, -1) for sv in (1, -1)] +
                                    [W(su * a, b, T + 2 * b * tp - t) for su in (1, -1)]))
        if trims:
            for su in (1, -1):
                rake(su * A, -B, zl, B, zh, su)
            eave(-A - tb, -B, A + tb, -B, D(0, -1), zl, gut)
            eave(-A - tb, B, A + tb, B, D(0, 1), zh, False)
    else:
        return f"type de toiture inconnu : {typ}"
    return None

def roof_on_footprint(rf, typ, region, T, t, tp, eaves, c, u, v, a, b, o, mats, add, trims, gut, ground,
                      rake_dims, fascia_dims, walls_region=None):
    """Toit posé sur l'emprise réelle (maison en L, décrochements) : plans de toiture, murs montés jusque sous le toit,
    couverture débordante, planches de rive sur les rampants, bandeau + gouttière sur les égouts, faîtière."""
    import trimesh, numpy as np
    from trimesh import boolean as TB
    from shapely.geometry import LineString, Polygon
    from shapely.geometry.polygon import orient
    cx, cy = c; ux, uy = u; vx, vy = v
    planes = []   # z = A + gx*x + gy*y
    def plane(z0, sx, sy, k):   # z = z0 + tp*((p-c)·s + k)
        planes.append((z0 + tp * (k - cx * sx - cy * sy), tp * sx, tp * sy))
    if typ == "gable":
        e1, e2 = eaves if eaves else (T, T)
        plane(e1, vx, vy, b); plane(e2, -vx, -vy, b)
        off = (e2 - e1) / (2 * tp); zr = (e1 + e2) / 2 + b * tp
    elif typ == "hip":
        for sx, sy, k in ((vx, vy, b), (-vx, -vy, b), (ux, uy, a), (-ux, -uy, a)): plane(T, sx, sy, k)
        off = 0.0; zr = T + b * tp
    else:  # shed : bas côté -v
        plane(T, vx, vy, b); off = None; zr = T + 2 * b * tp
    def zroof(x, y): return min(A + gx * x + gy * y for A, gx, gy in planes)
    x0, y0, x1, y1 = region.bounds; pad = o + 3
    zlo = min(A + gx * x + gy * y for A, gx, gy in planes for x in (x0 - pad, x1 + pad) for y in (y0 - pad, y1 + pad)) - 2
    def under(mesh, dz=0.0):
        for A, gx, gy in planes:
            n = np.array([gx, gy, -1.0]); n /= np.linalg.norm(n)
            mesh = mesh.slice_plane([0, 0, A + dz], n, cap=True)
            if mesh is None or len(mesh.faces) == 0: return None
        return mesh
    def prism(poly, z0, z1):
        ms = extrude(poly, z0, z1)
        return trimesh.util.concatenate(ms) if ms else None
    og = rf.get("gable_overhang", min(o, 0.15))
    def sweep(P, vec):   # somme de Minkowski de P avec le segment [-vec, +vec]
        from shapely.affinity import translate
        from shapely.ops import unary_union as uu
        if abs(vec[0]) + abs(vec[1]) < 1e-6: return P
        parts = [P, translate(P, *vec), translate(P, -vec[0], -vec[1])]
        for poly in as_polys(P):
            cs = list(poly.exterior.coords)
            for q0, q1 in zip(cs[:-1], cs[1:]):
                parts.append(Polygon([(q0[0] - vec[0], q0[1] - vec[1]), (q1[0] - vec[0], q1[1] - vec[1]),
                                      (q1[0] + vec[0], q1[1] + vec[1]), (q0[0] + vec[0], q0[1] + vec[1])]).convex_hull)
        return uu(parts)
    # égouts : débord 'overhang' perpendiculaire au faîtage ; pignons : débord 'gable_overhang' dans l'axe du faîtage
    rp = sweep(sweep(region, (vx * o, vy * o)), (ux * og, uy * og)) if typ == "gable" else \
        (region.buffer(o, join_style=2) if o > 0 else region)
    if rf.get("_clip") is not None and not rf["_clip"].is_empty:   # pas de débord au-dessus d'un volume voisin (annexe)
        rp = rp.difference(rf["_clip"].difference(region))
    rp = rp.simplify(0.005, preserve_topology=True)   # fusionne les bords alignés : une gouttière par égout continu
    # couverture = (emprise débordante sous le toit) - (volume sous la sous-face)
    # volumes convexes (boîte découpée par les plans) puis booléens : tous les solides restent fermés et réutilisables
    pad2 = pad + 2
    boxb = [[x0 - pad2, y0 - pad2, zlo - 1], [x1 + pad2, y1 + pad2, zr + 2]]
    env_top = under(trimesh.creation.box(bounds=boxb))
    env_sub = under(trimesh.creation.box(bounds=boxb), -t)
    P_ = prism(rp, zlo, zr + 1)
    if env_top is None or env_sub is None or P_ is None: return "toiture : géométrie vide"
    try:
        skin = TB.difference([TB.intersection([P_, env_top], engine="manifold"), env_sub], engine="manifold")
        add(mats["roof"], [skin])
    except Exception as e:
        return f"toiture : booléen impossible ({e})"
    # murs montés jusque sous le toit (pignons, façade plus haute d'un décrochement)
    wr = walls_region if walls_region is not None else region.difference(region.buffer(-0.3, join_style=2))
    wr = wr.intersection(region.buffer(0.01, join_style=2))
    Pw = prism(wr, T, zr + 1) if not wr.is_empty else None
    if Pw is not None:
        try: add(mats["wall"], [TB.intersection([Pw, env_sub], engine="manifold")])
        except Exception as e: return f"murs sous toiture : booléen impossible ({e})"
    if not trims: return None
    tb, hb = rake_dims; tf, hf = fascia_dims
    for poly in as_polys(rp):
        ring = list(orient(poly, 1.0).exterior.coords)
        for p0, p1 in zip(ring[:-1], ring[1:]):
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]; L = math.hypot(dx, dy)
            if L < 0.05: continue
            out = (dy / L, -dx / L)
            z0_, z1_ = zroof(*p0), zroof(*p1)
            zm = zroof((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
            if abs(z0_ - z1_) < 0.01 and abs(zm - z0_) < 0.01:      # égout horizontal
                add(mats["trim"], seg_box(p0, p1, out, z0_ - hf, z0_ + 0.01, tf))
                if gut and z0_ < zr - 1.0:
                    q0 = (p0[0] + out[0] * tf, p0[1] + out[1] * tf); q1 = (p1[0] + out[0] * tf, p1[1] + out[1] * tf)
                    gutter(q0, q1, out, z0_ - 0.04, add, mats, downspouts=rf.get("downspouts", True), ground=ground, back=o + tf)
            else:                                                   # rampant : planche de rive qui suit le profil
                n = max(2, int(L / 0.25))
                pts = [(p0[0] + dx * k / n, p0[1] + dy * k / n) for k in range(n + 1)]
                for qa, qb in zip(pts[:-1], pts[1:]):
                    hp = []
                    for q in (qa, qb):
                        zq = zroof(*q)
                        for kk in (0, tb):
                            for dz in (0.03, -hb):
                                hp.append((q[0] + out[0] * kk, q[1] + out[1] * kk, zq + dz))
                    add(mats["trim"], hull_mesh(hp))
    if typ == "gable":   # faîtière
        rl = LineString([(cx + vx * off - ux * 100, cy + vy * off - uy * 100), (cx + vx * off + ux * 100, cy + vy * off + uy * 100)])
        for seg in [g for g in getattr(rl.intersection(rp), "geoms", [rl.intersection(rp)]) if g.length > 0.1]:
            (sa, sb) = seg.coords[0], seg.coords[-1]
            hp = [(q[0] + vx * dv, q[1] + vy * dv, zr + dz) for q in (sa, sb) for dv, dz in ((0, 0.07), (0.13, -0.06), (-0.13, -0.06))]
            add(mats["roof"], hull_mesh(hp))
    return None

def site_polys(items, origin, min_area=2.0):
    from shapely.ops import unary_union, polygonize
    from shapely.geometry import Polygon
    from shapely import affinity
    ls = [affinity.translate(g, -origin[0], -origin[1]) for g in lines_of(items)]
    if not ls: return []
    faces = [f for f in polygonize(unary_union(ls)) if f.area > 0.05]
    u = unary_union(faces)
    return [Polygon(p.exterior) for p in as_polys(u) if p.area >= min_area]

def site_lines(items, origin):
    from shapely import affinity
    return [affinity.translate(g, -origin[0], -origin[1]) for g in lines_of(items)]

GROUND_KINDS = {"pavage": "Paves", "allee": "Paves", "terrasse": "Paves", "voirie": "Voirie", "parking": "Voirie",
                "gravier": "Gravier", "pelouse": "Pelouse"}
GROUND_ORDER = ["pavage", "allee", "terrasse", "voirie", "parking", "gravier", "pelouse"]

def build_site(site, get_items, origin, house_fp, add, report):
    """Abords : sol en zones jointives sans recouvrement, voisins (volumes + toits), murets, piliers,
    portail, garde-corps, haies, clôtures, arbres, buissons."""
    import trimesh
    from shapely.geometry import Polygon, LineString, Point, box
    from shapely.ops import unary_union
    src = site.get("source"); items = []
    if src:
        items = clip_items(get_items(src, site.get("units")), site.get("clip"))
    ground = defaultdict(list)          # kind -> [(polygon, material)]
    holes = [house_fp.buffer(0.08, join_style=2)]
    extent = [house_fp]
    for f in site.get("features", []):
        kind = f.get("kind")
        its = [it for it in items if layer_match(it[0], it[1], f.get("layers"), f.get("blocks"))] if f.get("layers") or f.get("blocks") else []
        polys = [Polygon(p) for p in f.get("polygons", [])] + ([Polygon(f["polygon"])] if f.get("polygon") else [])
        lines = [LineString(l) for l in f.get("lines", [])] + ([LineString(f["line"])] if f.get("line") else [])
        if kind in ("voisin", "batiment"):
            polys += site_polys(its, origin, f.get("min_area", 4.0))
            for P in polys:
                h = f.get("height", 6.0); extent.append(P); holes.append(P.buffer(0.05, join_style=2))
                wm = f.get("wall_material", "Voisins")
                add(wm, extrude(P, -0.05, h))
                if f.get("roof"):
                    rf = dict(f["roof"]); rf.setdefault("trims", f.get("trims", False))
                    build_roof(rf, P, h, add, {"wall": wm, "roof": rf.get("roof_material", "VoisinsToit"), "trim": "Rives", "zinc": "Zinc"})
        elif kind in GROUND_KINDS:
            polys += site_polys(its, origin, f.get("min_area", 0.5))
            for P in polys:
                ground[kind].append((P, f.get("material", GROUND_KINDS[kind]))); extent.append(P)
        elif kind in ("haie", "cloture", "muret", "garde_corps", "portail"):
            lines += site_lines(its, origin)
            dw = {"haie": 0.7, "cloture": 0.05, "muret": 0.2, "garde_corps": 0.03, "portail": 0.04}[kind]
            dh = {"haie": 1.6, "cloture": 1.2, "muret": 0.65, "garde_corps": 0.6, "portail": 1.6}[kind]
            w = f.get("width", dw); h = f.get("height", dh); z0 = f.get("z", 0.0)
            mat = f.get("material", {"haie": "Haie", "cloture": "Cloture", "muret": site.get("wall_material", "Murs"), "garde_corps": "Cloture", "portail": "Cloture"}[kind])
            for l in lines:
                extent.append(l.buffer(w))
                if kind in ("haie", "muret", "cloture"):
                    add(mat, extrude(l.buffer(w / 2, cap_style=2, join_style=2), z0, z0 + h))
                if kind == "muret" and f.get("cap", True):
                    add(f.get("cap_material", "Pierre_bleue"), extrude(l.buffer(w / 2 + 0.03, cap_style=2, join_style=2), z0 + h, z0 + h + 0.05))
                rail = f.get("railing", 0) if kind == "muret" else (h if kind in ("garde_corps", "portail") else 0)
                if rail:
                    zb = z0 + (h + 0.05 if kind == "muret" else 0.05)
                    zt = zb + (rail if kind == "muret" else h - 0.05)
                    sp = f.get("bar_spacing", 0.12); L = l.length; nb = max(2, int(L / sp))
                    for k in range(nb + 1):
                        p = l.interpolate(k / nb, normalized=True)
                        add(mat, extrude(Point(p.x, p.y).buffer(0.012, 6), zb, zt))
                    add(mat, extrude(l.buffer(0.02, cap_style=2), zt - 0.04, zt))
                    add(mat, extrude(l.buffer(0.02, cap_style=2), zb, zb + 0.04))
        elif kind == "pilier":
            sz = f.get("size", 0.4); h = f.get("height", 0.85)
            for x, y in f.get("points", []):
                add(f.get("material", site.get("wall_material", "Murs")), extrude(box(x - sz / 2, y - sz / 2, x + sz / 2, y + sz / 2), 0, h))
                add(f.get("cap_material", "Pierre_bleue"), extrude(box(x - sz / 2 - 0.04, y - sz / 2 - 0.04, x + sz / 2 + 0.04, y + sz / 2 + 0.04), h, h + 0.08))
        elif kind == "arbre":
            for x, y in f.get("points", []):
                h = f.get("height", 7.0); cr = f.get("crown", 4.0)
                tr = trimesh.creation.cylinder(radius=0.15, height=h - cr * 0.7, sections=10)
                tr.apply_translation((x, y, (h - cr * 0.7) / 2)); add("Tronc", [tr])
                cw = trimesh.creation.icosphere(subdivisions=2, radius=cr / 2)
                cw.apply_scale((1, 1, 1.15)); cw.apply_translation((x, y, h - cr / 2)); add("Arbres", [cw])
        elif kind == "buisson":
            for x, y in f.get("points", []):
                r = f.get("radius", 0.6)
                b = trimesh.creation.icosphere(subdivisions=1, radius=r); b.apply_scale((1, 1, 0.8)); b.apply_translation((x, y, r * 0.6))
                add("Haie", [b])
    # sol : zones jointives par priorité, aucune ne recouvre l'autre (évite l'herbe 3D de Lumion qui perce les pavés)
    g = site.get("ground", {"margin": 15})
    if g is not None:
        x0, y0, x1, y1 = unary_union(extent).bounds; m = g.get("margin", 15)
        ZT, ZB = g.get("z", -0.005), -0.4
        taken = unary_union(holes)
        for kind in GROUND_ORDER:
            for P, mat in ground.get(kind, []):
                piece = P.difference(taken); taken = taken.union(P)
                add(mat, extrude(piece, ZB, ZT))
        add(g.get("material", "Pelouse"), extrude(box(x0 - m, y0 - m, x1 + m, y1 + m).difference(taken), ZB, ZT))
    report["site_features"] = len(site.get("features", []))

def draw_analysis(levels_out, png):
    """Lecture du plan à faire valider avant de monter quoi que ce soit : murs extérieurs / intérieurs (blancs),
    baies extérieures / intérieures, baies écartées, avec la clé de position « @x,y » de chaque baie pour les overrides."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MP, Patch
    n = len(levels_out)
    fig, axes = plt.subplots(1, n, figsize=(11 * n, 10.5), dpi=120, squeeze=False)
    C = {"ext": "#8a4b2a", "int": "#d9d9d9", "room": "#fdf6dc", "bext": "#2b7bd6", "bint": "#2aa876", "arc": "#8e44ad"}
    def poly(ax, p, fc, ec="#222", lw=0.4):
        ax.add_patch(MP(list(p.exterior.coords), closed=True, fc=fc, ec=ec, lw=lw))
        for h in p.interiors: ax.add_patch(MP(list(h.coords), closed=True, fc=C["room"], ec=ec, lw=lw))
    for ax, (name, an) in zip(axes[0], levels_out):
        fp = an["footprint"]
        for p in as_polys(fp): ax.add_patch(MP(list(p.exterior.coords), closed=True, fc=C["room"], ec="#999", lw=0.5))
        inner = an.get("interior")
        ext_w = an["walls"].difference(inner) if (an["walls"] is not None and inner is not None and not inner.is_empty) else an["walls"]
        for p in as_polys(ext_w): poly(ax, p, C["ext"])
        for p in as_polys(inner): poly(ax, p, C["int"], "#777")
        for o in an["ops"]:
            ext = exterior_sign(fp, o["center"], o["u"]) != 0
            col = C["bext"] if ext else C["bint"]
            for p in as_polys(o["region"]): poly(ax, p, col, "k")
            ax.annotate(f"{o['id'].split('-')[-1]}  {o['width']:.2f}\n@{o['center'][0]:.2f},{o['center'][1]:.2f}", o["center"],
                        fontsize=6, ha="center", va="center", color="white", weight="bold",
                        bbox=dict(boxstyle="round,pad=0.15", fc=col, ec="none", alpha=0.9))
        for w in an.get("warnings", []):
            import re
            m = re.search(r"\(([-\d.]+), ([-\d.]+)\)", w)
            if m:
                x, y = float(m.group(1)), float(m.group(2))
                ax.plot([x], [y], "x", color="#e67e22", ms=14, mew=3)
                ax.annotate("écartée ?", (x, y), xytext=(8, 8), textcoords="offset points", color="#e67e22", fontsize=8, weight="bold")
        ax.autoscale(); ax.set_aspect("equal"); ax.grid(alpha=0.25)
        ax.set_title(f"{name} — lecture du plan à valider (mode {an['mode']})", fontsize=12)
        ax.legend(handles=[Patch(fc=C["ext"], label="mur extérieur"), Patch(fc=C["int"], ec="#777", label="mur intérieur ou doublage (blanc)"),
                           Patch(fc=C["bext"], label="baie extérieure"), Patch(fc=C["bint"], label="baie intérieure"),
                           Patch(fc="#e67e22", label="baie écartée (à vérifier)")],
                  loc="upper center", bbox_to_anchor=(0.5, -0.04), ncol=3, fontsize=9, frameon=False)
    fig.tight_layout(); fig.savefig(png); plt.close(fig)

# Teintes RAL courantes en menuiserie, zinc et bardage (sRGB approché) : "ral": "7016" dans un matériau.
RAL = {"1013": (234, 230, 202), "1015": (230, 214, 144), "3004": (117, 21, 30), "3005": (94, 33, 41), "5011": (35, 40, 51),
       "6005": (47, 69, 56), "6009": (49, 55, 43), "7001": (138, 149, 151), "7012": (78, 87, 84), "7015": (67, 71, 80),
       "7016": (41, 49, 51), "7021": (35, 40, 43), "7022": (51, 47, 44), "7024": (71, 74, 81), "7030": (139, 140, 122),
       "7035": (215, 215, 215), "7037": (125, 127, 125), "7039": (108, 105, 96), "7040": (157, 161, 170), "7047": (208, 208, 208),
       "8003": (128, 64, 38), "8011": (91, 58, 41), "8014": (56, 44, 30), "8017": (69, 50, 46), "8019": (61, 54, 53),
       "8022": (26, 23, 24), "9001": (250, 244, 227), "9002": (231, 235, 218), "9005": (10, 10, 13), "9006": (165, 165, 165),
       "9007": (143, 143, 140), "9010": (255, 255, 255), "9016": (246, 246, 246), "9017": (30, 30, 30)}

def material_def(name, user):
    import re, random
    def norm(v):
        if isinstance(v, (list, tuple)):
            v = {"color": list(v[:3]), "alpha": v[3] if len(v) > 3 else 1.0}
            if max(v["color"]) <= 1.0: v["color"] = [c * 255 for c in v["color"]]
        v = dict(v)
        r = str(v.get("ral", "")).upper().replace("RAL", "").strip()
        if r in RAL: v["color"] = list(RAL[r])
        elif r: print(f"RAL {r} inconnu pour {name} : donner 'color' [r, g, b]")
        return v
    if name in user or name in MATERIALS:
        d = dict(MATERIALS.get(name, {})); d.update(norm(user.get(name, {})))
        return d or {"color": [200, 200, 200]}
    m = re.match(r"(.+)_var(\d+)$", name)
    if m:  # variantes de briques individuelles : couleur légèrement différente, sans texture
        d = material_def(m.group(1), user); rnd = random.Random(int(m.group(2)) * 7919)
        f = 1 + rnd.uniform(-0.12, 0.10)
        return {"color": [min(255, max(0, c * f + rnd.uniform(-6, 6))) for c in d.get("color", [160, 80, 60])], "rough": 0.9}
    return {"color": [200, 200, 200], "rough": 0.8}

def make_texture(d, path, seed=3):
    import random, numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    rnd = random.Random(seed); rng = np.random.default_rng(seed)
    base = [int(c) for c in d["color"]]
    if d.get("texture") == "brick":     # 720 x 480 px = 0,90 x 0,60 m : briques 21 x 6,5 cm, joints 1 cm
        W, H = 720, 480; im = Image.new("RGB", (W, H), tuple(int(c) for c in d.get("mortar", [150, 146, 138])))
        dr = ImageDraw.Draw(im)
        for r in range(8):
            off = (r % 2) * 90; y0 = r * 60
            for k in range(-1, 6):
                x0 = k * 180 + off; j = rnd.randint(-14, 14)
                col = tuple(max(0, min(255, b + j + rnd.randint(-5, 5))) for b in base)
                dr.rectangle([x0 + 3, y0 + 3, x0 + 176, y0 + 56], fill=col)
        im = im.filter(ImageFilter.GaussianBlur(0.6))
    elif d.get("texture") == "tile":    # 704 x 960 px = 0,88 x 1,20 m
        W, H = 704, 960; im = Image.new("RGB", (W, H), (18, 18, 20)); dr = ImageDraw.Draw(im)
        for r in range(4):
            off = (r % 2) * 88; y0 = r * 240
            for k in range(-1, 5):
                x0 = k * 176 + off; j = rnd.randint(-10, 10)
                dr.rounded_rectangle([x0 + 3, y0 + 4, x0 + 172, y0 + 236], radius=8, fill=tuple(max(0, min(255, b + j)) for b in base))
        im = im.filter(ImageFilter.GaussianBlur(0.8))
    else:                               # crépi / enduit
        W, H = 512, 512; im = Image.new("RGB", (W, H), tuple(base))
    px = np.clip(np.array(im).astype(int) + rng.integers(-6, 7, (im.size[1], im.size[0], 3)), 0, 255).astype("uint8")
    Image.fromarray(px).save(path)
    return Image.open(path)

TEX_SCALE = {"brick": (0.9, 0.6), "tile": (0.88, 1.2), "roughcast": (1.0, 1.0)}

def build_scene(meshes, user_mats, out_dir):
    """Une géométrie par (groupe, matériau), textures briques / tuiles avec UV en coordonnées monde, puis Z-up -> Y-up."""
    import trimesh, numpy as np
    scene = trimesh.Scene()
    Yup = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], dtype=float)
    texdir = os.path.join(out_dir, "textures"); texcache = {}
    def lin(c): return [round((x / 255) ** 2.2, 4) for x in c[:3]]
    for (grp, mat), ms in meshes.items():
        if not ms: continue
        m = trimesh.util.concatenate(ms)
        d = material_def(mat, user_mats)
        tex = d.get("texture"); alpha = d.get("alpha", 1.0)
        kw = dict(name=mat, roughnessFactor=d.get("rough", 0.8), metallicFactor=d.get("metal", 0.0), doubleSided=True)
        v = m.vertices[m.faces].reshape(-1, 3); f = np.arange(len(v)).reshape(-1, 3)
        n = np.repeat(m.face_normals, 3, axis=0)
        if d.get("texture_file"):        # texture de l'utilisateur (photo, texture Lumion/Poliigon exportée…)
            tex = "file"
        if tex:
            if mat not in texcache:
                os.makedirs(texdir, exist_ok=True)
                if tex == "file":
                    from PIL import Image
                    src = d["texture_file"]
                    im = Image.open(src).convert("RGB"); im.thumbnail((2048, 2048))
                    p_ = os.path.join(texdir, f"{mat}.jpg"); im.save(p_, quality=92)
                    texcache[mat] = Image.open(p_)
                else:
                    texcache[mat] = make_texture(d, os.path.join(texdir, f"{mat}.png"), seed=len(texcache) + 3)
            kw["baseColorTexture"] = texcache[mat]; kw["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
            # u : horizontale dans le plan de la face ; w : ligne de plus grande pente (z pour un mur)
            tx, ty = -n[:, 1], n[:, 0]; ln = np.hypot(tx, ty); hor = ln < 0.2
            tx = np.where(hor, 1, tx / np.where(ln == 0, 1, ln)); ty = np.where(hor, 0, ty / np.where(ln == 0, 1, ln))
            uu = v[:, 0] * tx + v[:, 1] * ty
            g = np.column_stack([-n[:, 2] * n[:, 0], -n[:, 2] * n[:, 1], 1 - n[:, 2] ** 2])
            gl = np.linalg.norm(g, axis=1); g = g / np.where(gl < 1e-6, 1, gl)[:, None]
            ww = np.where(hor, v[:, 1], (v * g).sum(axis=1))
            sx, sy = d.get("texture_size") or TEX_SCALE.get(tex, (1, 1))   # taille réelle couverte par l'image (m)
            uv = np.column_stack([uu / sx, ww / sy])
        else:
            kw["baseColorFactor"] = lin(d.get("color", [200, 200, 200])) + [alpha]
            uv = np.zeros((len(v), 2))
        if alpha < 1: kw["alphaMode"] = "BLEND"
        vis = trimesh.visual.TextureVisuals(uv=uv, material=trimesh.visual.material.PBRMaterial(**kw))
        mm = trimesh.Trimesh(v, f, vertex_normals=n, process=False, visual=vis)
        mm.apply_transform(Yup)
        scene.add_geometry(mm, geom_name=f"{grp}_{mat}", node_name=f"{grp}_{mat}")
    return scene

PHASES = ["plan", "murs", "toit", "abords", "final"]

def render_sheets(cfg, get_items, out_dir, analyses=None, origin=None, texts_cache=None):
    """Planches 2D tirées du DXF (plans, façades, coupes), sans marge : 1 px = clip/largeur, pour situer un clic exactement.
    Pour une planche liée à un niveau ("level"), un calque transparent montre ce que Claude a reconnu (murs, baies, n°)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Polygon as MP
    res = []
    sdir = os.path.join(out_dir, "planches"); os.makedirs(sdir, exist_ok=True)
    by_level = {n: an for n, an in (analyses or [])}
    for k, sh in enumerate(cfg.get("sheets", [])):
        src = sh.get("source", cfg.get("source")); unit = sh.get("units", cfg.get("units"))
        items = clip_items(get_items(src, unit), sh["clip"])
        x0, y0, x1, y1 = sh["clip"]; w_, h_ = x1 - x0, y1 - y0
        segs = [(pts + [pts[0]]) if closed else pts for layer, block, t, pts, closed in items
                if not sh.get("layers") or layer_match(layer, block, sh["layers"], None)]
        scale = 2400 / max(w_, h_); W, H = int(w_ * scale), int(h_ * scale)
        def fig_():
            f = plt.figure(figsize=(W / 100, H / 100), dpi=100); a = f.add_axes([0, 0, 1, 1]); a.set_xlim(x0, x1); a.set_ylim(y0, y1); a.axis("off"); return f, a
        fig, ax = fig_()
        ax.add_collection(LineCollection(segs, colors="#111", linewidths=0.5))
        for l, txt, tx, ty in (texts_cache or {}).get((src, unit), []):
            if x0 <= tx <= x1 and y0 <= ty <= y1 and txt.strip():
                ax.text(tx, ty, txt.strip()[:40], fontsize=6, color="#555")
        p = os.path.join(sdir, f"planche_{k + 1}.png"); fig.savefig(p, facecolor="white"); plt.close(fig)
        entry = {"name": sh["name"], "view": sh.get("view"), "file": p, "clip": sh["clip"], "size_m": [round(w_, 2), round(h_, 2)]}
        an = by_level.get(sh.get("level"))
        if an is not None and origin is not None:     # calque « ma lecture » : coordonnées maquette + origine = coordonnées dessin
            from shapely import affinity
            fig, ax = fig_()
            def P(g): return affinity.translate(g, origin[0], origin[1])
            for g in as_polys(P(an["walls"])) if an["walls"] is not None else []:
                ax.add_patch(MP(list(g.exterior.coords), closed=True, fc=(0.85, 0.45, 0.1, 0.35), ec=(0.7, 0.3, 0.0, 0.9), lw=0.8))
            for o in an["ops"]:
                for g in as_polys(P(o["region"])):
                    ax.add_patch(MP(list(g.exterior.coords), closed=True, fc=(0.1, 0.45, 0.85, 0.55), ec=(0.0, 0.2, 0.6, 1), lw=0.8))
                c_ = (o["center"][0] + origin[0], o["center"][1] + origin[1])
                ax.text(*c_, o["id"].split("-")[-1], fontsize=9, color="white", ha="center", va="center", weight="bold",
                        bbox=dict(boxstyle="round,pad=0.2", fc=(0.0, 0.25, 0.65, 0.9), ec="none"))
            po = os.path.join(sdir, f"lecture_{k + 1}.png"); fig.savefig(po, transparent=True); plt.close(fig)
            entry["overlay"] = po
        res.append(entry)
    json.dump(res, open(os.path.join(sdir, "planches.json"), "w"), indent=1, ensure_ascii=False)
    return res

def compare_sheets(sheets, elev_png, out_dir):
    """Pour la relecture : chaque façade du DXF au-dessus de la vue correspondante de la maquette."""
    from PIL import Image, ImageDraw
    if not os.path.exists(elev_png): return []
    el = Image.open(elev_png).convert("RGB"); W, H = el.size; w, h = W // 2, H // 2
    tiles = {"avant": el.crop((0, 0, w, h)), "arriere": el.crop((w, 0, W, h)), "gauche": el.crop((0, h, w, H)), "droite": el.crop((w, h, W, H))}
    outs = []
    for sh in sheets:
        v = sh.get("view")
        if v not in tiles: continue
        a = Image.open(sh["file"]).convert("RGB"); b = tiles[v]
        ImageDraw.Draw(a).text((12, 10), sh["name"] + " (DXF)", fill=(0, 0, 0))
        a = a.resize((b.width, int(a.height * b.width / a.width)))
        im = Image.new("RGB", (b.width, a.height + b.height), "white"); im.paste(a, (0, 0)); im.paste(b, (0, a.height))
        ImageDraw.Draw(im).text((10, a.height + 8), "MAQUETTE", fill=(180, 40, 30))
        p = os.path.join(out_dir, f"comparaison_{v}_{len(outs) + 1}.png"); im.save(p); outs.append(p)
    return outs
PENDING_CUTS = []   # découpes à faire dans les murs montés sous le toit (arcs qui dépassent le haut du niveau)

def draw_elevations(meshes, user_mats, png, groups=None):
    """Vues de façade orthogonales rapides (sans rendu) : une par côté, couleurs des matériaux, ombrage simple."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    import numpy as np, trimesh
    tris, cols = [], []
    for (grp, mat), ms in meshes.items():
        if not ms or (groups and grp not in groups): continue
        m = trimesh.util.concatenate(ms)
        c = np.array(material_def(mat, user_mats).get("color", [200, 200, 200])[:3]) / 255
        tris.append(m.triangles); cols.append(np.repeat(c[None], len(m.triangles), 0))
    if not tris: return
    T = np.concatenate(tris); C = np.concatenate(cols)
    views = [("Façade avant (vue depuis y min)", (0, 1, 0), 0, 2, 1), ("Façade arrière (vue depuis y max)", (0, -1, 0), 0, 2, -1),
             ("Pignon gauche (vue depuis x min)", (1, 0, 0), 1, 2, -1), ("Pignon droit (vue depuis x max)", (-1, 0, 0), 1, 2, 1)]
    fig, axes = plt.subplots(2, 2, figsize=(18, 10), dpi=110)
    light = np.array([0.4, -0.6, 0.7]); light /= np.linalg.norm(light)
    for ax, (title, d, ia, ib, flipx) in zip(axes.ravel(), views):
        d = np.array(d, float)
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); nl = np.linalg.norm(n, axis=1); ok = nl > 1e-12
        n[ok] /= nl[ok, None]
        face = (n @ -d) > 0.05            # faces tournées vers l'observateur
        depth = (T.mean(axis=1) @ d)
        idx = np.where(face & ok)[0]; idx = idx[np.argsort(-depth[idx])]
        poly = np.stack([T[idx][:, :, ia] * flipx, T[idx][:, :, ib]], axis=2)
        shade = 0.55 + 0.45 * np.clip(np.abs(n[idx] @ light), 0, 1)
        ax.add_collection(PolyCollection(poly, facecolors=np.clip(C[idx] * shade[:, None], 0, 1), edgecolors="none"))
        ax.autoscale(); ax.set_aspect("equal"); ax.grid(alpha=0.25); ax.set_title(title + " — cotes en m")
    fig.tight_layout(); fig.savefig(png); plt.close(fig)

def verify(phase, analyses, levels, meshes, roofs_info, site_info, report):
    """Contrôles automatiques de la phase : renvoie [(niveau, message)] avec niveau OK / ATTENTION / ERREUR."""
    import numpy as np, trimesh
    out = []
    def ok(m): out.append(("OK", m))
    def warn(m): out.append(("ATTENTION", m))
    def err(m): out.append(("ERREUR", m))
    for fr in report.get("lecture_facades", []):
        n_ok = sum(1 for o in fr["openings"] if o.get("found")); n = len(fr["openings"])
        if n: (ok if n_ok == n else warn)(f"façades : allèges et linteaux lus pour {n_ok}/{n} baies extérieures"
                                           + ("" if n_ok == n else " (les autres gardent les valeurs du groupe ou des overrides)"))
        if phase in ("toit", "abords", "final"):
            hs = [h for h in report.get("model_heights", [])]
            miss = sorted({l["value"] for f in fr["facades"] for l in f["levels"] if l["value"] > 0.5
                           and not any(abs(l["value"] - h) <= 0.08 for h in hs)})
            if hs: (ok if not miss else warn)("cotes de niveau des façades " + ("toutes retrouvées dans la maquette" if not miss else
                                              "absentes de la maquette : " + ", ".join(f"{v:.2f}" for v in miss) + " m (corniche, faîte, acrotère ?)"))
    for (name, an), lv in zip(analyses, levels):
        fp = an["footprint"]
        if fp.is_empty: err(f"{name} : aucune emprise reconnue (calques murs ? unités ?)"); continue
        x0, y0, x1, y1 = fp.bounds; A = fp.area
        (ok if 25 <= A <= 600 and max(x1 - x0, y1 - y0) <= 45 else warn)(
            f"{name} : emprise {A:.0f} m², {x1 - x0:.2f} × {y1 - y0:.2f} m (une maison : 25–600 m² ; sinon vérifier 'units' ou 'clip')")
        ext = [o for o in an["ops"] if exterior_sign(fp, o["center"], o["u"]) != 0]
        (ok if ext else err)(f"{name} : {len(ext)} baies extérieures, {len(an['ops']) - len(ext)} intérieures")
        for o in an["ops"]:
            if not 0.4 <= o["width"] <= 4.5: warn(f"{o['id']} : largeur {o['width']:.2f} m inhabituelle")
            if phase != "plan" and o.get("sill") is not None:
                if o["head"] <= o["sill"] + 0.3: err(f"{o['id']} : linteau ({o['head']}) sous l'allège ({o['sill']})")
                if o.get("fill") == "door" and o["sill"] > 0.05: warn(f"{o['id']} : porte avec une allège de {o['sill']} m")
                if o.get("fill") == "glass" and 0 < o["sill"] < 0.3: warn(f"{o['id']} : allège très basse ({o['sill']} m)")
        for w in an["warnings"]: warn(f"{name} : {w}")
        if an["walls"] is not None:
            from shapely.ops import unary_union
            holes = sum(len(p.interiors) for p in as_polys(unary_union([an["walls"]] + [o["region"] for o in an["ops"]]).buffer(0.01)))
            if holes == 0: warn(f"{name} : murs + baies ne forment pas d'enceinte fermée (mur manquant ou ouverture non reconnue ?)")
    for w in report.get("warnings", []): err(w)
    if phase in ("toit", "abords", "final"):
        for info in roofs_info:
            if info.get("warning"): err(f"toiture {info['type']} : {info['warning']}")
        roof_ms = [m for (g, mat), ms in meshes.items() if g == "Toit" for m in ms]
        wall_ms = [m for (g, mat), ms in meshes.items() if g not in ("Toit", "Abords") and mat not in ("Dalle",) for m in ms]
        if roof_ms and wall_ms:
            rm = trimesh.util.concatenate(roof_ms); wm = trimesh.util.concatenate(wall_ms)
            ztop_roof = rm.bounds[1][2]; ztop_wall = wm.bounds[1][2]
            (ok if ztop_wall <= ztop_roof + 0.01 else err)(f"hauteur max murs {ztop_wall:.2f} m / faîte {ztop_roof:.2f} m")
            # murs qui traversent la couverture : on tire des rayons verticaux depuis le haut des murs
            pts = wm.vertices[wm.vertices[:, 2] > wm.bounds[1][2] - 0.05][:400]
            if len(pts):
                hits = rm.ray.intersects_any(pts + [0, 0, -0.03], np.tile([0, 0, 1.0], (len(pts), 1)))
                frac = 1 - hits.mean()
                (ok if frac < 0.05 else warn)(f"{frac * 100:.0f} % des points hauts des murs ne sont pas couverts par un toit")
        gut = [m for (g, mat), ms in meshes.items() if g == "Toit" and mat == "Zinc" for m in ms]
        if any(r.get("type") in ("gable", "hip", "shed") and r.get("trims", True) and r.get("gutters", True) for r in roofs_info):
            (ok if gut else warn)("gouttières et descentes présentes" if gut else "aucune gouttière générée")
            low = [m.bounds[0][2] for m in gut]
            if gut and min(low) > 0.2: warn("aucune descente ne descend jusqu'au sol")
    if phase in ("abords", "final") and site_info is not None:
        ok(f"abords : {site_info.get('features', 0)} éléments ; sols jointifs sans recouvrement")
        for w in site_info.get("warnings", []): warn(w)
    report["verification"] = [{"niveau": n, "message": m} for n, m in out]
    return out

def place_extra_openings(cfg, analyses, meshes, add_for, overrides, report):
    """Baies hors des plans de niveau (fenêtre de pignon, d'étage) : 'at' = point sur le mur en plan (coord. maquette)."""
    import trimesh, numpy as np
    from shapely.geometry import Point, LineString
    from shapely.ops import unary_union, nearest_points
    from trimesh import boolean as TB
    extras = cfg.get("extra_openings", [])
    if not extras: return
    wreg = unary_union([an["walls"] for _, an in analyses if an["walls"] is not None] +
                       [o["region"] for _, an in analyses for o in an["ops"]])
    fp = unary_union([an["footprint"] for _, an in analyses])
    wall_mats = {k[1] for k in meshes if MATERIALS.get(k[1], {}).get("texture") in ("brick", "roughcast") or k[1] in ("Murs",)
                 or material_def(k[1], cfg.get("materials", {})).get("texture_file")}
    for i, e in enumerate(extras):
        P = Point(*e["at"])
        best = None
        for poly in as_polys(wreg):
            for ring in [poly.exterior] + list(poly.interiors):
                cs = list(ring.coords)
                for q0, q1 in zip(cs[:-1], cs[1:]):
                    d = LineString([q0, q1]).distance(P)
                    if best is None or d < best[0]: best = (d, q0, q1)
        if best is None: report["warnings"].append(f"baie {e.get('id', i)} : aucun mur trouvé"); continue
        _, q0, q1 = best; L = math.dist(q0, q1); u = ((q1[0] - q0[0]) / L, (q1[1] - q0[1]) / L); v = (-u[1], u[0])
        probe = LineString([(P.x - v[0] * 1.0, P.y - v[1] * 1.0), (P.x + v[0] * 1.0, P.y + v[1] * 1.0)]).intersection(wreg)
        segs = [g for g in getattr(probe, "geoms", [probe]) if g.length > 0.05]
        if not segs: report["warnings"].append(f"baie {e.get('id', i)} : point hors des murs"); continue
        seg = min(segs, key=lambda g: g.distance(P)); c0, c1 = seg.coords[0], seg.coords[-1]
        cx, cy = (c0[0] + c1[0]) / 2, (c0[1] + c1[1]) / 2; T = seg.length
        W = e["width"]; sill = e["sill"]; head = e["head"]
        es = exterior_sign(fp, (cx, cy), u)
        oid = e.get("id", f"EXT-{i + 1}")
        # découpe dans tous les murs concernés
        hl = 0.215 if e.get("lintel", "soldiers") == "soldiers" else 0.0
        cutter = profile_mesh(__import__("shapely.geometry", fromlist=["box"]).box(-W / 2, sill, W / 2, head + hl), T + 0.3, (cx, cy), u)[0]
        ncut, nfail = 0, 0
        for key in list(meshes):
            if key[1] not in wall_mats: continue
            new = []
            for m in meshes[key]:
                bb = m.bounds
                if (bb[1] < cutter.bounds[0]).any() or (bb[0] > cutter.bounds[1]).any(): new.append(m); continue
                try:
                    r_ = TB.difference([m, cutter], engine="manifold")
                    ncut += int(abs(r_.volume - m.volume) > 1e-4); new.append(r_)
                except Exception:
                    nfail += 1; new.append(m)
            meshes[key] = new
        if ncut == 0:
            report["warnings"].append(f"baie {e.get('id', i)} : le mur n'a pas pu être percé ({nfail} échec(s)) — vérifier 'at', 'sill', 'head'")
        op = {"id": oid, "kind": 0, "has_arc": False, "region": None, "center": (cx, cy), "u": u, "width": W, "depth": T,
              "extra": True, "es": es}
        lv = {"openings": [dict(e, sill=sill, head=head)], "wall_material": e.get("wall_material", cfg.get("wall_material", "Murs")),
              "lintel": e.get("lintel", "soldiers")}
        an_ = {"ops": [op], "footprint": fp, "warnings": report["warnings"]}
        build_openings(lv, an_, 0.0, head + 1.0, overrides, add_for(e.get("group", "Etage")))
        report.setdefault("extra_openings", []).append({"id": oid, "center_m": [round(cx, 2), round(cy, 2)], "width_m": W,
                                                        "depth_m": round(T, 2), "sill": sill, "head": head})

# Détails types : une ligne "style" dans config.json règle d'un coup les valeurs par défaut courantes.
# Tout ce qui est écrit dans config.json reste prioritaire.
STYLES = {
    "maison_brique_belge": {   # brique, linteaux en briques sur chant, seuils et appuis en pierre bleue, zinc
        "lintel": "soldiers",
        "materials": {"Seuils": {"color": [92, 98, 104], "rough": 0.6}, "Zinc": {"color": [120, 124, 128], "rough": 0.35, "metal": 0.85},
                      "Rives": {"color": [60, 62, 66], "rough": 0.5}},
        "roof": {"fascia_height": 0.18, "thickness": 0.18, "overhang": 0.0, "gable_overhang": 0.0},
    },
    "crepi_contemporain": {    # crépi blanc, linteaux invisibles, châssis gris anthracite, rives alu fines
        "lintel": "none", "wall_material": "Crepi",
        "materials": {"Menuiseries": {"color": [55, 58, 62], "rough": 0.4}, "Seuils": {"color": [70, 72, 75], "rough": 0.5},
                      "Rives": {"color": [55, 58, 62], "rough": 0.4, "metal": 0.5}},
        "roof": {"fascia_height": 0.12, "thickness": 0.12, "overhang": 0.0, "gable_overhang": 0.0},
    },
}

def deep_merge(base, over):
    """Version d'un projet = config de base + différences. Dictionnaires fusionnés clé par clé ; listes et valeurs remplacées,
    sauf les listes d'objets à "id" ou "name" (roofs, zones, sheets…) fusionnées élément par élément."""
    import copy
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k == "variants": continue
        b = out.get(k)
        if isinstance(v, dict) and isinstance(b, dict): out[k] = deep_merge(b, v)
        elif isinstance(v, list) and isinstance(b, list) and v and all(isinstance(x, dict) and ("id" in x or "name" in x) for x in v):
            key = lambda x: x.get("id", x.get("name")); idx = {key(x): i for i, x in enumerate(b) if isinstance(x, dict)}
            for x in v:
                if key(x) in idx: b[idx[key(x)]] = deep_merge(b[idx[key(x)]], x)
                else: b.append(copy.deepcopy(x))
        else: out[k] = copy.deepcopy(v)
    return out

def apply_style(cfg):
    st = STYLES.get(cfg.get("style"))
    if not st: return
    cfg.setdefault("lintel", st.get("lintel"))
    if st.get("wall_material"): cfg.setdefault("wall_material", st["wall_material"])
    mats = cfg.setdefault("materials", {})
    for k, v in st.get("materials", {}).items(): mats.setdefault(k, v)
    for rf in cfg.get("roofs", []):
        if rf.get("type", "flat") != "flat":
            for k, v in st.get("roof", {}).items(): rf.setdefault(k, v)

def cmd_build(a):
    import trimesh, numpy as np
    from shapely.ops import unary_union
    cfg = json.load(open(a.config))
    var = getattr(a, "variant", None)
    if var:
        vs = cfg.get("variants", {})
        if var not in vs: sys.exit(f"version inconnue : {var} (versions : {', '.join(vs) or 'aucune'})")
        cfg = deep_merge(cfg, vs[var]); cfg["out_dir"] = os.path.join(cfg.get("out_dir", "sortie"), "version_" + var)
        cfg["name"] = f"{cfg.get('name', 'Projet')} — version {var}"
    apply_style(cfg)
    PENDING_CUTS.clear()
    phase = getattr(a, "phase", None) or cfg.get("phase", "final")
    if phase not in PHASES: sys.exit(f"phase inconnue : {phase} ({', '.join(PHASES)})")
    pi = PHASES.index(phase)
    base = os.path.dirname(os.path.abspath(a.config))
    out_dir = os.path.join(base, cfg.get("out_dir", "sortie")); os.makedirs(out_dir, exist_ok=True)
    name = cfg.get("name", "maquette")
    cache = {}
    texts_cache = {}
    def get_items(src, unit):
        p = src if os.path.isabs(src) else os.path.join(base, src)
        key = (p, unit)
        if key not in cache: cache[key] = collect(p, unit)
        texts_cache[(src, unit)] = cache[key]["texts"]
        return cache[key]["items"]
    def get_texts(src, unit):
        get_items(src, unit); return texts_cache[(src, unit)]
    meshes = defaultdict(list)
    def adder(level_name):
        def add(mat, ms):
            meshes[(level_name, mat)].extend(ms)
        return add
    levels = cfg["levels"]
    origin = cfg.get("origin")
    analyses, report = [], {"levels": [], "warnings": []}
    overrides = cfg.get("overrides", {})
    zones = [dict(z, _geom=zone_geom(z)) for z in cfg.get("zones", [])]
    for i, lv in enumerate(levels):
        src = lv.get("source", cfg.get("source"))
        items = clip_items(get_items(src, lv.get("units", cfg.get("units"))), lv.get("clip", cfg.get("clip") if i == 0 or "source" not in lv else None))
        if lv.get("offset"):
            dx, dy = lv["offset"]
            items = [(l, b, t, [(x + dx, y + dy) for x, y in pts], c) for l, b, t, pts, c in items]
        if origin is None:
            wi = [it for it in items if layer_match(it[0], it[1], lv.get("wall_layers"), lv.get("wall_blocks"))] or items
            xs = [p[0] for it in wi for p in it[3]]; ys = [p[1] for it in wi for p in it[3]]
            origin = [min(xs), min(ys)]
        an = analyse_level(items, lv, origin)
        if lv.get("read_facades", cfg.get("read_facades", True)):
            fr = read_facades(cfg, lv, an, origin, get_items(cfg.get("source"), cfg.get("units")), get_texts(cfg.get("source"), cfg.get("units")))
            report.setdefault("lecture_facades", []).append(fr)
        z0 = lv.get("elevation", 0.0); H = lv.get("height", 2.7)
        lv.setdefault("wall_material", cfg.get("wall_material", "Murs"))
        lv.setdefault("lintel", cfg.get("lintel", lv.get("lintel")))
        if lv["lintel"] is None: lv.pop("lintel")
        add = adder(lv.get("name", f"N{i}"))
        zl = [z for z in zones if z.get("level", lv.get("name")) == lv.get("name")]
        if an["walls"] is not None:
            rest = an["walls"]
            if an.get("interior") is not None and not an["interior"].is_empty:   # murs intérieurs en blanc
                add("Enduit_interieur", extrude(an["interior"], z0, z0 + H)); rest = rest.difference(an["interior"])
                # enduit sur la face intérieure des murs extérieurs (1,2 cm), sauf au droit des baies
                skin = unary_union([r.difference(r.buffer(-0.012, join_style=2)) for r in an["rooms"] if r.area > 1.0])
                ops_ = unary_union([o["region"].buffer(0.03, join_style=2) for o in an["ops"]]) if an["ops"] else None
                if ops_ is not None: skin = skin.difference(ops_)
                add("Enduit_interieur", extrude(skin, z0, z0 + H))
            for z in zl:
                piece = rest.intersection(z["_geom"]); rest = rest.difference(z["_geom"])
                add(z.get("wall_material", lv["wall_material"]), extrude(piece, z0, z0 + z.get("wall_height", H)))
            add(lv["wall_material"], extrude(rest, z0, z0 + H))
        build_openings(lv, an, z0, H, overrides, add, zl)
        sl = lv.get("slab", 0.25)
        if sl and not an["footprint"].is_empty:
            add("Dalle", extrude(an["footprint"], z0 - sl, z0))
        analyses.append((lv.get("name", f"N{i}"), an))
        report["levels"].append({
            "name": lv.get("name"), "mode": an["mode"], "warnings": an["warnings"],
            "wall_area_m2": round(an["walls"].area, 2) if an["walls"] is not None else 0,
            "footprint_m2": round(an["footprint"].area, 2),
            "footprint_bbox_m": [round(v, 2) for v in an["footprint"].bounds] if not an["footprint"].is_empty else None,
            "openings": [{"id": o["id"], "type": levels[i]["openings"][o["kind"]].get("prefix", o["kind"]),
                          "width_m": round(o["width"], 2), "depth_m": round(o["depth"], 2),
                          "center_m": [round(v, 2) for v in o["center"]],
                          "sill": o.get("sill"), "head": o.get("head"), "fill": o.get("fill")} for o in an["ops"]]})
    top = levels[-1]
    T = top.get("elevation", 0) + top.get("height", 2.7)
    roofs = cfg.get("roofs", [{"type": "flat"}]) if pi >= 2 else []
    roofs_info = []
    by_name = {n: an for n, an in analyses}
    for rf in roofs:
        rf0 = rf
        ln = rf.get("level", analyses[-1][0])
        lvc = next((l for l in levels if l.get("name") == ln), top)
        Tl = lvc.get("elevation", 0) + lvc.get("height", 2.7)
        rf = dict(rf); rf.setdefault("wall_material", lvc.get("wall_material", cfg.get("wall_material", "Murs")))
        anl = by_name.get(ln, analyses[-1][1])
        fp_all = unary_union([an_["footprint"] for _, an_ in analyses])
        others = [zone_geom(r2) for r2 in roofs if r2 is not rf0 and zone_geom(r2) is not None]
        if others: rf["_clip"] = unary_union(others).intersection(fp_all)
        if anl["walls"] is not None:
            rf["_walls_region"] = unary_union([anl["walls"]] + [op["region"] for op in anl["ops"]])
        w = build_roof(rf, by_name.get(ln, analyses[-1][1])["footprint"], Tl, adder("Toit"),
                       ground=cfg.get("ground_level", 0.0))
        if w: report["warnings"].append(w)
        roofs_info.append({"type": rf.get("type", "flat"), "warning": w, "trims": rf.get("trims", True), "gutters": rf.get("gutters", True)})
    if pi >= 2:
        place_extra_openings(cfg, analyses, meshes, adder, overrides, report)
        if PENDING_CUTS:
            from trimesh import boolean as TB
            wall_mats = {k[1] for k in meshes if material_def(k[1], cfg.get("materials", {})).get("texture") in ("brick", "roughcast")}
            for key in [k for k in meshes if k[0] == "Toit" and k[1] in wall_mats]:
                new = []
                for m in meshes[key]:
                    for cut in PENDING_CUTS:
                        try: m = TB.difference([m, cut], engine="manifold")
                        except Exception: report["warnings"].append("arc : découpe impossible dans le mur sous toit")
                    new.append(m)
                meshes[key] = new
    site_info = None
    if cfg.get("site") and pi >= 3:
        fpu = unary_union([an["footprint"] for _, an in analyses] + [z["_geom"] for z in zones if z.get("_geom") is not None and z.get("footprint", True)])
        site = dict(cfg["site"]); site.setdefault("wall_material", cfg.get("wall_material", "Murs"))
        build_site(site, get_items, origin, fpu, adder("Abords"), report)
        site_info = {"features": report.get("site_features", 0)}
    # scène
    umats_ = {k: (dict(v, texture_file=os.path.join(base, v["texture_file"])) if isinstance(v, dict) and v.get("texture_file")
                  and not os.path.isabs(v["texture_file"]) else v) for k, v in cfg.get("materials", {}).items()}
    an_png = os.path.join(out_dir, "analyse_plans.png"); draw_analysis(analyses, an_png)
    hs = []
    for (lvn, mat), ms in meshes.items():
        for m_ in ms:
            try: hs.append(round(float(m_.bounds[1][2]), 2))
            except Exception: pass
    report["model_heights"] = sorted(set(hs))
    checks = verify(phase, analyses, levels, meshes, roofs_info, site_info, report)
    if phase != "final":   # phases de contrôle : pas d'export ni de rendu, seulement le plan analysé et les façades
        files = {"analyse": an_png}
        if cfg.get("sheets"):
            sheets = render_sheets(cfg, get_items, out_dir, analyses, origin, texts_cache); files["planches"] = [s_["file"] for s_ in sheets]
        if pi >= 1:
            ev = os.path.join(out_dir, f"facades_{phase}.png")
            sub = {k: v for k, v in meshes.items() if pi >= 3 or k[0] != "Abords"}
            tmp = os.path.join(out_dir, f"_phase_{phase}.glb"); build_scene(sub, umats_, out_dir).export(tmp)
            r_ = subprocess.run([sys.executable, os.path.abspath(__file__), "blender", "--glb", tmp, "--elevations", ev],
                                capture_output=True, text=True)
            if r_.returncode != 0 or not os.path.exists(ev):
                draw_elevations(sub, umats_, ev)
            files["facades"] = ev; files["glb_phase"] = tmp
            if cfg.get("sheets"):
                files["comparaisons"] = compare_sheets(sheets, ev, out_dir)
        report["phase"] = phase; report["files"] = files; report["origin_drawing_m"] = origin
        if cfg.get("geo"): report["orientation"] = facade_orientations(cfg["geo"])
        json.dump(report, open(os.path.join(out_dir, f"rapport_{phase}.json"), "w"), indent=1, ensure_ascii=False)
        print(f"=== PHASE {phase.upper()} : vérifications ===")
        for n_, m_ in checks: print(f"[{n_}] {m_}")
        print(json.dumps({"fichiers": files, "baies": [{"id": o["id"], "l": o["width"], "c": o["center"], "fill": o.get("fill"),
                          "allege": o.get("sill"), "linteau": o.get("head")} for l_ in report["levels"] for o in [
                          dict(id=x["id"], width=x["width_m"], center=x["center_m"], fill=x.get("fill"), sill=x.get("sill"), head=x.get("head"))
                          for x in l_["openings"]]]}, ensure_ascii=False)[:8000])
        return
    umats = {}
    for k, v in cfg.get("materials", {}).items():
        if isinstance(v, dict) and v.get("texture_file") and not os.path.isabs(v["texture_file"]):
            v = dict(v, texture_file=os.path.join(base, v["texture_file"]))
        umats[k] = v
    scene = build_scene(meshes, umats, out_dir)
    outs = cfg.get("outputs", ["glb", "obj", "dae", "fbx"])
    files = {}
    glb = os.path.join(out_dir, name + ".glb"); scene.export(glb); files["glb"] = glb
    if "obj" in outs:
        objdir = os.path.join(out_dir, "obj"); os.makedirs(objdir, exist_ok=True)
        p = os.path.join(objdir, name + ".obj")
        res = trimesh.exchange.obj.export_obj(scene, include_texture=True, mtl_name=name + ".mtl", return_texture=True)
        txt, tex = res if isinstance(res, tuple) else (res, {})
        open(p, "w").write(txt)
        for fn, data in tex.items(): open(os.path.join(objdir, fn), "wb").write(data)
        files["obj"] = p
    if "dae" in outs:
        p = os.path.join(out_dir, name + ".dae")
        try:
            open(p, "wb").write(trimesh.exchange.dae.export_collada(list(scene.dump())))
            files["dae"] = p
        except Exception as e:
            report["warnings"].append(f"export DAE impossible : {e}")
    want_b = [x for x in ("fbx", "blend") if x in outs]
    render = os.path.join(out_dir, "apercu_3d.png")
    cmd = [sys.executable, os.path.abspath(__file__), "blender", "--glb", glb, "--render", render]
    for x in want_b: cmd += [f"--{x}", os.path.join(out_dir, f"{name}.{x}")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0 and cfg.get("cameras"):
        cp = os.path.join(out_dir, "cameras.json"); json.dump(cfg["cameras"], open(cp, "w"))
        subprocess.run([sys.executable, os.path.abspath(__file__), "blender", "--glb", glb, "--render", render, "--cams", cp,
                        "--size", "960x540"], capture_output=True, text=True)
    if r.returncode == 0:
        for x in want_b: files[x] = os.path.join(out_dir, f"{name}.{x}")
        files["apercu_3d"] = render
    else:
        report["warnings"].append("Blender (bpy) indisponible : pas de FBX/BLEND/rendu. " + r.stderr[-400:])
    files["analyse"] = an_png
    ev = os.path.join(out_dir, "facades_final.png"); draw_elevations(meshes, umats, ev); files["facades"] = ev
    report["files"] = files; report["origin_drawing_m"] = origin
    if cfg.get("geo"): report["orientation"] = facade_orientations(cfg["geo"])
    tm = scene.dump(concatenate=True)
    ext = tm.bounds
    report["model_size_m"] = [round(float(ext[1][0] - ext[0][0]), 2), round(float(ext[1][2] - ext[0][2]), 2),
                              round(float(ext[1][1] - ext[0][1]), 2)]
    json.dump(report, open(os.path.join(out_dir, "rapport.json"), "w"), indent=1, ensure_ascii=False)
    print("=== PHASE FINAL : vérifications ===")
    for n_, m_ in checks: print(f"[{n_}] {m_}")
    print(json.dumps({k: v for k, v in report.items() if k != "verification"}, indent=1, ensure_ascii=False)[:12000])

# ----------------------------------------------------------------- blender
def clean_topology(objs, angle_deg=1.0):
    """Maillage propre à retravailler : les triangles d'un même plan sont fusionnés en quads et en faces planes
    (un mur = quelques faces, pas des centaines de triangles). Les arêtes vives, les matériaux et les UV sont gardés.
    Le GLB reste triangulé (le format l'impose) ; FBX et .blend gardent quads et n-gones (Lumion triangule de lui-même)."""
    import bpy, bmesh, math
    st = {"avant": 0, "apres": 0, "quads": 0, "tris": 0, "ngones": 0}
    for o in objs:
        me = o.data
        try:
            if me.has_custom_normals:
                with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
                    bpy.ops.mesh.customdata_custom_splitnormals_clear()
        except Exception: pass
        bm = bmesh.new(); bm.from_mesh(me); st["avant"] += len(bm.faces)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0005)
        bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(angle_deg), use_dissolve_boundaries=False,
                                 verts=bm.verts, edges=bm.edges, delimit={"MATERIAL", "UV"})
        tris = [f for f in bm.faces if len(f.verts) == 3]
        if tris:
            bmesh.ops.join_triangles(bm, faces=tris, angle_face_threshold=math.radians(angle_deg),
                                     angle_shape_threshold=math.radians(40), cmp_materials=True, cmp_uvs=True)
        for f in bm.faces:
            f.smooth = False; n = len(f.verts)
            st["quads" if n == 4 else "tris" if n == 3 else "ngones"] += 1
        st["apres"] += len(bm.faces)
        bm.to_mesh(me); bm.free(); me.update()
    print(json.dumps({"maillage": st}))
    return st

def cmd_blender(a):
    import bpy, mathutils
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=a.glb)
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for o in objs:
        for m in o.data.materials:
            if m and m.name.startswith("Vitrage"):
                try: m.surface_render_method = "BLENDED"
                except Exception: pass
    if not getattr(a, "tris", False):
        clean_topology(objs)
    if a.fbx:
        # réglages validés pour Lumion : textures incluses, Y haut, mètres, facettes
        bpy.ops.export_scene.fbx(filepath=a.fbx, use_selection=False, object_types={"MESH"},
                                 path_mode="COPY", embed_textures=True, axis_forward="-Z", axis_up="Y",
                                 apply_unit_scale=True, global_scale=1.0, mesh_smooth_type="FACE")
    if a.blend:
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=a.blend)
    if a.elevations:   # vues de façade orthogonales rapides (Workbench, ~3 s par vue)
        from PIL import Image, ImageDraw
        sc = bpy.context.scene; sc.render.engine = "BLENDER_WORKBENCH"
        sh = sc.display.shading; sh.light = "STUDIO"; sh.color_type = "TEXTURE"
        sh.background_type = "VIEWPORT"; sh.background_color = (1, 1, 1); sh.show_shadows = True
        try: sh.show_cavity = True
        except Exception: pass
        mn = mathutils.Vector((1e9,) * 3); mx = mathutils.Vector((-1e9,) * 3)
        frame = [o for o in objs if not o.name.startswith("Abords")] or objs
        for o in frame:
            for c in o.bound_box:
                w = o.matrix_world @ mathutils.Vector(c)
                mn = mathutils.Vector(map(min, mn, w)); mx = mathutils.Vector(map(max, mx, w))
        ctr = (mn + mx) / 2; H = mx.z - mn.z
        cd = bpy.data.cameras.new("E"); cd.type = "ORTHO"; cam = bpy.data.objects.new("E", cd); sc.collection.objects.link(cam); sc.camera = cam
        sc.render.resolution_x, sc.render.resolution_y = 1400, 700
        views = [("Façade avant (depuis y min)", (ctr.x, mn.y - 30, ctr.z), (math.pi / 2, 0, 0), mx.x - mn.x),
                 ("Façade arrière (depuis y max)", (ctr.x, mx.y + 30, ctr.z), (math.pi / 2, 0, math.pi), mx.x - mn.x),
                 ("Pignon gauche (depuis x min)", (mn.x - 30, ctr.y, ctr.z), (math.pi / 2, 0, -math.pi / 2), mx.y - mn.y),
                 ("Pignon droit (depuis x max)", (mx.x + 30, ctr.y, ctr.z), (math.pi / 2, 0, math.pi / 2), mx.y - mn.y)]
        tiles = []
        for k, (title, loc, rot, width) in enumerate(views):
            cam.location = loc; cam.rotation_euler = rot; cd.ortho_scale = max(width, 2 * H) * 1.08; cd.clip_end = 200
            p = f"{os.path.splitext(a.elevations)[0]}_{k}.png"; sc.render.filepath = p
            bpy.ops.render.render(write_still=True)
            im = Image.open(p).convert("RGB")
            try:
                from PIL import ImageFont
                import glob
                ft = ImageFont.truetype((glob.glob("/usr/share/fonts/**/DejaVuSans.ttf", recursive=True) or
                                         glob.glob("/usr/share/fonts/**/*.ttf", recursive=True))[0], 26)
            except Exception:
                ft = None
            ImageDraw.Draw(im).text((16, 12), title, fill=(0, 0, 0), font=ft); tiles.append(im)
        W_, H_ = tiles[0].size; sheet = Image.new("RGB", (W_ * 2, H_ * 2), "white")
        for k, im in enumerate(tiles): sheet.paste(im, ((k % 2) * W_, (k // 2) * H_))
        sheet.save(a.elevations)
        for k in range(4):
            try: os.remove(f"{os.path.splitext(a.elevations)[0]}_{k}.png")
            except OSError: pass
        return
    if getattr(a, "beauty", None):
        beauty_render(objs, a); return
    if a.render:
        sc = bpy.context.scene
        mn = mathutils.Vector((1e9,) * 3); mx = mathutils.Vector((-1e9,) * 3)
        frame = [o for o in objs if not o.name.startswith("Abords")] or objs
        for o in frame:
            for c in o.bound_box:
                w = o.matrix_world @ mathutils.Vector(c)
                mn = mathutils.Vector(map(min, mn, w)); mx = mathutils.Vector(map(max, mx, w))
        ctr = (mn + mx) / 2; size = (mx - mn).length
        bpy.ops.object.light_add(type="SUN", rotation=(math.radians(50), 0, math.radians(35)))
        bpy.context.object.data.energy = 3.5
        world = bpy.data.worlds.new("W"); sc.world = world; world.use_nodes = True
        world.node_tree.nodes["Background"].inputs[1].default_value = 0.9
        world.node_tree.nodes["Background"].inputs[0].default_value = (0.75, 0.85, 1.0, 1)
        bpy.ops.mesh.primitive_plane_add(size=size * 4, location=(ctr.x, ctr.y, mn.z - 0.01))
        cam_data = bpy.data.cameras.new("C"); cam = bpy.data.objects.new("C", cam_data)
        sc.collection.objects.link(cam); sc.camera = cam; cam_data.lens = 30
        sc.render.engine = "CYCLES"; sc.cycles.samples = a.samples; sc.cycles.device = "CPU"
        try: sc.cycles.use_denoising = a.samples >= 64
        except Exception: pass
        sc.render.resolution_x, sc.render.resolution_y = [int(v) for v in a.size.lower().split("x")]
        root, ext = os.path.splitext(a.render)
        if ext.lower() in (".jpg", ".jpeg"):
            sc.render.image_settings.file_format = "JPEG"; sc.render.image_settings.quality = 92
        if a.cams:   # caméras nommées (coordonnées maquette, Z haut) : bases pour Krea
            for c in json.load(open(a.cams)):
                cam.location = mathutils.Vector(c["pos"]); cam_data.lens = c.get("lens", 24)
                cam.rotation_euler = (mathutils.Vector(c["target"]) - cam.location).to_track_quat("-Z", "Y").to_euler()
                sc.render.filepath = f"{root}_{c['name']}{ext}"
                bpy.ops.render.render(write_still=True)
            return
        views = ((-0.9, -1.1, 0.45), (1.0, 0.9, 0.45), (-0.25, -1.0, 0.06))
        for k, (dx, dy, dz) in enumerate(views):
            f = 0.75 if k < 2 else 0.85
            cam.location = ctr + mathutils.Vector((dx * size * f, dy * size * f, size * dz))
            tgt = ctr if k < 2 else mathutils.Vector((ctr.x, ctr.y, mn.z + (mx.z - mn.z) * 0.45))
            cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
            sc.render.filepath = a.render if k == 0 else f"{root}_{k+1}{ext}"
            bpy.ops.render.render(write_still=True)

# ----------------------------------------------------------------- nord réel et soleil
# "geo": {"lat": 50.49, "lng": 3.76, "nord_plan": 12.0, "tz": "Europe/Brussels"}
#   nord_plan = rotation de la flèche du nord dans le dessin, en degrés, sens antihoraire, 0 = nord en haut du plan.
#   (c'est la rotation du bloc « nord » du DXF quand le bloc est dessiné pointant vers le haut)
def solar_position(lat, lng, when, tz="Europe/Brussels"):
    """Azimut (degrés depuis le nord géographique, sens horaire) et hauteur du soleil, algorithme NOAA (±0,1° en Europe).
    when : « 2026-06-21T16:00 » (heure locale de tz) ou datetime."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    dt = datetime.fromisoformat(when) if isinstance(when, str) else when
    if dt.tzinfo is None: dt = dt.replace(tzinfo=ZoneInfo(tz or "Europe/Brussels"))
    u = dt.astimezone(timezone.utc)
    jd = u.timestamp() / 86400 + 2440587.5; T = (jd - 2451545) / 36525
    r = math.radians
    L0 = (280.46646 + T * (36000.76983 + T * 0.0003032)) % 360
    Ma = 357.52911 + T * (35999.05029 - 0.0001537 * T)
    e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T)
    C = math.sin(r(Ma)) * (1.914602 - T * (0.004817 + 0.000014 * T)) + math.sin(r(2 * Ma)) * (0.019993 - 0.000101 * T) + math.sin(r(3 * Ma)) * 0.000289
    om = 125.04 - 1934.136 * T
    lam = L0 + C - 0.00569 - 0.00478 * math.sin(r(om))
    eps = 23 + (26 + (21.448 - T * (46.815 + T * (0.00059 - T * 0.001813))) / 60) / 60 + 0.00256 * math.cos(r(om))
    dec = math.asin(math.sin(r(eps)) * math.sin(r(lam)))
    y = math.tan(r(eps) / 2) ** 2
    eqt = 4 * math.degrees(y * math.sin(2 * r(L0)) - 2 * e * math.sin(r(Ma)) + 4 * e * y * math.sin(r(Ma)) * math.cos(2 * r(L0))
                           - 0.5 * y * y * math.sin(4 * r(L0)) - 1.25 * e * e * math.sin(2 * r(Ma)))
    tst = (u.hour * 60 + u.minute + u.second / 60 + eqt + 4 * lng) % 1440
    ha = r(tst / 4 - 180); la = r(lat)
    zen = math.acos(max(-1, min(1, math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))))
    az = (math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(la) - math.tan(dec) * math.cos(la))) + 180) % 360
    return round(az, 2), round(90 - math.degrees(zen), 2)

def sun_in_model(geo, when):
    """Soleil dans le repère de la maquette : azimut compté depuis +y en sens horaire (convention de --beauty), hauteur."""
    az, el = solar_position(geo["lat"], geo["lng"], when, geo.get("tz", "Europe/Brussels"))
    return round((az - geo.get("nord_plan", 0.0)) % 360, 2), el, az

def facade_orientations(geo):
    """Orientation géographique de chaque façade de la maquette (vers où elle regarde)."""
    n = geo.get("nord_plan", 0.0); names = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
    out = {}
    for f, a_model in (("avant", 180), ("arriere", 0), ("gauche", 270), ("droite", 90)):
        a = (a_model + n) % 360; out[f] = {"azimut": round(a, 1), "regarde_vers": names[int((a + 22.5) // 45) % 8]}
    return out

def beauty_render(objs, a):
    """Rendu soigné, gratuit (Cycles) : ciel et soleil physiques, caméra à hauteur d'yeux aux verticales droites
    (caméra horizontale + décentrement), étalonnage AgX, vitrages réfléchissants, pelouse procédurale."""
    import bpy, mathutils, math
    sc = bpy.context.scene
    mn = mathutils.Vector((1e9,) * 3); mx = mathutils.Vector((-1e9,) * 3)
    for o in [o for o in objs if not o.name.startswith("Abords")] or objs:
        for c in o.bound_box:
            w = o.matrix_world @ mathutils.Vector(c); mn = mathutils.Vector(map(min, mn, w)); mx = mathutils.Vector(map(max, mx, w))
    ctr = (mn + mx) / 2; size = (mx - mn).length
    B = json.load(open(a.beauty)) if a.beauty not in ("1", "oui", "yes") and os.path.exists(a.beauty) else {}
    if B.get("geo") and B.get("sun_time"):   # vrai soleil : date, heure, lieu et nord du plan
        az_m, el_d, _ = sun_in_model(B["geo"], B["sun_time"])
        B.setdefault("sun_azimuth", az_m); B.setdefault("sun_elevation", max(el_d, 2.0))
        print(json.dumps({"soleil": {"azimut_maquette": az_m, "hauteur": el_d, "moment": B["sun_time"]}}))
    az = math.radians(B.get("sun_azimuth", 118)); el = math.radians(B.get("sun_elevation", 24))
    transparent = bool(B.get("transparent"))
    # ciel physique
    world = bpy.data.worlds.new("Ciel"); sc.world = world; world.use_nodes = True; nt = world.node_tree
    sky = nt.nodes.new("ShaderNodeTexSky")
    try: sky.sky_type = "NISHITA"
    except Exception: pass
    for k_, v_ in (("sun_elevation", el), ("sun_rotation", az), ("altitude", 100.0), ("air_density", 1.0), ("dust_density", B.get("haze", 1.5)), ("ozone_density", 1.0)):
        try: setattr(sky, k_, v_)
        except Exception: pass
    bg = nt.nodes["Background"]; bg.inputs[1].default_value = B.get("sky_strength", 0.22)
    nt.links.new(sky.outputs[0], bg.inputs[0])
    # soleil net en plus du ciel (ombres franches)
    sun_d = bpy.data.lights.new("Soleil", "SUN"); sun_d.energy = B.get("sun_strength", 3.2); sun_d.angle = math.radians(0.6)
    sun = bpy.data.objects.new("Soleil", sun_d); sc.collection.objects.link(sun)
    # azimut compté depuis +y (le « nord » du plan), sens horaire : 180 = soleil face à la façade avant (côté y min)
    d = mathutils.Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    sun.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    # vitrages : verre clair réfléchissant
    for o in objs:
        for m in o.data.materials:
            if m and m.name.startswith("Vitrage") and m.use_nodes:
                bs = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                if bs:
                    for k_, v_ in (("Roughness", 0.02), ("IOR", 1.5), ("Alpha", 1.0), ("Transmission Weight", 0.0), ("Transmission", 0.0), ("Metallic", 0.0),
                                   ("Base Color", (0.015, 0.02, 0.025, 1))):
                        if k_ in bs.inputs:
                            for l_ in list(bs.inputs[k_].links): m.node_tree.links.remove(l_)
                            bs.inputs[k_].default_value = v_
                try: m.surface_render_method = "DITHERED"
                except Exception: pass
    # pelouse procédurale (si pas d'abords)
    for i_, pr in enumerate(B.get("proxies") or []):   # repères de mise en scène (volumes simples que Krea remplace)
        def _mat(nm, col):
            mt = bpy.data.materials.get(nm) or bpy.data.materials.new(nm); mt.use_nodes = True; mt.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*col, 1); return mt
        gx, gy, rot = pr["x"], pr["y"], math.radians(pr.get("r", 0)); parts = []
        zb = pr.get("z", 0) + (min(0.0, mn.z) if not any(o.name.startswith("Abords") for o in objs) else 0.0)   # posés sur le sol du rendu
        if pr["t"] == "arbre": parts = [("cyl", (0.18, 2.2), (0, 0, 1.1), (0.27, 0.17, 0.08)), ("sph", 1.8, (0, 0, 3.6), (0.18, 0.33, 0.1))]
        elif pr["t"] == "arbuste": parts = [("sph", 0.6, (0, 0, 0.55), (0.2, 0.38, 0.12))]
        elif pr["t"] == "haie": parts = [("box", (2, 0.6, 1.6), (0, 0, 0.8), (0.14, 0.28, 0.09))]
        elif pr["t"] == "voiture": parts = [("box", (4.4, 1.8, 0.8), (0, 0, 0.55), (0.3, 0.31, 0.33)), ("box", (2.4, 1.6, 0.65), (-0.2, 0, 1.3), (0.22, 0.23, 0.25))]
        elif pr["t"] == "personne": parts = [("cyl", (0.21, 1.45), (0, 0, 0.72), (0.3, 0.31, 0.33)), ("sph", 0.14, (0, 0, 1.6), (0.3, 0.31, 0.33))]
        elif pr["t"] == "velo": parts = [("box", (1.7, 0.12, 1.0), (0, 0, 0.5), (0.3, 0.31, 0.33))]
        for kind, dim, off, col in parts:
            ox, oy, oz = off; cx_, sx_ = math.cos(rot), math.sin(rot); px_, py_ = gx + ox * cx_ - oy * sx_, gy + ox * sx_ + oy * cx_
            if kind == "cyl": bpy.ops.mesh.primitive_cylinder_add(radius=dim[0], depth=dim[1], location=(px_, py_, zb + oz))
            elif kind == "sph": bpy.ops.mesh.primitive_uv_sphere_add(radius=dim, location=(px_, py_, zb + oz))
            else: bpy.ops.mesh.primitive_cube_add(size=1, location=(px_, py_, zb + oz)); bpy.context.object.scale = dim
            bpy.context.object.rotation_euler[2] = rot; bpy.context.object.data.materials.append(_mat(f"Repere_{pr['t']}", col))
    if transparent:   # incrustation dans une photo : fond transparent, le sol ne garde que les ombres
        sc.render.film_transparent = True
        sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_mode = "RGBA"
        for o in objs:
            if o.name.startswith("Abords") and any(m and re.match(r"(Pelouse|Voirie|Paves|Gravier)", m.name) for m in o.data.materials):
                o.hide_render = True
        bpy.ops.mesh.primitive_plane_add(size=size * 8, location=(ctr.x, ctr.y, mn.z - 0.01)); g = bpy.context.object
        g.is_shadow_catcher = True
    elif not any(o.name.startswith("Abords") for o in objs):
        bpy.ops.mesh.primitive_plane_add(size=size * 8, location=(ctr.x, ctr.y, mn.z - 0.02)); g = bpy.context.object
        gm = bpy.data.materials.new("Pelouse"); gm.use_nodes = True; gn = gm.node_tree; bs = gn.nodes["Principled BSDF"]
        noi = gn.nodes.new("ShaderNodeTexNoise"); noi.inputs["Scale"].default_value = 6.0; noi.inputs["Detail"].default_value = 8.0
        ramp = gn.nodes.new("ShaderNodeValToRGB"); ramp.color_ramp.elements[0].color = (0.018, 0.035, 0.008, 1); ramp.color_ramp.elements[1].color = (0.05, 0.08, 0.018, 1)
        gn.links.new(noi.outputs["Fac"], ramp.inputs["Fac"]); gn.links.new(ramp.outputs["Color"], bs.inputs["Base Color"])
        bs.inputs["Roughness"].default_value = 0.95
        n2 = gn.nodes.new("ShaderNodeTexNoise"); n2.inputs["Scale"].default_value = 400.0; bump = gn.nodes.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.4
        gn.links.new(n2.outputs["Fac"], bump.inputs["Height"]); gn.links.new(bump.outputs["Normal"], bs.inputs["Normal"])
        g.data.materials.append(gm)
    # caméra à hauteur d'yeux, horizontale, décentrée : verticales droites
    cam_d = bpy.data.cameras.new("Cam"); cam = bpy.data.objects.new("Cam", cam_d); sc.collection.objects.link(cam); sc.camera = cam
    cam_d.sensor_fit = "HORIZONTAL"; cam_d.sensor_width = 36
    W_, H_ = [int(v) for v in a.size.lower().split("x")]; sc.render.resolution_x, sc.render.resolution_y = W_, H_
    views = B.get("cameras") or [{"name": "rue", "pos": [ctr.x - size * 0.42, mn.y - size * 0.62, 1.6], "target": [ctr.x + size * 0.05, ctr.y, 1.6], "lens": 26}]
    eng = (getattr(a, "engine", None) or B.get("engine", "cycles")).lower()
    if eng == "eevee":   # rapide avec une carte graphique ; ici, sans GPU, il tourne en logiciel
        sc.render.engine = "BLENDER_EEVEE"
        try: sc.eevee.taa_render_samples = a.samples; sc.eevee.use_raytracing = True; sc.eevee.use_shadows = True
        except Exception: pass
    sc.render.engine = sc.render.engine if eng == "eevee" else "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = a.samples
    try: sc.cycles.use_denoising = True; sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception: pass
    sc.cycles.max_bounces = 6; sc.cycles.transparent_max_bounces = 6
    if B.get("qualite") == "express":   # base pour Krea : moins de rebonds, échantillonnage adaptatif, débruitage
        sc.cycles.max_bounces = 4; sc.cycles.diffuse_bounces = 2; sc.cycles.glossy_bounces = 2; sc.cycles.transmission_bounces = 4
        sc.cycles.use_adaptive_sampling = True; sc.cycles.adaptive_threshold = 0.05
        try: sc.render.use_persistent_data = True
        except Exception: pass
    try:
        sc.view_settings.view_transform = "AgX"; sc.view_settings.look = B.get("look", "AgX - Medium High Contrast")
    except Exception: pass
    sc.view_settings.exposure = B.get("exposure", -1.0)
    root, ext = os.path.splitext(a.render or "rendu.png")
    if transparent: ext = ".png"
    elif ext.lower() in (".jpg", ".jpeg"): sc.render.image_settings.file_format = "JPEG"; sc.render.image_settings.quality = 93
    if B.get("size"): sc.render.resolution_x, sc.render.resolution_y = [int(v) for v in str(B["size"]).lower().split("x")]
    for v in views:
        pos = mathutils.Vector(v["pos"]); tgt = mathutils.Vector(v["target"]); cam_d.lens = v.get("lens", 24)
        flat = mathutils.Vector((tgt.x - pos.x, tgt.y - pos.y, 0))
        if v.get("exact"):   # calage sur une photo : exactement la caméra de la visionneuse (inclinée si besoin, sans décentrement)
            cam.location = pos; cam.rotation_euler = (tgt - pos).to_track_quat("-Z", "Y").to_euler(); cam_d.shift_y = 0.0
            sc.render.filepath = f"{root}_{v['name']}{ext}"; bpy.ops.render.render(write_still=True); continue
        cam.location = pos; cam.rotation_euler = flat.to_track_quat("-Z", "Y").to_euler()   # horizontale : verticales droites
        # décentrement vertical : cadrer du sol au faîte sans incliner la caméra
        dist = flat.length or 1.0
        t_top = (mx.z + 0.6 - pos.z) / dist; t_bot = (mn.z - pos.z) / dist
        cam_d.shift_y = v.get("shift_y", (t_top + t_bot) / 2 * cam_d.lens / 36)
        sc.render.filepath = f"{root}_{v['name']}{ext}"
        bpy.ops.render.render(write_still=True)
    if B.get("masks"): _beauty_masks(sc, views, root, mn, mx, cam, cam_d)

def _beauty_masks(sc, views, root, mn, mx, cam, cam_d):
    """Même caméra, chaque matériau en aplat d'une couleur unique (sans ombre ni anticrénelage) : <base>_masks.png + _masks.json.
    Sert au contrôle et à la correction des rendus Krea (krea-check / krea-fix)."""
    import bpy, colorsys
    mats = sorted({m.name for o in bpy.data.objects if o.type == "MESH" for m in o.data.materials if m and not m.name.startswith("Repere_")})
    pal = {}
    for i, n in enumerate(mats):
        r, g, b = colorsys.hsv_to_rgb((i * 0.61803) % 1, 0.55 + 0.45 * ((i // 7) % 2), 0.95 - 0.35 * ((i // 3) % 2))
        pal[n] = [int(round(r * 255)), int(round(g * 255)), int(round(b * 255))]
    for m in bpy.data.materials:   # aplat émissif : Cycles à 1 échantillon, sans filtre, rapide et sans dépendre d'OpenGL
        c = pal.get(m.name, [0, 0, 0]); m.use_nodes = True; nt = m.node_tree
        for n in list(nt.nodes): nt.nodes.remove(n)
        em = nt.nodes.new("ShaderNodeEmission"); em.inputs["Color"].default_value = (*[((x / 255 + 0.055) / 1.055) ** 2.4 if x / 255 > 0.04045 else x / 255 / 12.92 for x in c], 1)
        em.inputs["Strength"].default_value = 1.0; out = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(em.outputs[0], out.inputs[0])
    for o in bpy.data.objects:   # ombre au sol : cachée (hors masque)
        if o.type == "MESH" and getattr(o, "is_shadow_catcher", False): o.hide_render = True
    sc.render.engine = "CYCLES"; sc.cycles.samples = 1; sc.cycles.use_denoising = False; sc.cycles.use_adaptive_sampling = False
    sc.cycles.max_bounces = 0; sc.cycles.pixel_filter_type = "BOX"; sc.cycles.filter_width = 0.01
    sc.render.film_transparent = False; sc.render.dither_intensity = 0
    sc.view_settings.view_transform = "Standard"; sc.view_settings.look = "None"; sc.view_settings.exposure = 0; sc.view_settings.gamma = 1
    if sc.world:
        sc.world.use_nodes = True
        for n in sc.world.node_tree.nodes:
            if n.type == "BACKGROUND": n.inputs["Strength"].default_value = 0.0
    sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_mode = "RGB"
    for v in views:   # la caméra du dernier rendu est encore en place quand il n'y a qu'une vue (cas des demandes Krea)
        sc.render.filepath = f"{root}_{v['name']}_masks.png"; bpy.ops.render.render(write_still=True)
        json.dump({"materials": pal}, open(f"{root}_{v['name']}_masks.json", "w"), ensure_ascii=False, indent=1)

# ----------------------------------------------------------------- visionneuse 3D (page artifact)
VIEWER_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>__TITLE__</title>
<style>
/* VOICE: atelier de maquettiste, calme et précis
   IDEA: la table de maquette — on tourne autour de la maison, les plans posés à côté, des notes épinglées
   PICTURE: la maquette 3D plein écran, rien devant ; outils au pouce, en bas
   COLOUR and TYPE: ciel clair / nuit ardoise, accent brique #b5452c, questions orange, notes bleues ; system-ui
   LAYOUT: barre d'outils basse unique, menus en feuilles, plans en demi-écran (bas sur téléphone, droite sur ordinateur) */
:root{color-scheme:light dark;--bg:light-dark(#e6edf2,#141a20);--ink:light-dark(#1b2127,#e7ebef);--bar:light-dark(rgba(255,255,255,.94),rgba(24,29,35,.94));--line:light-dark(#d2d9df,#2d353d);--acc:#b5452c;--q:#e8891a;--note:#2f6fd6;--tb:64px}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0;-webkit-tap-highlight-color:transparent}
html,body{margin:0;height:100%;overflow:hidden;background:var(--bg);color:var(--ink);font:15px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
#camBar{position:fixed;z-index:11;left:6px;right:6px;bottom:calc(6px + env(safe-area-inset-bottom));max-width:440px;margin:0 auto;padding:8px 10px;border-radius:14px;background:var(--bar);border:1px solid var(--line);box-shadow:0 10px 30px rgba(0,0,0,.22)}
.btnlink{display:inline-flex;align-items:center;min-height:40px;padding:0 12px;border-radius:10px;border:1px solid var(--line);color:inherit;text-decoration:none;font-weight:600;font-size:13px}
#camStrip{position:fixed;z-index:6;left:8px;right:62px;top:calc(56px + env(safe-area-inset-top));display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding:2px}
#camStrip button{flex:none;min-height:36px;padding:0 12px;border-radius:18px;border:1px solid var(--line);background:var(--bar);color:inherit;font:600 13px system-ui;box-shadow:0 2px 8px rgba(0,0,0,.12)}
#camStrip button.on{background:#c2410c;color:#fff;border-color:#c2410c}#camStrip button.add{border-style:dashed}#camBar .row{display:flex;gap:6px;align-items:center;margin-top:6px}#camBar .row:first-child{margin-top:0}#camBar .row button{min-height:42px;min-width:42px;padding:0 10px;border-radius:10px;border:1px solid var(--line);background:light-dark(#fff,#20262d);color:inherit;font:600 13.5px system-ui}#camBar .row button.pri{background:var(--note);border-color:var(--note);color:#fff}#camBar .row button.on{background:var(--acc);border-color:var(--acc);color:#fff}#camBar .lbl{font-size:12.5px;white-space:nowrap}
#camBar input[type=range],#sunBar input[type=range]{flex:1;min-height:36px}#fmtRow button{flex:none;min-height:34px!important;font-size:12.5px!important;border-radius:17px!important}
body.camon #layer{display:none}body.camon #toast{top:calc(104px + env(safe-area-inset-top));bottom:auto}
#frameG{position:fixed;left:50%;transform:translate(-50%,-50%);pointer-events:none;border:2px dashed #fff;box-shadow:0 0 0 9999px rgba(0,0,0,.35);z-index:3}
#frameG span{position:absolute;left:6px;top:6px;max-width:calc(100% - 12px);font:600 12.5px system-ui;color:#fff;background:rgba(0,0,0,.55);padding:3px 8px;border-radius:7px;z-index:2}
#stage{position:fixed;left:0;right:0;top:0;bottom:calc(var(--tb) + env(safe-area-inset-bottom));touch-action:none}
body.pan #stage{bottom:var(--pb)}body.camon #stage{top:calc(100px + env(safe-area-inset-top))}
#kAmb button{min-height:46px;font-size:13px;line-height:1.15;padding:2px 6px}
.sheet .kSum{font-size:13px;font-weight:600;margin:8px 0 2px}
.sheet .chips{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding-bottom:2px}.sheet .chips button{flex:none;border-radius:20px}
#bSun{position:fixed;z-index:5;top:calc(70px + env(safe-area-inset-top));right:10px;width:44px;height:44px;border-radius:50%;background:var(--bar);border:1px solid var(--line);font-size:20px;padding:0;cursor:pointer;color:var(--ink)}
#bSun.on{background:#f2b33d;border-color:#f2b33d}
#sunBar{position:fixed;z-index:12;left:6px;right:6px;max-width:440px;margin:0 auto;padding:8px 10px;border-radius:14px;background:var(--bar);border:1px solid var(--line);box-shadow:0 10px 30px rgba(0,0,0,.22)}
#sunBar .row{display:flex;gap:6px;align-items:center;margin-top:4px}#sunBar .row:first-child{margin-top:0}
#sunBar button{min-height:40px;padding:0 10px;border-radius:10px;border:1px solid var(--line);background:light-dark(#fff,#20262d);color:inherit;font:600 13px system-ui}#sunBar button.on{background:var(--acc);border-color:var(--acc);color:#fff}
#sunBar input[type=date]{font:inherit;font-size:14px;min-height:40px;border-radius:10px;border:1px solid var(--line);background:transparent;color:inherit;padding:0 6px;flex:1}
#stage canvas{display:block;width:100%;height:100%}
#title{position:fixed;top:calc(8px + env(safe-area-inset-top));left:10px;z-index:5;max-width:calc(100% - 76px);padding:5px 10px;border-radius:9px;background:var(--bar);border:1px solid var(--line);font-size:13px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#tb{position:fixed;left:0;right:0;bottom:0;z-index:9;display:flex;justify-content:center;gap:4px;padding:6px max(6px,env(safe-area-inset-left)) calc(6px + env(safe-area-inset-bottom));background:var(--bar);border-top:1px solid var(--line);backdrop-filter:blur(8px)}
#tb button{flex:1 1 0;max-width:110px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;min-height:52px;padding:4px 2px;border:0;border-radius:10px;background:transparent;color:var(--ink);font:inherit;font-size:11.5px;cursor:pointer;position:relative}
#tb button svg{width:22px;height:22px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
#tb button.on{background:light-dark(#f3e2dd,#3a2420);color:var(--acc)}
#tb button:disabled{opacity:.35}
#tb button:focus-visible,.sheet button:focus-visible{outline:2px solid var(--acc);outline-offset:1px}
.badge{position:absolute;top:3px;right:calc(50% - 22px);min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--note);color:#fff;font-size:11px;line-height:18px;font-weight:700}
.badge.q{background:var(--q)}
.sheet{position:fixed;z-index:10;left:6px;right:6px;bottom:calc(var(--tb) + 6px + env(safe-area-inset-bottom));max-width:440px;margin:0 auto;padding:10px 12px;max-height:46vh;overflow-y:auto;overscroll-behavior:contain;border-radius:14px;background:var(--bar);border:1px solid var(--line);box-shadow:0 10px 30px rgba(0,0,0,.22);display:none}
.sheet.open{display:block}
.sheet h2{font-size:13px;margin:0 0 6px;opacity:.8}.sheet h2+.grid,.sheet h2+.grid2{margin-bottom:2px}
.sheet .grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.sheet button{font:inherit;font-size:13.5px;min-height:42px;border-radius:10px;border:1px solid var(--line);background:light-dark(#fff,#20262d);color:var(--ink);cursor:pointer;padding:0 10px}
.sheet button.on{background:var(--acc);border-color:var(--acc);color:#fff}
.sheet button.pri{background:var(--note);border-color:var(--note);color:#fff}.sheet button:disabled{opacity:.4;cursor:default}
.sheet p{margin:0 0 10px;font-size:14.5px}
.sheet .row{display:flex;gap:6px;flex-wrap:wrap}.sheet .row button{flex:1}
.sheet textarea{width:100%;min-height:84px;font:inherit;font-size:16px;padding:8px;border-radius:10px;border:1px solid var(--line);background:light-dark(#fff,#1b2026);color:inherit;resize:vertical;margin-bottom:8px}
.where{font-size:12.5px;opacity:.75;margin-bottom:6px}
#toast{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(var(--tb) + 12px + env(safe-area-inset-bottom));z-index:30;max-width:calc(100% - 24px);padding:7px 12px;border-radius:10px;background:var(--bar);border:1px solid var(--line);font-size:13px;opacity:0;transition:opacity .25s;pointer-events:none}
#toast.show{opacity:1}
#load{position:fixed;inset:0;display:grid;place-items:center;z-index:4;font-size:16px}
#plans{position:fixed;z-index:6;display:none;flex-direction:column;background:light-dark(#fff,#1c2228)}
body.split #plans{display:flex;left:0;right:0;bottom:calc(var(--tb) + env(safe-area-inset-bottom));height:50%;border-top:1px solid var(--line)}
body.split #stage{bottom:calc(50% + var(--tb) / 2 + env(safe-area-inset-bottom) / 2)}
@media(min-width:901px){body.split #plans{top:0;left:auto;width:46%;height:auto;border-top:0;border-left:1px solid var(--line)}body.split #stage{right:46%;bottom:calc(var(--tb) + env(safe-area-inset-bottom))}}
#plans .bar{display:flex;gap:6px;align-items:center;padding:6px 8px;border-bottom:1px solid var(--line)}
#plans select{font:inherit;font-size:15px;min-height:40px;flex:1;border-radius:9px;border:1px solid var(--line);background:inherit;color:inherit;padding:0 8px}
#plans .bar button{font:inherit;font-size:13px;min-height:40px;border-radius:9px;border:1px solid var(--line);background:inherit;color:inherit;padding:0 10px}
#plans .bar button.on{background:var(--acc);border-color:var(--acc);color:#fff}
#sheetBox{position:relative;flex:1;overflow:hidden;touch-action:none;background:#fff}
#sheetBox img{position:absolute;left:0;top:0;transform-origin:0 0;user-select:none;-webkit-user-drag:none;max-width:none;pointer-events:none}
#sheetOv{display:none}#sheetBox.ov #sheetOv{display:block}
.mk{position:fixed;z-index:7;transform:translate(-50%,-50%);width:30px;height:30px;border-radius:50%;color:#fff;font:700 12.5px/26px system-ui,sans-serif;text-align:center;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.35);cursor:pointer;padding:0;display:none}
.mk.q{background:var(--q)}.mk.q.done{background:#5a8f4e}.mk.n{background:var(--note)}.mk.m{background:#7a4fb5;border-radius:8px}.mk.m.ok{background:#5a8f4e}
#mdList .it{display:flex;align-items:flex-start;gap:8px}#mdList .tx{flex:1}#mdList .tx small{display:block;margin-top:2px}#mdList .st{flex:none;border:0;border-radius:12px;padding:4px 9px;font:600 11.5px system-ui;min-height:30px;cursor:pointer;color:#fff;background:#7a4fb5}
#mdList .st.faite{background:#c58a1d}#mdList .st.validee{background:#5a8f4e}#mdList .st.question{background:var(--q)}#mdList .it.validee b{opacity:.6}
#pjDrive{display:flex;align-items:center;justify-content:center;min-height:44px;border-radius:12px;border:1px solid var(--line);color:var(--ink);text-decoration:none;font:600 14px system-ui;margin-bottom:8px}#pjDrive[hidden]{display:none}
#mtFi .fi{display:flex;gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid var(--line)}#mtFi .fi i{flex:none;width:46px;height:46px;border-radius:8px;background-size:cover;background-position:center;border:1px solid var(--line)}
#mtFi .fi div{flex:1;min-width:0}#mtFi .fi b{display:block;font-size:13.5px}#mtFi .fi small{opacity:.7}#mtFi .fi a{flex:none;font-size:13px;color:var(--acc,#b5452c);text-decoration:none;padding:6px 4px}
#mdList .cl{display:block;margin-top:3px;color:var(--q);font-size:12px}#mdMail{margin-top:8px;padding:8px;border:1px dashed var(--line);border-radius:10px}
body.client #bMod{display:none!important}
#compass{position:fixed;z-index:5;top:calc(8px + env(safe-area-inset-top));right:10px;width:44px;height:44px;border-radius:50%;background:var(--bar);border:1px solid var(--line);padding:0;cursor:pointer;color:var(--ink)}
#compass svg{width:100%;height:100%;display:block}#compass .n{fill:var(--acc)}
[hidden]{display:none!important}
body.client #bPlans,body.client #bNotes,body.client #fabSend,body.client #camStrip .add,body.client #galTabs button[data-t=cam],body.client #galTabs button[data-t=dem],body.client #galPdf,body.client #pdfBar,
body.client #lbAnn,body.client #lbSel,body.client #galBatch,body.client .tools,body.client #mViews .cutRow,body.client #intro,body.client #cKrea,body.client #cDel,body.client #cSave,body.client #fmtRow,body.client #cEye,body.client #cLens,body.client #cLv,body.client #cName,body.client #calRow,body.client #calInfo{display:none!important}
body.client #title::after{content:""}body.client #title{cursor:default}
#clientTag{position:fixed;z-index:5;left:10px;top:calc(46px + env(safe-area-inset-top));font:600 11.5px system-ui;background:var(--acc);color:#fff;border-radius:9px;padding:3px 9px;display:none}body.client #clientTag{display:block}
body.client #camStrip{top:calc(74px + env(safe-area-inset-top))}
body.pan #toast{top:calc(110px + env(safe-area-inset-top));bottom:auto}
.sheet button.on,#camBar .row button.on,#sunBar button.on,#gal header button.on,#galSub button.on,#plans .bar button.on{background:light-dark(#fbebe5,#3a2620)!important;border-color:var(--acc)!important;color:var(--ink)!important;box-shadow:inset 0 0 0 1px var(--acc)}
#fabSend{position:fixed;z-index:9;right:12px;bottom:calc(var(--tb) + 12px + env(safe-area-inset-bottom));display:flex;align-items:center;gap:8px;min-height:50px;padding:0 16px 0 14px;border:0;border-radius:25px;background:var(--note);color:#fff;font:700 14px system-ui;box-shadow:0 6px 18px rgba(0,0,0,.28);cursor:pointer}
#fabSend svg{width:20px;height:20px;fill:none;stroke:#fff;stroke-width:2}#fabSend b{background:#fff;color:var(--note);border-radius:11px;min-width:22px;height:22px;line-height:22px;font-size:12px;text-align:center;padding:0 5px}
body.pan #fabSend,body.pan #fabNote{bottom:calc(var(--pb) + 10px)}
#fabNote{position:fixed;z-index:9;left:12px;bottom:calc(var(--tb) + 12px + env(safe-area-inset-bottom));display:flex;align-items:center;gap:7px;min-height:46px;padding:0 15px 0 12px;border:1px solid var(--line);border-radius:23px;background:var(--bar);color:var(--ink);font:700 13.5px system-ui;box-shadow:0 6px 18px rgba(0,0,0,.18);cursor:pointer}
#fabNote svg{width:20px;height:20px;fill:none;stroke:var(--acc);stroke-width:2}#fabNote.on{background:var(--acc);border-color:var(--acc);color:#fff}#fabNote.on svg{stroke:#fff}
body.client #fabNote,body.split #fabNote{display:none}body.galon #fabNote,body.galon #fabSend{display:none}
#pdfBar{display:flex;gap:6px;align-items:center;padding:8px 10px;background:light-dark(#eef3fb,#1c2533);border-bottom:1px solid var(--line);font-size:13px}#pdfBar span{flex:1}
#pdfBar select{font:inherit;min-height:38px;border-radius:10px;border:1px solid var(--line);background:inherit;color:inherit}#pdfBar button.pri{background:var(--note);border-color:var(--note);color:#fff}
#galBody figure.sel{outline:3px solid var(--note);outline-offset:-3px}#galBody figure .ck{position:absolute;top:6px;right:6px;width:26px;height:26px;border-radius:50%;background:rgba(0,0,0,.45);color:#fff;font:700 15px/26px system-ui;text-align:center}
#galBody figure.sel .ck{background:var(--note)}
#galSub{display:flex;align-items:center;gap:8px;padding:6px 10px;border-bottom:1px solid var(--line);flex-wrap:wrap}
#galSub .seg{display:flex;border:1px solid var(--line);border-radius:20px;overflow:hidden}#gal #galSub .seg button{border:0;border-radius:0;min-height:36px;background:transparent}#gal #galSub .seg button+button{border-left:1px solid var(--line)}
#gal #galSub .seg button.on{background:var(--acc);color:#fff;box-shadow:none!important}
#galSub select{font:600 13px system-ui;min-height:38px;border-radius:20px;border:1px solid var(--line);background:light-dark(#fff,#20262d);color:var(--ink);padding:0 10px;max-width:46vw}
#galSub .gz{display:flex;align-items:center;gap:4px;font-size:14px}#galSub .gz input{width:110px}#galT{flex:1;min-width:0;text-align:right;font-size:12.5px;opacity:.7;white-space:nowrap;overflow:hidden}#galPdf{margin-left:auto}@media(max-width:600px){#galT{display:none}}
#demN:not(:empty){margin-left:6px;background:var(--note);color:#fff;border-radius:9px;padding:0 6px;font-size:11px}
.lst{display:flex;flex-direction:column;gap:8px}.lst .it{display:flex;gap:10px;align-items:center;padding:10px;border:1px solid var(--line);border-radius:12px;background:light-dark(#fff,#1d2329)}
.lst .it .tx{flex:1;min-width:0}.lst .it .tx b{display:block;font-size:14px}.lst .it .tx small{display:block;font-size:12px;opacity:.7;overflow:hidden;text-overflow:ellipsis}
.lst .it img{width:64px;height:40px;object-fit:cover;border-radius:6px;flex:none}.st{font:700 11px system-ui;padding:3px 8px;border-radius:9px;white-space:nowrap}
.st.envoyee{background:#e8eef8;color:#2a4f8f}.st.en_cours{background:#fdf0d5;color:#8a5a00}.st.faite{background:#e3f1df;color:#2f6b27}.st.probleme{background:#f9e1dc;color:#9b2c1c}
#ntList .it,#sList .it{cursor:pointer;display:flex;align-items:center;gap:8px}#ntList .tx,#sList .tx{flex:1;min-width:0}#ntList .tx b,#ntList .tx small,#sList .tx b,#sList .tx small{display:block}#ntList .tx small,#sList .tx small{font-size:12px;opacity:.7}#sList{display:flex;flex-direction:column;gap:6px;max-height:40vh;overflow:auto;margin-bottom:8px}#sList .it{padding:8px 10px;border:1px solid var(--line);border-radius:12px}
.it .rm{flex:none;min-width:40px;min-height:40px;border-radius:50%;border:1px solid var(--line);background:transparent;color:inherit;font:600 16px system-ui;cursor:pointer}
a.chatBtn{display:flex;align-items:center;justify-content:center;min-height:44px;margin-top:8px;border-radius:12px;border:1px solid var(--line);color:inherit;text-decoration:none;font:600 14px system-ui;flex:1}a.chatBtn.pri{background:var(--note);border-color:var(--note);color:#fff;margin-top:0}.hint{position:fixed;z-index:4;font:600 10.5px system-ui;color:var(--ink);opacity:.75;right:10px;width:44px;text-align:center;pointer-events:none}
.sw{display:flex;flex-wrap:wrap;gap:6px}.sw button{width:auto!important;min-height:38px!important;padding:0 10px 0 6px!important;display:flex;align-items:center;gap:6px;font-size:12.5px!important;border-radius:19px!important}
.sw i{width:24px;height:24px;border-radius:50%;border:1px solid rgba(0,0,0,.2);flex:none}#mMat{max-height:50vh}
.dimL{position:fixed;z-index:4;transform:translate(-50%,-50%);font:700 12px system-ui;color:#1b2127;background:rgba(255,255,255,.92);border:1px solid #c94a2e;border-radius:6px;padding:1px 6px;pointer-events:none;white-space:nowrap}
#intro{position:fixed;inset:0;z-index:45;background:rgba(10,14,18,.55);display:flex;align-items:flex-end;justify-content:center;padding:16px 12px calc(var(--tb) + 16px)}
#intro .card{max-width:420px;width:100%;background:var(--bar);color:var(--ink);border-radius:16px;padding:16px;box-shadow:0 12px 40px rgba(0,0,0,.35)}
#intro .card b{display:block;font-size:16px;margin-bottom:6px}#intro .card p{margin:0 0 12px;font-size:14.5px;line-height:1.45}
#intro .dots{display:flex;gap:6px;margin-bottom:10px}#intro .dots i{width:7px;height:7px;border-radius:50%;background:var(--line)}#intro .dots i.on{background:var(--acc)}
#intro .row{display:flex;gap:8px}#intro button{flex:1;min-height:44px;border-radius:12px;border:1px solid var(--line);background:transparent;color:inherit;font:600 14px system-ui}#intro button.pri{background:var(--note);border-color:var(--note);color:#fff}
#gal{position:fixed;left:0;right:0;top:0;bottom:calc(var(--tb) + env(safe-area-inset-bottom));z-index:8;background:var(--bg,light-dark(#f4f5f6,#14171b));display:flex;flex-direction:column}
#gal header{display:flex;align-items:center;gap:8px;padding:calc(10px + env(safe-area-inset-top)) 10px 8px;border-bottom:1px solid var(--line);background:var(--bar)}
#gal header b{font-size:15px;white-space:nowrap}#gal header .chips{flex:1;display:flex;gap:6px;min-width:0}#gal header .chips button{flex:1 1 0;min-width:0;padding:0 6px;white-space:nowrap;position:relative}#gal header #demN:not(:empty){position:absolute;top:-6px;right:-2px;margin:0;min-width:18px;height:18px;line-height:18px;padding:0 5px;border-radius:9px;box-sizing:border-box}#galX{flex:none}@media(max-width:560px){#gal header>b{display:none}#gal header .chips{gap:4px}#gal header .chips button{font-size:12.5px}}
#gal button{font:600 13px system-ui;min-height:40px;padding:0 12px;border-radius:20px;border:1px solid var(--line);background:light-dark(#fff,#20262d);color:var(--ink);flex:none;cursor:pointer}
#gal button.on{background:var(--acc);border-color:var(--acc);color:#fff}
#galBody{flex:1;overflow-y:auto;padding:10px 10px calc(20px + env(safe-area-inset-bottom))}
#galBody h3{display:flex;align-items:center;gap:8px;font-size:14px;margin:14px 2px 8px}#galBody h3 span{flex:1}
#galBody .gg{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(var(--gz,200px),100%),1fr));gap:10px}
#galBody figure{margin:0;border-radius:10px;overflow:hidden;background:light-dark(#fff,#1d2329);border:1px solid var(--line);position:relative;cursor:pointer;display:flex;flex-direction:column}
#galBody figure:hover{border-color:var(--acc)}#galBody h3{position:sticky;top:-10px;z-index:1;background:var(--bg,light-dark(#f4f5f6,#14171b));padding:6px 0}
#galBody figure img{display:block;width:100%;aspect-ratio:16/10;object-fit:cover}
#galBody figcaption{padding:6px 8px 8px;font:12.5px/1.35 system-ui;color:var(--ink)}
#galBody figcaption b{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-weight:600}
#galBody figcaption .m{display:flex;gap:5px;align-items:center;margin-top:4px;flex-wrap:wrap;font-size:11.5px;opacity:.85}
#galBody figcaption i{font-style:normal;background:light-dark(#e9edf0,#2a323a);padding:1px 7px;border-radius:9px;font-weight:600}#galBody figcaption i.k{background:#b8452c;color:#fff}
#galBody .empty{padding:40px 16px;text-align:center;opacity:.75;font-size:14px;line-height:1.5}
#lb{position:fixed;inset:0;z-index:35;background:#000;display:flex;flex-direction:column;touch-action:pan-y}
#lbStage{flex:1;position:relative;overflow:hidden}#lbStage img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
#lbCmp{position:absolute;inset:0}#lbLine{position:absolute;top:0;bottom:0;width:2px;background:#fff;box-shadow:0 0 4px #000}
#annC{position:absolute;touch-action:none;cursor:crosshair}#annBar{padding:8px 10px calc(8px + env(safe-area-inset-bottom));background:#111;color:#eee}
#annBar .row{display:flex;gap:6px;margin-top:4px}#annBar button{flex:1;min-height:42px;border-radius:10px;border:1px solid #444;background:#222;color:#eee;font:600 14px system-ui}#annBar button.on{outline:2px solid #fff}
#lb.ann #lbBar{display:none}
#lbBar{padding:8px 10px calc(8px + env(safe-area-inset-bottom));background:#111;color:#eee;max-height:52vh;overflow:auto}
#lbCtl{border:1px solid #333;border-radius:10px;padding:6px 8px;margin-bottom:6px}#lbCtlH{font:600 13px system-ui;margin-bottom:4px}#lbCtlH .v{font-weight:400;opacity:.8}
#lbCtlL .r{display:flex;align-items:center;gap:8px;padding:5px 2px;border-radius:8px;cursor:pointer;font-size:13px}#lbCtlL .r.sel{background:#3a2a10;outline:1px solid #c58a1d}
#lbCtlL .r i{flex:none;width:18px;height:18px;border-radius:4px;border:1px solid #555}#lbCtlL .r span{flex:1;min-width:0}#lbCtlL .r em{font-style:normal;opacity:.7;font-size:12px}
#lbCtlV{color:#bbb;margin:4px 0}#lbCtlN{flex:1;min-height:40px;border-radius:10px;border:1px solid #444;background:#1b1b1b;color:#eee;padding:0 10px;font:14px system-ui}#lbInfo{font-size:13px;margin-bottom:6px}
#lbBar .row{display:flex;gap:6px;align-items:center;margin-top:4px}#lbBar .row input{flex:1}#lbBar .row span{font-size:12px}
#lbBar button{flex:1;min-height:42px;border-radius:10px;border:1px solid #444;background:#222;color:#eee;font:600 13px system-ui}#lbBar button.on{background:var(--acc);border-color:var(--acc)}
#calMk .pm{position:absolute;transform:translate(-50%,-50%);width:22px;height:22px;border-radius:50%;border:2px solid #fff;font:700 11px/18px system-ui;color:#fff;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.5)}
#calMk .pm.m{background:#2f6fd6}#calMk .pm.p{background:#e8891a;border-radius:4px}#calMk .pm.wait{animation:blink 1s infinite}
@keyframes blink{50%{opacity:.35}}
#loupe{position:fixed;z-index:40;width:128px;height:128px;border-radius:50%;border:3px solid #fff;box-shadow:0 4px 16px rgba(0,0,0,.45);overflow:hidden;pointer-events:none;background:#000 no-repeat}
#loupe div{position:absolute;left:50%;top:50%;width:22px;height:22px;margin:-11px 0 0 -11px;border:2px solid #e8891a;border-radius:50%}
#loupe div::before,#loupe div::after{content:"";position:absolute;background:#e8891a}#loupe div::before{left:9px;top:-8px;width:2px;height:34px}#loupe div::after{top:9px;left:-8px;height:2px;width:34px}@media(prefers-reduced-motion:reduce){#calMk .pm.wait{animation:none}}
body.krea #camBar,body.krea #sunBar{display:none}
#mKrea,#mBatch{max-height:62vh}
#homeBtn{position:fixed;z-index:6;left:10px;top:calc(8px + env(safe-area-inset-top));display:flex;align-items:center;gap:5px;height:36px;padding:0 11px 0 9px;border-radius:18px;border:1px solid var(--line);background:var(--bar);color:var(--ink);font:700 13px system-ui;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.12)}
#homeBtn svg{width:18px;height:18px;fill:none;stroke:var(--acc);stroke-width:2.2;stroke-linejoin:round}
body.atelier #title{left:112px;max-width:calc(100% - 178px)}
body.atelier #title{cursor:pointer}body.atelier #title::after{content:" ▾";opacity:.6}
#pjList button{display:flex;flex-direction:column;align-items:flex-start;width:100%;text-align:left;margin-bottom:6px;padding:8px 12px;min-height:54px}
#pjList button small{font-weight:400;opacity:.7;font-size:12px}#pjList button.on{border-color:var(--acc);box-shadow:inset 0 0 0 1px var(--acc)}#bCams button{font-size:13px}
.micw{position:relative}.micw textarea{padding-right:52px}
.mic{position:absolute;right:6px;top:6px;width:42px;height:42px;min-height:42px!important;padding:0!important;border-radius:50%!important;font-size:19px!important;flex:none}
.mic.rec{background:#d23b2a!important;border-color:#d23b2a!important;color:#fff!important;animation:blink 1.2s infinite}
.micp{font-size:12.5px;font-style:italic;opacity:.7;margin:2px 2px 4px}.mictip{font-size:12px;opacity:.65;margin:2px 2px 6px}
#frameImg{position:absolute;inset:0;width:100%;height:100%;object-fit:fill;opacity:.5;display:none}
#frameG.img #frameImg{display:block}
#sunLbl{font-size:12px;opacity:.8;margin-top:3px;line-height:1.3}
.sheet .grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
.sheet select{font:inherit;font-size:15px;min-height:44px;width:100%;border-radius:10px;border:1px solid var(--line);background:inherit;color:inherit;padding:0 8px}
.sheet .small{font-size:12.5px;opacity:.75;margin:6px 0}
@media(prefers-reduced-motion:reduce){#toast{transition:none}}
</style>
</head>
<body>
<div id="stage"></div>
<div id="frameG" hidden><img id="frameImg" alt=""><span id="frameT">Cadre du rendu (16:10)</span><div id="calMk"></div></div><div id="loupe" hidden><div></div></div>
<button id="bSun" aria-label="Soleil">☀</button>
<div id="sunBar" hidden>
  <div class="row"><input type="date" id="sunDate" aria-label="Date"><button id="sunNow">Maintenant</button><button id="sunNeutral" title="Revenir à la lumière neutre">Neutre</button><button id="sunClose" aria-label="Fermer">✕</button></div>
  <div class="row"><button id="sunPlay" aria-label="Animer la journée" style="min-width:42px">▶</button><b id="sunH" style="width:54px;font-size:13px">15 h 00</b><input type="range" id="sunHr" min="5" max="22" step="0.25" value="15" aria-label="Heure"></div>
  <div id="sunLbl"></div></div>
<div class="hint" style="top:calc(116px + env(safe-area-inset-top))">Soleil</div><div class="hint" style="top:calc(54px + env(safe-area-inset-top))" id="hintN">Nord</div>
<div id="clientTag">Présentation</div>
<button id="homeBtn" aria-label="Accueil de l'Atelier" hidden><svg viewBox="0 0 24 24"><path d="M3 11l9-7 9 7"/><path d="M5 10v10h5v-6h4v6h5V10"/></svg><span>Accueil</span></button>
<div id="intro" hidden><div class="card"><div class="dots" id="inDots"></div><b id="inT"></b><p id="inP"></p><div class="row"><button id="inSkip">Passer</button><button id="inNext" class="pri">Suivant</button></div></div></div>
<button id="compass" aria-label="Boussole : orientation du projet"><svg viewBox="-22 -22 44 44"><g id="needle"><path class="n" d="M0-17l5 15H-5z"/><path d="M0 17l5-15H-5z" fill="currentColor" opacity=".35"/><text y="-6" text-anchor="middle" font-size="7" font-weight="700" fill="#fff" font-family="system-ui">N</text></g></svg></button>
<div id="title">__TITLE__</div>
<div id="load">Chargement de la maquette…</div>
<div id="layer"></div>
<aside id="plans"><div class="bar"><select id="sheetSel" aria-label="Planche"></select><button id="sOv" title="Superposer ce que Claude a reconnu">Ma lecture</button><button id="sFit">Ajuster</button></div><div id="sheetBox"><img id="sheetImg" alt="Planche du DXF"><img id="sheetOv" alt=""></div></aside>

<div class="sheet" id="mViews"><h2>Vues</h2><div class="chips">
  <button data-v="3d">3D</button><button data-v="avant">Avant</button><button data-v="arriere">Arrière</button>
  <button data-v="gauche">Gauche</button><button data-v="droite">Droite</button><button data-v="dessus">Dessus</button></div>
  <h2 style="margin-top:10px">Afficher</h2><div class="grid">
  <button id="tRoof" class="on">Toiture</button><button id="tSite" class="on">Abords</button><button id="tGlass" class="on">Vitrages</button></div>
  <div class="grid2" style="margin-top:6px"><button id="tDims">📏 Cotes</button><button id="tOrtho">📐 Vue orthographique</button></div>
  <div id="saveBox" style="margin-top:12px;display:none;gap:8px;flex-wrap:wrap"></div>
  <div id="verBox" hidden><h2 style="margin-top:12px">Versions du projet</h2><div class="grid" id="verGrid"></div></div>
  <div class="tools"><h2 style="margin-top:10px">Outils</h2><div class="grid">
  <button id="tCutH">Coupe horizontale</button><button id="tCutV">Coupe verticale</button><button id="tMeas">Mesurer</button></div>
  <div class="row" style="margin-top:6px"><button id="tMat">🎨 Essayer des matériaux</button><button id="tShot">📷 Image de la vue</button></div>
  <div class="row" style="margin-top:6px"><button id="tProps">🌳 Mise en scène (arbres, voitures, personnes)</button></div>
  <div class="row" style="margin-top:6px"><button id="tBatch">🎬 Rendus en lot (plusieurs caméras et versions)</button></div>
  <div class="row" style="margin-top:6px"><button id="tClient">🤝 Lien de présentation pour le client</button></div></div>

  <input type="range" id="cutR" min="0" max="1000" value="300" hidden style="width:100%;margin-top:10px" aria-label="Position de la coupe"></div>

<div class="sheet" id="mQ" role="dialog"><h2 id="qT"></h2><p id="qX"></p>
  <div class="row"><button id="qAns" class="pri">Répondre</button><button id="qPrev" aria-label="Question précédente">◀</button><button id="qNext" aria-label="Question suivante">▶</button><button id="qClose">Fermer</button></div></div>

<div class="sheet" id="mNote" role="dialog"><h2 id="nT">Nouveau commentaire</h2><div class="where" id="nW"></div>
  <textarea id="nX" placeholder="Votre remarque à cet endroit…"></textarea>
  <div class="row"><button id="nOk" class="pri">Ajouter</button><button id="nDel">Supprimer</button><button id="nCancel">Annuler</button></div></div>

<div class="sheet" id="mKrea" role="dialog"><h2 id="kT">Rendu Krea</h2>
  <div class="grid2"><button id="kModeB" class="on">Bâtiment seul</button><button id="kModeP">Dans une photo</button></div>
  <div id="kPhotoBox" hidden style="margin-top:8px"><div class="small" id="kNoPhoto" hidden>Aucune photo dans cette visionneuse. Envoie-moi ta photo dans la conversation : je cale la caméra dessus et je l'ajoute ici.</div><select id="kPhoto" aria-label="Photo"></select>
    <div class="row" style="margin-top:6px"><button id="kCalib">Caler la caméra sur la photo</button></div><div class="small" id="kCalibInfo"></div></div>
  <h2 style="margin-top:10px">Ambiance</h2><div class="grid" id="kAmb"></div>
  <div class="small" id="kSun"></div><div class="kSum" id="kSum"></div>
  <textarea id="kNote" placeholder="Remarque (facultatif) : haie taillée devant, voiture dans l'allée…" style="min-height:46px;margin-bottom:4px"></textarea>
  <div class="small">Une image = des crédits Krea. La base Blender est faite en mode express (rapide, Krea repeint tout). Le rendu arrive dans la conversation et sous la caméra.</div>
  <div class="row" style="position:sticky;bottom:-10px;background:var(--bar);padding:6px 0 2px"><button id="kOk" class="pri">Demander le rendu</button><button id="kCancel">Annuler</button></div></div>

<div class="sheet" id="mBatch" role="dialog"><h2 style="font-size:14px;opacity:1">🎬 Rendus en lot</h2>
  <h2>Caméras <button id="bAllC" style="min-height:30px;font-size:12px;margin-left:6px;padding:0 8px">Toutes</button></h2><div class="grid2" id="bCams"></div>
  <div id="bVerBox"><h2 style="margin-top:10px">Versions du projet</h2><div class="grid" id="bVers"></div></div>
  <h2 style="margin-top:10px">Rendu</h2><div class="grid2"><button id="bTypeB">Blender seul (gratuit)</button><button id="bTypeK" class="on">Blender + Krea</button></div>
  <div id="bQBox" hidden><h2 style="margin-top:10px">Qualité Blender</h2><div class="grid2"><button id="bQx">⚡ Express (~10 s/vue)</button><button id="bQf" class="on">Finale (plus lent)</button></div></div>
  <div id="bKBox"><h2 style="margin-top:10px">Ambiance Krea</h2><div class="grid" id="bAmb"></div>
    <div class="row" style="margin-top:6px"><button id="bPhoto" class="on">📷 Dans la photo quand la caméra est calée</button></div></div>
  <div class="small" id="btSun"></div>
  <textarea id="btNote" placeholder="Remarque pour tous les rendus (facultatif)" style="min-height:44px;margin-bottom:4px"></textarea>
  <div class="kSum" id="bSum"></div>
  <div class="row" style="position:sticky;bottom:-10px;background:var(--bar);padding:6px 0 2px"><button id="bOk" class="pri">Demander</button><button id="bCancel">Annuler</button></div></div>

<div class="sheet" id="mNotes" role="dialog"><h2 style="font-size:14px;opacity:1">Notes pour Claude</h2>
  <div class="grid2"><button id="ntAdd" class="pri">📍 Commenter un endroit</button><button id="ntQ">❓ Ses questions <span id="ntQn"></span></button></div>
  <h2 style="margin-top:10px" id="ntH">Vos notes pas encore envoyées</h2><div id="ntList"></div>
  <div class="row"><button id="ntSend" class="pri">Envoyer à Claude</button><button id="ntClear" hidden>Tout retirer</button></div>
  <a id="ntChat" class="chatBtn" target="_blank" rel="noopener" hidden>💬 Ouvrir la discussion du projet</a></div>

<div class="sheet" id="mMod" role="dialog"><h2 style="font-size:14px;opacity:1">✉️ Modifications demandées</h2>
  <div class="small" id="mdEmpty">Aucune modification pour l'instant. Quand un client ou un bureau d'études vous écrit, transmettez-moi le mail : je le découpe en modifications à suivre ici.</div>
  <div id="mdList"></div>
  <div class="row" style="margin-top:8px"><button id="mdOpen" class="pri">✉️ Me transmettre un mail</button></div>
  <div id="mdMail" hidden>
    <div class="small">Copiez le texte du mail (dans Mail ou Gmail : appui long → Tout sélectionner → Copier) et collez-le ici. Ou dictez-le.</div>
    <textarea id="mdX" placeholder="Collez le texte du mail…" style="min-height:110px"></textarea>
    <div class="small" style="margin-top:6px">Ou bien, s'il est dans votre Gmail, dites-moi comment le trouver :</div>
    <input id="mdG" placeholder="Expéditeur ou objet (ex. : Dupont, modifs façade)" style="width:100%;box-sizing:border-box;min-height:40px;border:1px solid var(--line);border-radius:9px;padding:0 10px;background:transparent;color:inherit;font:inherit">
    <div class="row" style="position:sticky;bottom:-10px;background:var(--bar);padding:6px 0 2px;margin-top:8px"><button id="mdSend" class="pri">Envoyer à Claude</button><button id="mdCancel">Annuler</button></div></div></div>

<div class="sheet" id="mMat" role="dialog"><div id="mtFiBox" hidden><h2 style="font-size:14px;opacity:1">Matériaux de la version</h2><div id="mtFi"></div></div>
  <h2 style="font-size:14px;opacity:1" id="mtT">Essai de matériaux</h2>
  <div class="small" id="mtHelp">Touchez un mur, un châssis, le toit… sur la maquette pour changer sa teinte.</div>
  <div id="mtPick" hidden><div class="small" id="mtCur"></div><h2 style="margin-top:6px" id="mtPalH">Palette du projet</h2><div class="sw" id="mtPal"></div>
    <h2 style="margin-top:8px" id="mtStdH">Teintes courantes</h2><div class="sw" id="mtStd"></div>
    <div class="row" style="margin-top:6px"><label style="flex:1;font-size:13px">Autre teinte <input type="color" id="mtColor" style="vertical-align:middle;width:46px;height:34px;border:0;background:none"></label><button id="mtReset1">↺ Cet élément</button></div></div>
  <h2 style="margin-top:10px">Essai en cours</h2><div id="mtList" class="small">Rien de changé pour l'instant.</div>
  <div class="row"><button id="mtCmp">👁 Original</button><button id="mtAll">↺ Tout annuler</button></div>
  <div class="row" style="position:sticky;bottom:-10px;background:var(--bar);padding:6px 0 2px"><button id="mtSave" class="pri">Créer une version avec cet essai</button><button id="mtClose">Fermer</button></div></div>

<div class="sheet" id="mProps" role="dialog"><h2 style="font-size:14px;opacity:1">Mise en scène</h2>
  <div class="small">Choisissez un élément puis touchez le sol pour le poser. Les rendus Blender les montrent en volumes simples, et Krea les remplace par de vrais arbres, voitures, personnes.</div>
  <div class="grid" id="prT"></div>
  <div class="row" style="margin-top:6px"><button id="prDel">🗑 Retirer (touchez un élément)</button><button id="prClr">Tout retirer</button></div>
  <div class="small" id="prN"></div><div class="row"><button id="prOk" class="pri">Terminé</button></div></div>

<div class="sheet" id="mProj" role="dialog"><h2 style="font-size:14px;opacity:1">Projets de l'Atelier</h2><div class="row" style="margin-bottom:8px"><button id="pjHome">🏠 Accueil de l'Atelier</button></div><a id="pjDrive" class="chatBtn" target="_blank" rel="noopener" hidden style="margin-bottom:8px">📁 Dossier Drive du projet (plans, photos, sauvegardes)</a><div id="pjList"></div>
  <div class="small">Un nouveau projet ? Envoie-moi ses plans dans une conversation : je l'ajoute ici.</div></div>

<div class="sheet" id="mSend" role="dialog"><h2>Envoyer à Claude</h2><p id="sX"></p><div id="sList"></div>
  <div class="row" id="sRow"><button id="sOk" class="pri">Tout envoyer</button><button id="sCancel">Annuler</button></div>
  <div id="sDone" hidden><p>Envoyé. Ouvrez la discussion du projet et écrivez « vas-y » : je traite tout et la maquette se mettra à jour ici.</p>
  <div class="row"><a id="sChat" class="chatBtn pri" target="_blank" rel="noopener">💬 Ouvrir la discussion</a><button id="sDoneX">Fermer</button></div></div></div>

<div id="camStrip" role="toolbar" aria-label="Caméras de rendu"></div>
<div id="camBar" hidden>
  <div class="row"><input id="cName" placeholder="Nom de la vue" style="flex:1;min-height:42px;padding:0 10px;border:1px solid var(--line);border-radius:10px;font:inherit;font-size:16px;background:transparent;color:inherit">
    <button id="cEye" title="Caméra à 1,60 m, horizontale">👁 1,60 m</button><button id="cFree" aria-label="Fermer la caméra">✕</button></div>
  <div class="row"><span class="lbl"><b id="cLv">28</b> mm</span><input type="range" id="cLens" min="12" max="100" step="0.5" value="28" aria-label="Focale"></div>
  <div class="row" id="fmtRow" style="overflow-x:auto;scrollbar-width:none"></div>
  <div class="row" id="ovRow" hidden><span class="lbl">3D</span><input type="range" id="ovR" min="0" max="100" value="50" aria-label="Fondu"><span class="lbl" id="ovLbl">Photo</span></div>
  <div class="row" id="rRow" hidden style="overflow-x:auto;scrollbar-width:none"></div>
  <div class="row" id="calRow" hidden><button id="pAdd" style="flex:1">📍 Point</button><button id="pFit" style="flex:1">🎯 Ajuster</button><button id="pUndo" aria-label="Retirer le dernier point">↶</button><button id="pClr" aria-label="Effacer tous les points">Effacer</button></div>
  <div class="lbl" id="calInfo" hidden style="margin-top:4px;white-space:normal;opacity:.8"></div>
  <div class="row"><button id="cSave" class="pri" style="flex:1">Enregistrer</button><button id="cKrea" style="flex:1">✨ Rendu Krea</button><button id="cDel" aria-label="Supprimer la caméra">🗑</button></div></div>
<nav id="tb" aria-label="Outils">
  <button id="bViews"><svg viewBox="0 0 24 24"><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/></svg>Vues</button>
  <button id="bPlans"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M3 10h8v10M11 4v6M15 14h6"/></svg>Plans</button>
  <button id="bGal"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M4 18l5-5 4 4 3-3 4 4"/></svg>Rendus<span class="badge q" id="gBadge" hidden></span></button>
  <button id="bMod"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg>Modifs<span class="badge" id="mdBadge" hidden></span></button>
  <button id="bNotes"><svg viewBox="0 0 24 24"><path d="M5 4h14v12H9l-4 4z"/><path d="M9 9h6M9 12h4"/></svg>Notes<span class="badge" id="ntBadge" hidden></span></button>
  <button id="bQ" hidden><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.7M12 17h.01"/></svg>Questions<span class="badge q" id="qBadge" hidden></span></button>
  <button id="bNote" hidden><svg viewBox="0 0 24 24"><path d="M12 21s-6-5.6-6-11a6 6 0 0 1 12 0c0 5.4-6 11-6 11z"/><path d="M10 10h4M12 8v4"/></svg>Commenter</button>
  <button id="bSend" hidden><svg viewBox="0 0 24 24"><path d="M4 12l16-8-6 16-2.5-6.5z"/><path d="M11.5 13.5L20 4"/></svg>Envoyer<span class="badge" id="nBadge" hidden></span></button>
</nav>
<button id="fabNote" aria-label="Commenter"><svg viewBox="0 0 24 24"><path d="M12 21s-6-5.6-6-11a6 6 0 0 1 12 0c0 5.4-6 11-6 11z"/><path d="M10 10h4M12 8v4"/></svg><span id="fabNoteT">Commenter</span></button>
<button id="fabSend" hidden aria-label="Envoyer à Claude"><svg viewBox="0 0 24 24"><path d="M4 12l16-8-6 16-2.5-6.5z"/><path d="M11.5 13.5L20 4"/></svg><span>Envoyer</span><b id="fabN">0</b></button>
<div id="gal" hidden role="dialog" aria-label="Galerie des rendus">
  <header><b>Rendus</b><div class="chips" id="galTabs"><button data-t="img" class="on">Images</button><button data-t="cam">Caméras</button><button data-t="dem">Demandes<span id="demN"></span></button></div><button id="galX" aria-label="Fermer">✕</button></header>
  <div id="galSub"><div class="seg" id="galK" role="group" aria-label="Type d'image"><button data-k="tout">Tout</button><button data-k="krea">Krea</button><button data-k="blender">Blender</button></div>
    <select id="galV" aria-label="Version"></select><select id="galG" aria-label="Regrouper"><option value="cam">Par caméra</option><option value="ver">Par version</option></select>
    <label class="gz" title="Taille des images (Ctrl + molette)">🔍<input type="range" id="galZ" min="110" max="600" step="10" aria-label="Taille des images"></label>
    <span id="galT"></span><button id="galPdf">📄 Planche</button></div>
  <div id="pdfBar" hidden><span id="pdfN">0 image</span><select id="pdfFmt" aria-label="Format"><option value="A3">A3 paysage</option><option value="A4">A4 paysage</option><option value="A4P">A4 portrait</option></select><button id="pdfGo" class="pri">Demander la planche</button><button id="pdfX">Annuler</button></div>
  <div id="galBody"></div><div style="padding:8px 10px calc(10px + env(safe-area-inset-bottom));border-top:1px solid var(--line);background:var(--bar)"><button id="galBatch" style="width:100%;border-radius:12px;background:var(--note);border-color:var(--note);color:#fff">🎬 Demander des rendus (plusieurs caméras et versions)</button></div></div>
<div id="lb" hidden role="dialog" aria-label="Image">
  <div id="lbStage"><img id="lbA" alt=""><div id="lbCmp" hidden><img id="lbB" alt=""></div><div id="lbLine" hidden></div><canvas id="annC" hidden></canvas></div>
  <div id="annBar" hidden><div class="row"><button data-c="#ff3b30" class="on" aria-label="Rouge" style="color:#ff3b30">●</button><button data-c="#ffd60a" aria-label="Jaune" style="color:#ffd60a">●</button><button data-c="#ffffff" aria-label="Blanc" style="color:#fff">●</button><button id="annT">T Texte</button><button id="annU">↶</button><button id="annClr">Effacer</button></div>
    <div class="row"><input id="annNote" placeholder="Remarque pour Claude (ex. un arbre ici, enlever la voiture)" style="flex:1;min-height:42px;border-radius:10px;border:1px solid #444;background:#1b1b1b;color:#eee;padding:0 10px;font:15px system-ui"></div>
    <div class="row"><button id="annSend" style="background:var(--note);border-color:var(--note)">Envoyer à Claude</button><button id="annX">Annuler</button></div></div>
  <div id="lbBar"><div id="lbInfo"></div>
    <div id="lbCtl" hidden><div id="lbCtlH"></div><div id="lbCtlL"></div><div id="lbCtlV" class="small"></div>
      <div class="row"><input id="lbCtlN" placeholder="Remarque (facultatif) : ex. la porte doit être pleine"></div>
      <div class="row"><button id="lbOk">✅ Conforme</button><button id="lbRe">↻ À reprendre</button></div></div>
    <div class="row" id="lbCmpRow" hidden><span id="lbCmpL">Blender</span><input type="range" id="lbR" min="0" max="100" value="50" aria-label="Comparer"><span id="lbCmpR">Krea</span></div>
    <div class="row"><button id="lbPrev" aria-label="Précédente">◀</button><button id="lbCmpB">Comparer</button><button id="lbCam">Voir en 3D</button><button id="lbNext" aria-label="Suivante">▶</button><button id="lbX" aria-label="Fermer">✕</button></div>
    <div class="row"><button id="lbDl">⬇ Télécharger</button><button id="lbAnn">✏️ Annoter</button><button id="lbSel">☐ Planche</button></div></div></div>
<div id="toast" role="status"></div>
<script src="sheets.js"></script>
<script src="questions.js"></script>
<script src="variants.js"></script>
<script src="model.js"></script>
<script src="extras.js"></script>
<script src="https://cdn.jsdelivr.net/npm/three@0.147.0/build/three.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/three@0.147.0/examples/js/controls/OrbitControls.js"></script>
<script src="https://cdn.jsdelivr.net/npm/three@0.147.0/examples/js/loaders/GLTFLoader.js"></script>
<script>
{
const $ = id => document.getElementById(id);
const PARTS = {Toiture:"Toiture",Toit_plat:"Toit plat",Rives:"Planche de rive / bandeau",Zinc:"Gouttière / descente",Couvre_mur:"Couvre-mur",
  Menuiseries:"Châssis",Vitrage:"Vitrage",Vitrage_depoli:"Vitrage dépoli",Portes:"Porte",Poignees:"Poignée",Seuils:"Seuil / appui",
  Joint_mortier:"Linteau",Dalle:"Dalle",Enduit_interieur:"Mur intérieur",Pelouse:"Pelouse",Voirie:"Voirie",Paves:"Pavés",Gravier:"Gravier",
  Haie:"Haie",Cloture:"Clôture",Voisins:"Voisin",VoisinsToit:"Toit du voisin",Pierre_bleue:"Pierre bleue",Arbres:"Arbre",Tronc:"Arbre"};
const ROOF = /^(Toiture|Toit_plat|Rives|Zinc|Couvre_mur)$/;
const CLIENT = !!window.CLIENT_MODE || /^#client/.test(location.hash); if (CLIENT) document.body.classList.add("client");
const PJ = window.PROJET || null, COLP = PJ ? "projets/" + PJ.id + "/" : "";   // Atelier 3D : un projet parmi d'autres
const ctxT = t => PJ ? "[projet:" + PJ.id + " — " + PJ.nom + "]\n" + t : t;
const KEY = "maquette-notes:" + (PJ ? "atelier:" + PJ.id : document.title);
const stage = $("stage"), toastEl = $("toast");
let toastT = 0; function toast(m){ toastEl.textContent = m; toastEl.classList.add("show"); clearTimeout(toastT); toastT = setTimeout(() => toastEl.classList.remove("show"), 3500); }

// ---------- scène
const renderer = new THREE.WebGLRenderer({antialias: true});
renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.outputEncoding = THREE.sRGBEncoding; renderer.shadowMap.enabled = true;
stage.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const th = document.documentElement.dataset.theme, dark = th === "dark" || (th !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
scene.background = new THREE.Color(dark ? 0x1b232b : 0xdfe8ef);
const cam = new THREE.PerspectiveCamera(40, 1, 0.1, 2000);
const controls = new THREE.OrbitControls(cam, renderer.domElement);
controls.enableDamping = true; controls.dampingFactor = 0.12; controls.screenSpacePanning = true; controls.maxPolarAngle = Math.PI * 0.5;
controls.touches = {ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN};
const hemi = new THREE.HemisphereLight(0xffffff, 0x8a8f86, 0.75); scene.add(hemi);
const sun = new THREE.DirectionalLight(0xffffff, 0.9); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); scene.add(sun);
let center = new THREE.Vector3(), size = 10; const meshes = [];
function resize(){ const w = stage.clientWidth || innerWidth, h = stage.clientHeight || innerHeight; renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); dirty = true; }
let dirty = true; addEventListener("resize", () => { resize(); if (document.body.classList.contains("split")) fitS(); });

let anim = null;
function fly(pos, target){ const p0 = cam.position.clone(), t0 = controls.target.clone(), t1 = performance.now(), red = matchMedia("(prefers-reduced-motion: reduce)").matches;
  anim = () => { const k = red ? 1 : Math.min(1, (performance.now() - t1) / 650), e = k < .5 ? 2*k*k : 1 - (-2*k + 2)**2 / 2;
    cam.position.lerpVectors(p0, pos, e); controls.target.lerpVectors(t0, target, e); if (k >= 1) anim = null; }; }
let curView = "3d";
function view(v){ curView = v; document.querySelectorAll("#mViews [data-v]").forEach(b => b.classList.toggle("on", b.dataset.v === v));
  const d = size * 1.25, c = center.clone();
  const P = {"3d":[c.x - d*.75, c.y + d*.45, c.z + d*.9], avant:[c.x, c.y, c.z + d*1.1], arriere:[c.x, c.y, c.z - d*1.1],
    gauche:[c.x - d*1.1, c.y, c.z], droite:[c.x + d*1.1, c.y, c.z], dessus:[c.x, c.y + d*1.5, c.z + 0.01]}[v];
  let to = new THREE.Vector3(...P); if (typeof ORTHO !== "undefined" && ORTHO) { const k = Math.tan(ORTHO.fov * Math.PI / 360) / Math.tan(Math.PI / 360); to = c.clone().add(to.sub(c).multiplyScalar(k)); }
  fly(to, c);
  if (document.body.classList.contains("split")) { const k = SH.findIndex(s => s.view === v); if (k >= 0) showSheet(k); } }
const M = (X, Y, Z) => new THREE.Vector3(X, Z, -Y);          // maquette (Z haut) -> scène (Y haut)
function toDoc(v){ const p = v.clone().project(cam); if (p.z > 1 || Math.abs(p.x) > 1 || Math.abs(p.y) > 1) return null;
  const r = renderer.domElement.getBoundingClientRect(); return {x: r.left + (p.x + 1) / 2 * r.width + scrollX, y: r.top + (1 - p.y) / 2 * r.height + scrollY}; }

// ---------- feuilles (menus) : une seule ouverte à la fois
const sheets = ["mViews", "mQ", "mNote", "mSend", "mKrea", "mBatch", "mProj", "mNotes", "mMat", "mProps", "mMod"].map($);
function openSheet(el){ if (typeof galClose === "function" && !$("gal").hidden) galClose(); sheets.forEach(s => s.classList.toggle("open", s === el && !el.classList.contains("open"))); syncTb(); if (typeof layout === "function") setTimeout(layout, 0); }
function closeSheets(){ if (typeof micStop === "function") micStop(); sheets.forEach(s => s.classList.remove("open")); document.body.classList.remove("krea"); syncTb(); if (typeof layout === "function") setTimeout(layout, 0); }
function syncTb(){ $("bViews").classList.toggle("on", $("mViews").classList.contains("open")); if ($("bMod")) $("bMod").classList.toggle("on", $("mMod").classList.contains("open")); $("bQ").classList.toggle("on", $("mQ").classList.contains("open"));
  if ($("bNotes")) $("bNotes").classList.toggle("on", $("mNotes").classList.contains("open") || $("mQ").classList.contains("open") || $("mNote").classList.contains("open") || (typeof noteMode !== "undefined" && noteMode)); }
$("bViews").onclick = () => openSheet($("mViews"));
document.querySelectorAll("#mViews [data-v]").forEach(b => b.onclick = () => { view(b.dataset.v); closeSheets(); });
function toggle(btn, test){ btn.classList.toggle("on"); const on = btn.classList.contains("on"); meshes.forEach(m => { if (test(m)) m.visible = on; }); dirty = true; }
$("tRoof").onclick = e => toggle(e.currentTarget, m => ROOF.test(m.userData.mat));
$("tSite").onclick = e => toggle(e.currentTarget, m => m.userData.grp === "Abords");
$("tGlass").onclick = e => toggle(e.currentTarget, m => /^Vitrage/.test(m.userData.mat));

// ---------- planches du DXF
const SH = window.SHEETS || [], sel = $("sheetSel"), sBox = $("sheetBox"), sImg = $("sheetImg"), sOvImg = $("sheetOv");
if (!SH.length) $("bPlans").disabled = true;
SH.forEach((s, i) => { const o = document.createElement("option"); o.value = i; o.textContent = s.name; sel.appendChild(o); });
let sz = {k: 1, x: 0, y: 0}, curSheet = -1;
function applyS(){ const tr = `translate(${sz.x}px,${sz.y}px) scale(${sz.k})`; sImg.style.transform = tr; sOvImg.style.transform = tr;
  sOvImg.style.width = (sImg.naturalWidth || 0) + "px"; sOvImg.style.height = (sImg.naturalHeight || 0) + "px"; dirty = true; }
function fitS(){ const W = sBox.clientWidth, H = sBox.clientHeight, w = sImg.naturalWidth || 1, h = sImg.naturalHeight || 1;
  sz.k = Math.min(W / w, H / h); sz.x = (W - w * sz.k) / 2; sz.y = (H - h * sz.k) / 2; applyS(); }
function showSheet(i){ curSheet = i; sel.value = i; sImg.onload = fitS; sImg.src = SH[i].src;
  if (SH[i].overlay) { sOvImg.src = SH[i].overlay; $("sOv").disabled = false; } else { sOvImg.removeAttribute("src"); $("sOv").disabled = true; sBox.classList.remove("ov"); $("sOv").classList.remove("on"); } dirty = true; }
sel.onchange = () => showSheet(+sel.value); $("sFit").onclick = fitS;
$("sOv").onclick = () => { sBox.classList.toggle("ov"); $("sOv").classList.toggle("on"); };
function setSplit(on){ if (on && typeof galClose === "function") galClose(); document.body.classList.toggle("split", on); $("bPlans").classList.toggle("on", on);
  if (on && curSheet < 0) { const k = SH.findIndex(s => s.view === curView); showSheet(k >= 0 ? k : 0); }
  setTimeout(() => { resize(); fitS(); }, 40); }
$("bPlans").onclick = () => setSplit(!document.body.classList.contains("split"));
function sheetXY(ev){ const r = sBox.getBoundingClientRect(), lx = (ev.clientX - r.left - sz.x) / sz.k, ly = (ev.clientY - r.top - sz.y) / sz.k;
  const s = SH[curSheet], c = s && s.clip; if (!c || !sImg.naturalWidth) return null;
  const u = lx / sImg.naturalWidth, v = ly / sImg.naturalHeight; if (u < 0 || u > 1 || v < 0 || v > 1) return null;
  return {X: c[0] + u * (c[2] - c[0]), Y: c[3] - v * (c[3] - c[1])}; }
function sheetDoc(k, X, Y){ if (k !== curSheet || !document.body.classList.contains("split") || !sImg.naturalWidth) return null;
  const c = SH[k].clip, r = sBox.getBoundingClientRect();
  const x = r.left + sz.x + (X - c[0]) / (c[2] - c[0]) * sImg.naturalWidth * sz.k, y = r.top + sz.y + (c[3] - Y) / (c[3] - c[1]) * sImg.naturalHeight * sz.k;
  return (x < r.left || x > r.right || y < r.top || y > r.bottom) ? null : {x: x + scrollX, y: y + scrollY}; }
sBox.addEventListener("wheel", e => { e.preventDefault(); const r = sBox.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top, f = Math.exp(-e.deltaY * 0.0015);
  sz.x = mx - (mx - sz.x) * f; sz.y = my - (my - sz.y) * f; sz.k *= f; applyS(); }, {passive: false});
const ptrs = new Map(); let downAt = null;
sBox.addEventListener("pointerdown", e => { sBox.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, {x: e.clientX, y: e.clientY}); downAt = {x: e.clientX, y: e.clientY, n: ptrs.size}; });
sBox.addEventListener("pointermove", e => { if (!ptrs.has(e.pointerId)) return; const p = ptrs.get(e.pointerId);
  if (ptrs.size === 1) { sz.x += e.clientX - p.x; sz.y += e.clientY - p.y; applyS(); }
  else if (ptrs.size === 2) { const [a, b] = [...ptrs.values()], d0 = Math.hypot(a.x - b.x, a.y - b.y); p.x = e.clientX; p.y = e.clientY;
    const [c, d] = [...ptrs.values()], d1 = Math.hypot(c.x - d.x, c.y - d.y), r = sBox.getBoundingClientRect(), mx = (c.x + d.x) / 2 - r.left, my = (c.y + d.y) / 2 - r.top, f = d1 / (d0 || 1);
    sz.x = mx - (mx - sz.x) * f; sz.y = my - (my - sz.y) * f; sz.k *= f; applyS(); return; }
  p.x = e.clientX; p.y = e.clientY; });
const up = e => { ptrs.delete(e.pointerId); if (e.type === "pointerup" && downAt && downAt.n === 1 && Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) < 6) sheetTap(e); downAt = null; };
sBox.addEventListener("pointerup", up); sBox.addEventListener("pointercancel", up); sBox.addEventListener("dblclick", fitS);

// ---------- point visé sur la maquette
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
function pick(ev){ const r = renderer.domElement.getBoundingClientRect(); ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, cam); return ray.intersectObjects(meshes.filter(m => m.visible), false)[0] || null; }
function describe(hit){ const p = hit.point, m = hit.object.userData, X = p.x, Y = -p.z, Z = p.y;
  const base = m.mat.replace(/_var\d+$/, ""), part = PARTS[m.mat] || PARTS[base] || (/Brique|Murs|Crepi/.test(base) ? "Mur (" + base.replace(/_/g, " ") + ")" : base);
  return {X, Y, Z, part, obj: m.grp + "_" + m.mat, text: part + " · h " + Z.toFixed(2).replace(".", ",") + " m"}; }
let downC = null;
renderer.domElement.addEventListener("pointerdown", e => { downC = {x: e.clientX, y: e.clientY, t: performance.now()}; });
renderer.domElement.addEventListener("pointerup", e => { if (ptMode || (typeof MAT !== "undefined" && MAT.on && $("mMat").classList.contains("open")) || (typeof PRMODE !== "undefined" && PRMODE && $("mProps").classList.contains("open"))) { downC = null; return; } if (!downC || Math.hypot(e.clientX - downC.x, e.clientY - downC.y) > 6) return; const h = pick(e); downC = null; if (!h) return;
  const d = describe(h);
  if (noteMode) { newNote({at: [d.X, d.Y, d.Z], obj: d.obj, where: d.part + ", h " + d.Z.toFixed(2) + " m"}); return; }
  toast(d.text); });
renderer.domElement.addEventListener("dblclick", e => { const h = pick(e); if (h) fly(cam.position.clone().add(h.point.clone().sub(controls.target)), h.point.clone()); });
function sheetTap(ev){ const q = sheetXY(ev); if (!q) return; const s = SH[curSheet];
  if (noteMode) { newNote({plan: {sheet: curSheet, x: q.X, y: q.Y}, where: s.name + (s.photo ? ", " + q.X.toFixed(0) + " % depuis la gauche / " + (-q.Y).toFixed(0) + " % depuis le haut" : ", x " + q.X.toFixed(2) + " / y " + q.Y.toFixed(2))}); return; }
  toast(s.name + (s.photo ? " · " + q.X.toFixed(0) + " % / " + (-q.Y).toFixed(0) + " %" : " · x " + q.X.toFixed(2) + " / y " + q.Y.toFixed(2))); }

// ---------- commentaires en brouillon, envoyés ensemble
let notes = []; try { notes = JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) {}
function saveNotes(){ try { localStorage.setItem(KEY, JSON.stringify(notes)); } catch (e) {} renderMarks(); badge(); }
function pendingCams(){ return (cams || []).filter(c => !c.sent); }
function badge(){ const n = notes.length + pendingCams().length, b = $("nBadge"); b.hidden = !n; b.textContent = n; $("bSend").disabled = !n;
  if ($("fabSend")) { $("fabSend").hidden = !n; $("fabN").textContent = n; $("ntBadge").hidden = !notes.length; $("ntBadge").textContent = notes.length; } }
let noteMode = false, editing = null, pending = null;
$("bNote").onclick = () => { noteMode = !noteMode; $("bNote").classList.toggle("on", noteMode); closeSheets(); if (typeof fabNoteSync === "function") fabNoteSync();
  toast(noteMode ? "Touchez l'endroit à commenter, sur la maquette ou sur un plan." : "Mode commentaire désactivé."); };
function newNote(p){ pending = p; editing = null; $("nT").textContent = p.q ? "Réponse à la question " + p.q : "Nouveau commentaire"; $("nW").textContent = p.where || "";
  $("nX").value = ""; $("nDel").hidden = true; openSheet($("mNote")); setTimeout(() => $("nX").focus(), 50); }
function editNote(i){ editing = i; pending = null; const n = notes[i]; $("nT").textContent = "Commentaire " + (i + 1); $("nW").textContent = n.where || "";
  $("nX").value = n.text; $("nDel").hidden = false; openSheet($("mNote")); }
$("nOk").onclick = () => { const t = $("nX").value.trim(); if (!t) { $("nX").focus(); return; }
  if (editing !== null) notes[editing].text = t; else notes.push(Object.assign({}, pending, {text: t, id: Date.now()}, (window.VERSIONS || []).length > 1 ? {ver: curVersion} : {}));
  saveNotes(); closeSheets(); noteMode = false; $("bNote").classList.remove("on"); if (typeof fabNoteSync === "function") fabNoteSync(); toast("Commentaire ajouté. Envoyez-les tous quand vous avez fini."); };
$("nDel").onclick = () => { if (editing !== null) { notes.splice(editing, 1); saveNotes(); } closeSheets(); };
$("nCancel").onclick = () => closeSheets();

// ---------- envoi groupé à Claude
let CM = null, CA = null, threads = [];
function noteLine(n, i){ if (n.cam) return (i + 1) + ". " + (n.ver ? "[version " + n.ver + "] " : "") + "[cam:" + n.cam.pos.map(v => (+v).toFixed(2)).join(",") + ">" + n.cam.target.map(v => (+v).toFixed(2)).join(",") + "|" + n.cam.lens + "mm] Caméra de rendu — " + n.text;
  const loc = n.at ? "pt:" + n.at.map(v => (+v).toFixed(2)).join(",") + (n.obj ? "|" + n.obj : "")
    : "plan:" + n.plan.sheet + ":" + n.plan.x.toFixed(2) + "," + n.plan.y.toFixed(2) + " (" + (SH[n.plan.sheet] || {}).name + ")";
  return (i + 1) + ". " + (n.ver ? "[version " + n.ver + "] " : "") + (n.q ? "[réponse question " + n.q + "] " : "") + "[" + loc + "] " + (n.where ? n.where + " — " : "") + n.text; }
// liste des éléments en attente, avec ✕ pour retirer ce qu'on ne veut pas envoyer
function pendingList(L, onEdit){ L.innerHTML = "";
  const row = (label, sub, onRm, onClick) => { const it = document.createElement("div"), tx = document.createElement("div"), b = document.createElement("b"), sm = document.createElement("small"), x = document.createElement("button");
    it.className = "it"; tx.className = "tx"; b.textContent = label; sm.textContent = sub || ""; tx.append(b, sm); x.className = "rm"; x.textContent = "✕"; x.setAttribute("aria-label", "Retirer de l'envoi");
    x.onclick = e => { e.stopPropagation(); onRm(); }; if (onClick) tx.onclick = onClick; it.append(tx, x); L.appendChild(it); };
  notes.forEach((n, i) => row((i + 1) + ". " + (n.text || "(vide)"), n.where || "", () => { notes.splice(i, 1); saveNotes(); refreshPending(); toast("Note retirée."); }, onEdit ? () => onEdit(i) : null));
  pendingCams().forEach(c => row("📷 " + (c.name || "Caméra"), "caméra de rendu (elle reste enregistrée)", () => { c.sent = true; saveCams(c); refreshPending(); toast("Caméra retirée de l'envoi."); })); }
function refreshPending(){ const n = notes.length + pendingCams().length;
  if ($("mNotes").classList.contains("open") && typeof notesSheet === "function") notesSheet();
  if ($("mSend").classList.contains("open")) { if (!n) { closeSheets(); return; } sendSummary(); pendingList($("sList")); } }
function sendSummary(){ const pc = pendingCams().length; $("sX").textContent = notes.length + " commentaire(s)" + (pc ? " et " + pc + " caméra(s)" : "") + " partiront en un seul message. Touchez ✕ pour retirer ce que vous ne voulez pas envoyer."; }
function chatLink(a){ const u = (window.PROJET || {}).discussion; if (u) a.href = u; else a.removeAttribute("href"); a.hidden = !u; return !!u; }
$("bSend").onclick = () => { sendSummary(); pendingList($("sList")); $("sRow").hidden = false; $("sDone").hidden = true; $("sList").hidden = false; openSheet($("mSend")); };
$("sCancel").onclick = () => closeSheets(); $("sDoneX").onclick = () => closeSheets();
$("sOk").onclick = async () => {
  if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
  try { const can = await CM.canSendToClaude(); if (can !== "available") { toast(can === "no_session" ? "Aucune conversation Claude ne peut recevoir l'envoi pour l'instant." : "L'envoi à Claude n'est pas disponible dans cette vue."); return; } } catch (e) {}
  const pcs = pendingCams(), head = "Commentaires de la visionneuse (" + notes.length + (pcs.length ? " + " + pcs.length + " caméra(s)" : "") + "), à traiter ensemble :\n", chunks = []; let cur = head;
  const lines = notes.map((n, i) => noteLine(n, i)).concat(pcs.map(c => camLine(c, cams.indexOf(c))));
  lines.forEach(l0 => { const l = l0 + "\n"; if (new Blob([cur + l]).size > 3900) { chunks.push(cur); cur = "(suite)\n"; } cur += l; }); chunks.push(cur);
  try { const anchor = await CM.anchorFor($("title"));
    for (const c of chunks) await CM.sendToClaude({anchor, text: ctxT(c)});
    notes = []; saveNotes(); pcs.forEach(c => c.sent = true); saveCams(pcs);
    if (chatLink($("sChat"))) { $("sRow").hidden = true; $("sList").hidden = true; $("sX").textContent = ""; $("sDone").hidden = false; }
    else { closeSheets(); toast("Envoyé à Claude. Sa réponse arrivera dans le fil de commentaires."); }
  } catch (e) { toast(e && e.code === "consent_required" ? "Autorisez la page à commenter, puis réessayez." : "L'envoi a échoué (" + (e && e.code || "erreur") + "). Vos commentaires sont gardés."); } };

// ---------- questions de Claude
const QS = window.QUESTIONS || []; let qCur = -1;
const open_ = QS.filter(q => !q.done).length; $("qBadge").hidden = !open_; $("qBadge").textContent = open_; if (!QS.length) $("bQ").disabled = true;
function openQ(i){ qCur = i; const q = QS[i]; $("qT").textContent = "Question " + (i + 1) + "/" + QS.length + (q.title ? " · " + q.title : "") + (q.done ? " (réglée)" : "");
  $("qX").textContent = q.text; $("qAns").hidden = !!q.done; sheets.forEach(s => s.classList.toggle("open", s === $("mQ"))); syncTb();
  if (q.at) { const v = M(...q.at); if (q.view && q.view !== "3d") view(q.view); else fly(v.clone().add(cam.position.clone().sub(controls.target).setLength(Math.max(5, size * .5))), v); }
  if (q.plan && SH[q.plan.sheet]) { if (!document.body.classList.contains("split")) setSplit(true); setTimeout(() => showSheet(q.plan.sheet), 60); } }
$("bQ").onclick = () => { if ($("mQ").classList.contains("open")) closeSheets(); else openQ(qCur < 0 ? Math.max(0, QS.findIndex(q => !q.done)) : qCur); };
$("qNext").onclick = () => openQ((qCur + 1) % QS.length); $("qPrev").onclick = () => openQ((qCur - 1 + QS.length) % QS.length); $("qClose").onclick = closeSheets;
$("qAns").onclick = () => { const q = QS[qCur]; newNote({q: qCur + 1, qid: q.id, at: q.at, plan: q.at ? undefined : q.plan, where: "Question " + (qCur + 1) + (q.title ? " · " + q.title : "")}); };

// ---------- marqueurs (questions orange, brouillons bleus) sur la 3D et sur les planches
const layer = $("layer"); let marks = [];
function renderMarks(){ layer.innerHTML = ""; marks = [];
  const add = (cls, label, onclick, at, plan) => { if (at) { const b = mkBtn(cls, label, onclick); marks.push({el: b, at}); }
    if (plan) { const b = mkBtn(cls, label, onclick); marks.push({el: b, plan}); } };
  QS.forEach((q, i) => add("mk q" + (q.done ? " done" : ""), "?" + (i + 1), () => openQ(i), q.at, q.plan));
  if (!window.CLIENT_MODE && !/^#client/.test(location.hash)) (window.MODS || []).forEach(m => m.statut !== "validee" && (m.at || m.plan) && add("mk m" + (m.statut === "faite" ? " ok" : ""), "M" + m.n, () => modOpen(m.id), m.at, m.plan));
  notes.forEach((n, i) => n.cam ? add("mk c", "📷" + (i + 1), () => { fly(M(...n.cam.pos), M(...n.cam.target)); editNote(i); }, null, null)
                               : add("mk n", String(i + 1), () => editNote(i), n.at, n.plan)); dirty = true; }
function mkBtn(cls, label, onclick){ const b = document.createElement("button"); b.className = cls; b.textContent = label; b.setAttribute("aria-label", label);
  b.onclick = e => { e.stopPropagation(); onclick(); }; layer.appendChild(b); return b; }
function placeMarks(){ for (const m of marks) { const p = m.at ? toDoc(M(...m.at)) : sheetDoc(m.plan.sheet, m.plan.x, m.plan.y);
  if (m.at && p) { const r = stage.getBoundingClientRect(); if (p.x - scrollX < r.left || p.x - scrollX > r.right || p.y - scrollY < r.top || p.y - scrollY > r.bottom) { m.el.style.display = "none"; continue; } }
  m.el.style.display = p ? "block" : "none"; if (p) { m.el.style.left = (p.x - scrollX) + "px"; m.el.style.top = (p.y - scrollY) + "px"; } }
  if (CA) { const map = {}; for (const t of threads) { const pm = /^plan:(\d+):(-?[\d.]+),(-?[\d.]+)/.exec(t.anchor || ""), qm = /^pt:(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)/.exec(t.anchor || "");
      map[t.id] = pm ? sheetDoc(+pm[1], +pm[2], +pm[3]) : qm ? toDoc(M(+qm[1], +qm[2], +qm[3])) : null; } try { CA.placed(map); } catch (e) {} } }
renderMarks(); badge();

// ---------- commentaires de claude.ai (capability) : envoi groupé + épingles des fils existants
(async () => { try { const c = await window.claude?.use?.("comments"); if (!c) return; CM = c;
  if (c.customAnchors) CA = await c.customAnchors({ mode: on => { if (!on) threads = []; dirty = true; }, threads: l => { threads = l; dirty = true; },
    reveal: id => { const t = threads.find(x => x.id === id), pm = t && /^plan:(\d+):/.exec(t.anchor || ""), qm = t && /^pt:(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)/.exec(t.anchor || "");
      if (pm) { setSplit(true); showSheet(+pm[1]); } else if (qm) { const v = M(+qm[1], +qm[2], +qm[3]); fly(v.clone().add(cam.position.clone().sub(controls.target).setLength(Math.max(4, size * .45))), v); } } });
} catch (e) {} })();

// ---------- chargement de la maquette (et des autres versions du projet)
const TITLE0 = $("title").textContent;
let curModel = null, curVersion = (window.VERSIONS && window.VERSIONS[0] && window.VERSIONS[0].name) || null, firstLoad = true;
function b64buf(s64){ const s = atob(s64 || ""), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return u.buffer; }
function loadModel(s64){
  try { new THREE.GLTFLoader().parse(b64buf(s64), "", g => {
    if (curModel) { scene.remove(curModel); meshes.length = 0; }
    const model = g.scene; curModel = model; scene.add(model);
    model.traverse(o => { if (!o.isMesh) return; const nm = o.name || o.parent?.name || "", i = nm.indexOf("_");
      o.userData.grp = i > 0 ? nm.slice(0, i) : nm; o.userData.mat = (o.material && o.material.name) || (i > 0 ? nm.slice(i + 1) : nm);
      o.castShadow = !(o.userData.grp === "Abords" && /Pelouse|Voirie|Paves|Gravier/.test(o.userData.mat)); o.receiveShadow = true;
      if (o.material && !o.geometry.attributes.normal) o.material.flatShading = true;
      if (o.material) { o.material.side = THREE.DoubleSide; if (/^Vitrage/.test(o.userData.mat)) { o.material.transparent = true; o.material.depthWrite = false; } } meshes.push(o); });
    ["tRoof", "tSite", "tGlass"].forEach(id => { const b_ = $(id); if (b_ && !b_.classList.contains("on")) { b_.classList.add("on"); b_.click(); } });
    if (typeof applyCut === "function" && cutMode) applyCut();
    if (!firstLoad) { $("load") && $("load").remove(); dirty = true; return; }
    firstLoad = false;
    const core = new THREE.Box3(); meshes.filter(m => m.userData.grp !== "Abords").forEach(m => core.expandByObject(m));
    const box = core.isEmpty() ? new THREE.Box3().setFromObject(model) : core; box.getCenter(center); size = box.getSize(new THREE.Vector3()).length();
    const sc = sun.shadow.camera; sc.left = sc.bottom = -size; sc.right = sc.top = size; sc.far = size * 6; sun.target.position.copy(center); scene.add(sun.target);
    sun.position.copy(center).add(new THREE.Vector3(-size * .6, size, size * .7)); if (typeof applySun === "function") applySun();
    if (!meshes.some(m => m.userData.grp === "Abords")) { const gnd = new THREE.Mesh(new THREE.CircleGeometry(size * 2, 64), new THREE.MeshLambertMaterial({color: dark ? 0x2a3138 : 0xcfd6cc}));
      gnd.rotation.x = -Math.PI / 2; gnd.position.y = box.min.y - 0.01; gnd.receiveShadow = true; scene.add(gnd); }
    controls.maxDistance = size * 6; controls.minDistance = 0.5; $("load").remove(); resize();
    cam.position.set(center.x - size, center.y + size * .6, center.z + size * 1.1); view("3d"); },
  () => { if ($("load")) $("load").textContent = "La maquette n'a pas pu être chargée."; });
  } catch (e) { if ($("load")) $("load").textContent = "La maquette n'a pas pu être chargée."; }
}
loadModel(window.MODEL_B64);
// versions : boutons dans le menu Vues ; chaque version est chargée à la demande
(function(){ const V = window.VERSIONS || []; if (V.length < 2) return;
  const box_ = $("verBox"); box_.hidden = false; const grid = $("verGrid");
  V.forEach(v => { const b_ = document.createElement("button"); b_.textContent = "Version " + v.name; b_.dataset.ver = v.name; if (v.name === curVersion) b_.classList.add("on"); grid.appendChild(b_);
    b_.onclick = () => { if (v.name === curVersion) return; grid.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b_));
      curVersion = v.name; $("title").textContent = TITLE0 + " — version " + v.name; if (typeof fichesSync === "function") fichesSync();
      if (!v.file) { loadModel(window.MODEL_B64); return; }
      if (window.MODEL_B64_V && window.MODEL_B64_V[v.name]) { loadModel(window.MODEL_B64_V[v.name]); return; }
      toast("Chargement de la version " + v.name + "…");
      const vm = (window.ATELIER_FICHIERS || {})[v.file], vf = vm ? (/[\/.]/.test(vm) ? vm : "/_blob/" + vm) : v.file;
      fetch(vf).then(r => { if (!r.ok) throw 0; return r.text(); }).then(t => { const sc_ = document.createElement("script"); sc_.textContent = t; document.head.appendChild(sc_); loadModel(window.MODEL_B64_V[v.name]); })
        .catch(() => { const sc_ = document.createElement("script"); sc_.src = vf; sc_.onload = () => loadModel(window.MODEL_B64_V[v.name]); sc_.onerror = () => toast("La version " + v.name + " n'a pas pu être chargée."); document.head.appendChild(sc_); }); }; });
  $("title").textContent = TITLE0 + " — version " + curVersion; })();
controls.addEventListener("change", () => { dirty = true; });

// ---------- coupes (comparer avec les plans et coupes du DXF) et mesure
renderer.localClippingEnabled = true;
const cutPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 1.2); let cutMode = null;
function bounds(){ const b = new THREE.Box3(); meshes.filter(m => m.userData.grp !== "Abords").forEach(m => b.expandByObject(m)); return b; }
function applyCut(){ const b = bounds(), r = +$("cutR").value / 1000;
  if (cutMode === "h") { cutPlane.normal.set(0, -1, 0); cutPlane.constant = b.min.y + 0.05 + r * (b.max.y - b.min.y); }
  else if (cutMode === "v") { cutPlane.normal.set(0, 0, 1); cutPlane.constant = -(b.min.z + r * (b.max.z - b.min.z)); }
  meshes.forEach(m => { const mats = Array.isArray(m.material) ? m.material : [m.material];
    mats.forEach(mt => { if (!mt) return; mt.clippingPlanes = cutMode ? [cutPlane] : null; mt.needsUpdate = true; }); });
  $("tCutH").classList.toggle("on", cutMode === "h"); $("tCutV").classList.toggle("on", cutMode === "v"); $("cutR").hidden = !cutMode; dirty = true;
  if (cutMode) { const hh = cutMode === "h" ? cutPlane.constant - b.min.y : null;
    toast(cutMode === "h" ? "Coupe à " + hh.toFixed(2).replace(".", ",") + " m du sol" : "Coupe verticale : glissez le curseur"); } }
$("tCutH").onclick = () => { cutMode = cutMode === "h" ? null : "h"; if (cutMode) $("cutR").value = 150; applyCut(); if (cutMode) view("dessus"); };
$("tCutV").onclick = () => { cutMode = cutMode === "v" ? null : "v"; if (cutMode) $("cutR").value = 500; applyCut(); if (cutMode) view("droite"); };
$("cutR").oninput = applyCut;
let measA = null, measOn = false, measLine = null;
$("tMeas").onclick = () => { measOn = !measOn; measA = null; $("tMeas").classList.toggle("on", measOn); closeSheets();
  if (!measOn && measLine) { scene.remove(measLine); measLine = null; dirty = true; }
  toast(measOn ? "Touchez deux points de la maquette." : "Mesure désactivée."); };
renderer.domElement.addEventListener("pointerup", e => { if (!measOn) return; const h = pick(e); if (!h) return;
  if (!measA) { measA = h.point.clone(); toast("Premier point posé, touchez le second."); return; }
  const b_ = h.point.clone(), d = measA.distanceTo(b_), dz = Math.abs(b_.y - measA.y);
  if (measLine) scene.remove(measLine);
  measLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints([measA, b_]), new THREE.LineBasicMaterial({color: 0xff3b30, depthTest: false}));
  measLine.renderOrder = 999; scene.add(measLine); dirty = true;
  toast("Distance " + d.toFixed(2).replace(".", ",") + " m · hauteur " + dz.toFixed(2).replace(".", ",") + " m"); measA = null; });
// ---------- caméras de rendu : l'utilisateur cadre la vue, la pose, et l'envoie avec ses commentaires
function toModel(v){ return [v.x, -v.z, v.y]; }
function groundY(){ return M(0, 0, 0).y; }   // niveau 0,00 de la maquette
// cadre du rendu 16:10 dessiné sur la vue, pour cadrer comme l'image finale
var frameAR = 1.6;   // 16:10 par défaut ; rapport de la photo quand la caméra est calée sur une photo
function frameBox(){ const r = $("stage").getBoundingClientRect(), hm = r.height * 0.94;   // la scène s'arrête déjà au bandeau et au panneau caméra : cadre centré sur l'axe optique
  let w = r.width * 0.96, h = w / frameAR; if (h > hm) { h = hm; w = h * frameAR; }
  return {r, w, h}; }
function setLens(mm){ const {r, w} = frameBox(), th = 18 / mm, tv = th / ((r.width / r.height) * (w / r.width));
  cam.fov = THREE.MathUtils.radToDeg(2 * Math.atan(tv)); cam.updateProjectionMatrix(); dirty = true; }
function placeFrame(){ const f = $("frameG"); if (f.hidden) return; const {r, w, h} = frameBox();
  f.style.width = w + "px"; f.style.height = h + "px"; f.style.top = (r.top + r.height / 2) + "px"; f.style.left = (r.left + r.width / 2) + "px"; setLens(lensNow); }
function showFrame(on){ const f = $("frameG"); f.hidden = !on; document.body.classList.toggle("camon", on); if (typeof layout === "function") layout();
  if (!on) { cam.fov = 40; cam.updateProjectionMatrix(); dirty = true; return; } setLens(28); const {r, w, h} = frameBox();
  $("frameT").textContent = calibK != null ? "Cadre de la photo" : "Cadre du rendu (" + ((typeof FMT !== "undefined" && FMT.find(f => Math.abs(f[1] - frameAR) < 0.01)) || ["photo"])[0] + ")";
  f.style.width = w + "px"; f.style.height = h + "px"; f.style.top = (r.top + r.height / 2) + "px"; f.style.left = (r.left + r.width / 2) + "px"; }
addEventListener("resize", () => { if (typeof layout === "function") layout(); });
function camLens(){ const {r, w} = frameBox(), tv = Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2), th = tv * (r.width / r.height) * (w / r.width);
  return +(18 / th).toFixed(1); }   // objectif équivalent 24x36 pour la largeur du cadre
// ---------- sauvegarde et liste des projets
(function(){ const bx = $("saveBox"), links = [];
  if (typeof window.HUB_URL === "string" && /^https:\/\//.test(window.HUB_URL)) links.push(["Mes projets", window.HUB_URL, false]);
  if (typeof window.BACKUP_URL === "string" && /^\/_blob\/[0-9a-f]+$/.test(window.BACKUP_URL)) links.push(["Télécharger le dossier du projet", window.BACKUP_URL, true]);
  if (!links.length) return; bx.style.display = "flex";
  links.forEach(([t, u, dl]) => {
    if (!dl) { const a = document.createElement("a"); a.textContent = t; a.href = u; a.className = "btnlink"; a.target = "_top"; bx.appendChild(a); return; }
    const b = document.createElement("button"); b.textContent = t; b.className = "btnlink"; bx.appendChild(b);
    b.onclick = async () => { try {
        const dls = await window.claude?.use?.("downloads"); if (!dls) { toast("Le téléchargement n'est pas disponible dans cette vue."); return; }
        toast("Préparation du dossier…"); const txt = (await (await fetch(u)).text()).trim(), bin = atob(txt), arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        await dls.save({filename: (TITLE0.split(" — ")[0] || "projet").replace(/[^\w\- ]+/g, "") + "_sauvegarde.zip", data: new Blob([arr], {type: "application/zip"})});
      } catch (e) { toast("Le téléchargement n'a pas abouti."); } }; }); })();

// ---------- caméras de rendu : la vue affichée devient la caméra ; bandeau du haut pour passer d'une caméra à l'autre
const CKEY = KEY + ":cams"; var cams = []; try { cams = JSON.parse(localStorage.getItem(CKEY) || "[]"); } catch (e) {}
(window.CAMERAS || []).forEach(c => { if (!cams.some(x => x.id === c.id)) cams.push(Object.assign({sent: true}, c)); });
let camEdit = null;   // null : vue libre ; {id|null} : caméra affichée ou en création
function saveCams(ch){ try { localStorage.setItem(CKEY, JSON.stringify(cams)); } catch (e) {} strip(); badge();
  [].concat(ch || []).forEach(x => typeof dbCam === "function" && dbCam(x)); }
function strip(){ const st = $("camStrip"); st.innerHTML = "";
  cams.forEach((c, i) => { const b = document.createElement("button"); b.textContent = "📷 " + (c.name || "Vue " + (i + 1)) + (c.sent ? "" : " •");
    b.className = camEdit && camEdit.id === c.id ? "on" : ""; b.onclick = () => openCam(c.id); st.appendChild(b); });
  const add = document.createElement("button"); add.className = "add"; add.textContent = cams.length ? "＋" : "＋ Caméra de rendu"; add.setAttribute("aria-label", "Nouvelle caméra"); add.onclick = newCam; st.appendChild(add); }
function camBar(on, c){ $("camBar").hidden = !on; $("tb").style.visibility = on ? "hidden" : ""; if (typeof layout === "function") setTimeout(layout, 0); if (!on) return;
  $("cName").value = c ? c.name || "" : ""; $("cDel").style.display = c ? "" : "none"; $("cSave").textContent = calibK != null ? "Valider le calage" : c ? "Mettre à jour" : "Enregistrer";
  if (typeof rendersRow === "function") rendersRow(c); if (typeof calUI === "function") calUI(); if (typeof fmtSync === "function") fmtSync(); }
var lensNow = 28; function camLensNow(){ return lensNow; }
function useLens(mm){ lensNow = mm; $("cLens").value = mm; $("cLv").textContent = Math.round(mm); setLens(mm); }
function newCam(){ closeSheets();
  // repart de la vue actuelle : même position et même focale que la caméra affichée (depuis la vue libre : focale de la dernière caméra, sinon 28 mm)
  const last = cams.length ? cams[cams.length - 1].lens : 28;
  const L = $("frameG").hidden ? last : +$("cLens").value;
  camEdit = {id: null}; calibK = null; frameAR = 1.6; setOverlay(null); showFrame(true); useLens(L); camBar(true, null); strip();
  toast("Cadrez la vue dans le rectangle (tourner, zoomer, déplacer), réglez la focale, puis Enregistrer."); }
function openCam(id){ const c = cams.find(x => x.id === id); if (!c) return; closeSheets();
  if (CLIENT) { anim = null; frameAR = c.ar || 1.6; fly(M(...c.pos), M(...c.target)); cam.fov = 2 * Math.atan(18 / c.lens / Math.max(0.6, cam.aspect)) * 180 / Math.PI; cam.updateProjectionMatrix(); camEdit = null; document.querySelectorAll("#camStrip button").forEach(b => b.classList.toggle("on", b.textContent.includes(c.name))); return; } camEdit = {id}; calibK = null;
  frameAR = c.ar || 1.6; showFrame(true); useLens(c.lens); fly(M(...c.pos), M(...c.target)); camBar(true, c); strip();
  setOverlay(c.photo != null && SH[c.photo] ? SH[c.photo].src : null, "Photo"); }
function freeView(){ camEdit = null; calibK = null; ptMode = 0; controls.enabled = true; controls.maxPolarAngle = Math.PI * 0.5; frameAR = 1.6; setOverlay(null); showFrame(false); camBar(false); strip(); }
$("cLens").oninput = () => useLens(+$("cLens").value);
$("cEye").onclick = () => { const g = groundY(), d = controls.target.clone().sub(cam.position); d.y = 0; if (d.length() < 0.1) d.set(0, 0, -1);
  const pos = cam.position.clone(); pos.y = g + 1.6; const tgt = pos.clone().add(d.setLength(Math.max(8, d.length()))); tgt.y = g + 1.6; fly(pos, tgt); };
$("cSave").onclick = () => { const data = {pos: toModel(cam.position), target: toModel(controls.target), lens: +camLensNow().toFixed(1), name: $("cName").value.trim()};
  if (camEdit && camEdit.id) { Object.assign(cams.find(x => x.id === camEdit.id), data, {sent: false}); toast("Caméra mise à jour."); }
  else { const id = "c" + Date.now(); if (!data.name) data.name = "Vue " + (cams.length + 1); cams.push(Object.assign({id, sent: false}, data)); camEdit = {id}; toast("Caméra enregistrée. Elle partira avec le bouton Envoyer."); }
  const cc = cams.find(x => x.id === camEdit.id); cc.ar = frameAR; const wasCalib = calibK != null; if (wasCalib) { cc.photo = calibK; cc.pts = calPts.filter(q => q.p); calibK = null; ptMode = 0; }
  saveCams(cc); camBar(true, cc); if (wasCalib) { toast("Calage enregistré."); openKrea("photo"); } };
$("cDel").onclick = () => { if (!camEdit || !camEdit.id) return; const did = camEdit.id; cams = cams.filter(x => x.id !== did); saveCams({del: did}); freeView(); toast("Caméra supprimée."); };
$("cFree").onclick = freeView;
function camLine(c, i){ return "C" + (i + 1) + ". [cam:" + c.pos.map(v => (+v).toFixed(2)).join(",") + ">" + c.target.map(v => (+v).toFixed(2)).join(",") + "|" + c.lens + "mm] Caméra de rendu — " + (c.name || ""); }
strip();

// ---------- superposition dans le cadre : photo pour caler la caméra, ou rendu Krea à comparer avec la 3D
var calibK = null;
function setOverlay(src, lbl){ const f = $("frameG"), im = $("frameImg");
  if (!src) { f.classList.remove("img"); im.removeAttribute("src"); $("ovRow").hidden = true; return; }
  im.src = src; f.classList.add("img"); $("ovRow").hidden = false; $("ovLbl").textContent = lbl || "Photo"; im.style.opacity = $("ovR").value / 100; }
$("ovR").oninput = () => { $("frameImg").style.opacity = $("ovR").value / 100; };
function imgAR(src){ return new Promise(res => { const i = new Image(); i.onload = () => res(i.naturalWidth / i.naturalHeight || 1.6); i.onerror = () => res(1.6); i.src = src; }); }

// ---------- rendus Krea reçus (renders.js), rangés sous leur caméra
const RENDERS = window.RENDERS || [];
RENDERS.forEach(r => { if (r.cam && r.cam.id && !cams.some(x => x.id === r.cam.id)) cams.push(Object.assign({sent: true}, r.cam)); }); strip();
function rendersRow(c){ const row = $("rRow"); row.innerHTML = ""; const rs = c && typeof GAL !== "undefined" ? GAL.filter(g => g.cam === c.id).map(g => ({title: (KIND[g.kind] || "Image") + (g.title ? " · " + g.title : ""), src: galSrc(g)})) : [];
  row.hidden = !rs.length; if (!rs.length) return;
  rs.forEach((r, i) => { const b = document.createElement("button"); b.textContent = "🖼 " + (r.title || "rendu " + (i + 1)); b.style.flex = "1";
    b.onclick = () => { const on = b.classList.toggle("on"); row.querySelectorAll("button").forEach(x => { if (x !== b) x.classList.remove("on"); });
      if (on) { $("ovR").value = 100; setOverlay(r.src, "Rendu"); } else setOverlay(c.photo != null && SH[c.photo] ? SH[c.photo].src : null, "Photo"); };
    row.appendChild(b); }); }

// ---------- soleil réel et boussole
const GEO = window.GEO || null, R_ = Math.PI / 180;
function solar(lat, lng, d){   // NOAA : azimut (depuis le nord, horaire) et hauteur, en degrés
  const jd = d.getTime() / 864e5 + 2440587.5, T = (jd - 2451545) / 36525, s_ = x => Math.sin(x * R_), c_ = x => Math.cos(x * R_);
  const L0 = ((280.46646 + T * (36000.76983 + T * 0.0003032)) % 360 + 360) % 360, Ma = 357.52911 + T * (35999.05029 - 0.0001537 * T);
  const e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T);
  const C = s_(Ma) * (1.914602 - T * (0.004817 + 0.000014 * T)) + s_(2 * Ma) * (0.019993 - 0.000101 * T) + s_(3 * Ma) * 0.000289;
  const om = 125.04 - 1934.136 * T, lam = L0 + C - 0.00569 - 0.00478 * s_(om);
  const eps = 23 + (26 + (21.448 - T * (46.815 + T * (0.00059 - T * 0.001813))) / 60) / 60 + 0.00256 * c_(om);
  const dec = Math.asin(s_(eps) * s_(lam)), y = Math.tan(eps * R_ / 2) ** 2;
  const eqt = 4 / R_ * (y * s_(2 * L0) - 2 * e * s_(Ma) + 4 * e * y * s_(Ma) * c_(2 * L0) - 0.5 * y * y * s_(4 * L0) - 1.25 * e * e * s_(2 * Ma));
  const tst = ((d.getUTCHours() * 60 + d.getUTCMinutes() + d.getUTCSeconds() / 60 + eqt + 4 * lng) % 1440 + 1440) % 1440;
  const ha = (tst / 4 - 180) * R_, la = lat * R_;
  const zen = Math.acos(Math.max(-1, Math.min(1, Math.sin(la) * Math.sin(dec) + Math.cos(la) * Math.cos(dec) * Math.cos(ha))));
  const az = ((Math.atan2(Math.sin(ha), Math.cos(ha) * Math.sin(la) - Math.tan(dec) * Math.cos(la)) / R_ + 180) % 360 + 360) % 360;
  return {az, el: 90 - zen / R_}; }
const NORD = GEO ? +GEO.nord_plan || 0 : 0;
const DIRS = ["nord", "nord-est", "est", "sud-est", "sud", "sud-ouest", "ouest", "nord-ouest"], DIR_ = a => DIRS[Math.floor(((a % 360) + 360 + 22.5) % 360 / 45) % 8];
const SKEY = KEY + ":soleil"; let SUN = {real: false, date: null, hr: 15};
try { Object.assign(SUN, JSON.parse(localStorage.getItem(SKEY) || "{}")); } catch (e) {}
const pad = n => String(n).padStart(2, "0"), today = () => { const d = new Date(); return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); };
if (!SUN.date) SUN.date = today();
function sunMoment(){ const h = Math.floor(SUN.hr), m = Math.round((SUN.hr - h) * 60); return SUN.date + "T" + pad(h) + ":" + pad(m); }
function hLabel(x){ const h = Math.floor(x), m = Math.round((x - h) * 60); return h + " h " + pad(m); }
function applySun(){
  $("bSun").classList.toggle("on", SUN.real);
  $("sunDate").value = SUN.date; $("sunHr").value = SUN.hr; $("sunH").textContent = hLabel(SUN.hr);
  try { localStorage.setItem(SKEY, JSON.stringify(SUN)); } catch (e) {}
  if (!SUN.real) { sun.color.set(0xffffff); sun.intensity = 0.9; hemi.intensity = 0.75; sun.position.copy(center).add(new THREE.Vector3(-size * .6, size, size * .7)); dirty = true; return; }
  const [Y, Mo, D] = SUN.date.split("-").map(Number), h = Math.floor(SUN.hr), mi = Math.round((SUN.hr - h) * 60);
  const lat = GEO ? GEO.lat : 50.5, lng = GEO ? GEO.lng : 4.0, p_ = solar(lat, lng, new Date(Y, Mo - 1, D, h, mi));
  const azm = (p_.az - NORD) * R_, el = p_.el * R_;
  const d = M(Math.sin(azm) * Math.cos(el), Math.cos(azm) * Math.cos(el), Math.sin(el));
  sun.position.copy(center).add(d.multiplyScalar(size * 2));
  const up = Math.max(0, Math.sin(el)); sun.intensity = p_.el > 0 ? 0.3 + 0.8 * Math.min(1, up * 1.6) : 0;
  hemi.intensity = p_.el > 0 ? 0.42 + 0.33 * Math.min(1, up * 2) : 0.22;
  const warm = Math.max(0, Math.min(1, (14 - p_.el) / 14)); sun.color.setRGB(1, 1 - 0.28 * warm, 1 - 0.55 * warm);
  $("sunLbl").textContent = (p_.el > 0 ? "Soleil au " + DIR_(p_.az) + ", " + Math.round(p_.el) + "° de haut ; les ombres partent vers le " + DIR_(p_.az + 180) + "."
    : "Le soleil est couché à cette heure-là.") + (GEO ? "" : " Nord non renseigné : le haut du plan est pris pour le nord.");
  dirty = true; }
function sunBar(on){ $("sunBar").hidden = !on; layout(); }
$("bSun").onclick = () => { if ($("sunBar").hidden) { closeSheets(); if (!SUN.real) { SUN.real = true; applySun(); } sunBar(true); } else sunBar(false); };
$("sunNeutral").onclick = () => { SUN.real = false; applySun(); sunBar(false); toast("Lumière neutre."); };
$("sunClose").onclick = () => sunBar(false);
$("sunDate").onchange = () => { SUN.date = $("sunDate").value || today(); applySun(); };
$("sunHr").oninput = () => { SUN.hr = +$("sunHr").value; applySun(); };
$("sunNow").onclick = () => { const d = new Date(); SUN.date = today(); SUN.hr = Math.max(5, Math.min(22, Math.round((d.getHours() + d.getMinutes() / 60) * 4) / 4)); SUN.real = true; applySun(); };
applySun();
const NV = M(-Math.sin(NORD * R_), Math.cos(NORD * R_), 0); let compA = 0;
function compass(){ const a = controls.target.clone(), b = a.clone().add(NV.clone().multiplyScalar(Math.max(1, size * .1)));
  const pa = a.project(cam), pb = b.project(cam), dx = pb.x - pa.x, dy = (pb.y - pa.y) / (cam.aspect || 1);
  if (Math.hypot(dx, dy) > 1e-5) compA = Math.atan2(dx * (cam.aspect || 1), pb.y - pa.y) / R_;
  $("needle").setAttribute("transform", "rotate(" + compA.toFixed(1) + ")"); }
$("compass").onclick = () => { const f = (n, a) => n + " : " + DIR_(a); toast(GEO ? "La façade avant regarde vers le " + DIR_(180 + NORD) + ", l'arrière vers le " + DIR_(NORD) +
  ", la gauche vers le " + DIR_(270 + NORD) + ", la droite vers le " + DIR_(90 + NORD) + "." : "Nord du projet pas encore renseigné : la flèche montre le haut du plan."); };

// ---------- calage automatique sur une photo : paires de points maquette ↔ photo → position, angle et focale
var calPts = [], ptMode = 0;   // ptMode 1 : on attend le point sur la maquette ; 2 : le même point sur la photo
var calMsgT = 0;
function calMsg(m){ $("calInfo").dataset.keep = "1"; $("calInfo").innerHTML = "<b>" + m + "</b>"; clearTimeout(calMsgT); calMsgT = setTimeout(() => { delete $("calInfo").dataset.keep; calUI(); }, 3500); }
function calUI(){ const on = calibK != null; $("calRow").hidden = !on; $("calInfo").hidden = !on; if (on) $("rRow").hidden = true; if (!on) { $("calMk").innerHTML = ""; return; }
  const n = calPts.filter(q => q.p).length; $("pFit").disabled = n < 4; $("pUndo").disabled = !calPts.length; $("pClr").disabled = !calPts.length;
  $("pAdd").classList.toggle("on", ptMode > 0); $("pAdd").textContent = ptMode ? "✋ Fini" : (n ? "📍 Ajouter des points" : "📍 Poser des points");
  $("frameT").textContent = ptMode === 1 ? "Point " + (n + 1) + " · touchez un angle sur la MAQUETTE" : ptMode === 2 ? "Point " + (n + 1) + " · même endroit sur la PHOTO (glissez, relâchez)" : "Cadre de la photo";
  if ($("calInfo").dataset.keep) return;
  $("calInfo").innerHTML = ptMode === 1 ? "<b>Point " + (n + 1) + " – 1/2 :</b> touchez brièvement un angle sur la maquette. Pour bouger : un doigt tourne, deux doigts zooment et déplacent."
    : ptMode === 2 ? "<b>Point " + (n + 1) + " – 2/2 :</b> un doigt sur la photo, glissez avec la loupe jusqu'au même endroit, relâchez. Deux doigts pour zoomer."
    : n < 4 ? "Points : " + n + "/4 minimum (6 c'est mieux), sur plusieurs façades, le faîte, le sol ou les voisins. Touchez « 📍 Poser des points »."
    : n + " points. « 🎯 Ajuster » calcule la caméra ; vous pouvez encore retoucher à la main."; }
function frameUV(ev){ const r = $("frameG").getBoundingClientRect(); return [(ev.clientX - r.left) / r.width, (ev.clientY - r.top) / r.height]; }
function sceneUV(v){ const p = v.clone().project(cam), rs = renderer.domElement.getBoundingClientRect(), rf = $("frameG").getBoundingClientRect();
  return [((p.x + 1) / 2 * rs.width + rs.left - rf.left) / rf.width, ((1 - p.y) / 2 * rs.height + rs.top - rf.top) / rf.height]; }
function drawCalMk(){ const box = $("calMk"); if (calibK == null || $("frameG").hidden) { if (box.innerHTML) box.innerHTML = ""; return; } let h = "";
  calPts.forEach((q, i) => { const a = sceneUV(new THREE.Vector3(...q.m));
    h += '<div class="pm m" style="left:' + (a[0] * 100).toFixed(2) + '%;top:' + (a[1] * 100).toFixed(2) + '%">' + (i + 1) + '</div>';
    if (q.p) h += '<div class="pm p" style="left:' + (q.p[0] * 100).toFixed(2) + '%;top:' + (q.p[1] * 100).toFixed(2) + '%">' + (i + 1) + '</div>';
    else h += ""; });
  box.innerHTML = h; }
let calDown = null;
const LZ = 3, LOFF = 96;   // loupe ×3, affichée au-dessus du doigt
function loupe(ev){ const L = $("loupe"), uv = frameUV(ev), rf = $("frameG").getBoundingClientRect();
  L.hidden = false; L.style.left = (ev.clientX - 64) + "px"; L.style.top = (ev.clientY - 64 - LOFF) + "px";
  L.style.backgroundImage = "url(" + $("frameImg").src + ")"; L.style.backgroundSize = (rf.width * LZ) + "px " + (rf.height * LZ) + "px";
  L.style.backgroundPosition = (64 - uv[0] * rf.width * LZ) + "px " + (64 - uv[1] * rf.height * LZ) + "px"; }
// Étape maquette : la vue reste libre (un doigt tourne, deux doigts zooment et déplacent) ; seul un toucher bref d'un doigt pose le point.
// Étape photo : un doigt place le point avec la loupe ; deux doigts zooment et déplacent la vue.
const calPtrs = new Set(); let calMulti = false;
renderer.domElement.addEventListener("pointerdown", e => { calPtrs.add(e.pointerId); if (calPtrs.size > 1) { calMulti = true; $("loupe").hidden = true; if (ptMode === 2) controls.enabled = true; }
  if (!ptMode || calMulti) return; calDown = {x: e.clientX, y: e.clientY, t: performance.now()}; if (ptMode === 2) { e.stopImmediatePropagation(); loupe(e); } }, true);
renderer.domElement.addEventListener("pointermove", e => { if (ptMode === 2 && calDown && !calMulti) { e.stopImmediatePropagation(); loupe(e); } }, true);
const calEnd = e => { calPtrs.delete(e.pointerId); if (calMulti) { calDown = null; if (!calPtrs.size) { calMulti = false; if (ptMode === 2) controls.enabled = false; } return true; } return false; };
renderer.domElement.addEventListener("pointercancel", e => { calEnd(e); calDown = null; $("loupe").hidden = true; }, true);
renderer.domElement.addEventListener("pointerup", e => { if (calEnd(e)) return; if (!ptMode || !calDown) return; if (ptMode === 2) e.stopImmediatePropagation(); $("loupe").hidden = true;
  if (ptMode === 1 && (Math.hypot(e.clientX - calDown.x, e.clientY - calDown.y) > 16)) { calDown = null; return; } calDown = null;   // un glisser : la vue a tourné, pas de point
  if (ptMode === 1) { const h = pick(e); if (!h) { calMsg("Ce toucher n'a pas atteint la maquette : touchez un mur, une baie ou le toit."); return; }
    let pt = h.point.clone();
    if (h.face) { const g = h.object.geometry.attributes.position; let best = null, bd = 0.35;   // accroche au sommet le plus proche (angle de mur, coin de baie)
      for (const k of [h.face.a, h.face.b, h.face.c]) { const v = new THREE.Vector3().fromBufferAttribute(g, k).applyMatrix4(h.object.matrixWorld), d = v.distanceTo(h.point); if (d < bd) { bd = d; best = v; } }
      if (best) pt = best; }
    calPts.push({m: [pt.x, pt.y, pt.z], p: null}); ptMode = 2; controls.enabled = false; $("ovR").value = 100; $("ovR").oninput(); }
  else { const uv = frameUV(e); if (uv[0] < 0 || uv[0] > 1 || uv[1] < 0 || uv[1] > 1) { calMsg("Relâchez à l'intérieur du cadre de la photo."); return; }
    calPts[calPts.length - 1].p = uv; controls.enabled = true; const n = calPts.filter(q => q.p).length;
    ptMode = 1; $("ovR").value = 20; $("ovR").oninput(); if (n >= 4) fitCam(true); }
  calUI(); }, true);
$("pAdd").onclick = () => { if (ptMode) { if (ptMode === 2) calPts.pop(); ptMode = 0; controls.enabled = true; $("ovR").value = 50; $("ovR").oninput(); calUI(); return; }
  ptMode = 1; $("ovR").value = 20; $("ovR").oninput(); calUI(); };
$("pUndo").onclick = () => { calPts.pop(); ptMode = 0; controls.enabled = true; calUI(); };
$("pClr").onclick = () => { calPts = []; ptMode = 0; controls.enabled = true; calUI(); };
$("pFit").onclick = () => { if (ptMode === 2) calPts.pop(); ptMode = 0; controls.enabled = true; $("ovR").value = 50; $("ovR").oninput(); calUI(); fitCam(false); };
// caméra sans roulis (comme la visionneuse et Blender) : position, cap, inclinaison, focale ; moindres carrés (Levenberg-Marquardt), plusieurs départs
var LP = {lens: 28, w: 0.004};
function camAxes(yaw, pit){ const f = new THREE.Vector3(Math.sin(yaw) * Math.cos(pit), Math.sin(pit), -Math.cos(yaw) * Math.cos(pit));
  const r = new THREE.Vector3().crossVectors(f, new THREE.Vector3(0, 1, 0)).normalize(), u = new THREE.Vector3().crossVectors(r, f); return {f, r, u}; }
function resid(x, P){ const [px, py, pz, yaw, pit, ll] = x, {f, r, u} = camAxes(yaw, pit), th = 18 / Math.exp(ll), out = [];
  for (const q of P) { const d = new THREE.Vector3(q.m[0] - px, q.m[1] - py, q.m[2] - pz), z = d.dot(f);
    if (z < 0.1) { out.push(5, 5); continue; }
    out.push((0.5 + 0.5 * d.dot(r) / z / th - q.p[0]) * frameAR, (0.5 - 0.5 * d.dot(u) / z / (th / frameAR) - q.p[1])); }
  out.push((ll - Math.log(LP.lens)) * LP.w);   // a priori sur la focale : EXIF de la photo, sinon ~28 mm (téléphone)
  return out; }
function sse(v){ return v.reduce((a, b) => a + b * b, 0); }
function solve6(A, b){ const n = 6, M_ = A.map((row, i) => row.concat([b[i]]));
  for (let c = 0; c < n; c++) { let p = c; for (let r = c + 1; r < n; r++) if (Math.abs(M_[r][c]) > Math.abs(M_[p][c])) p = r; [M_[c], M_[p]] = [M_[p], M_[c]];
    if (Math.abs(M_[c][c]) < 1e-12) return null; for (let r = 0; r < n; r++) if (r !== c) { const k = M_[r][c] / M_[c][c]; for (let j = c; j <= n; j++) M_[r][j] -= k * M_[c][j]; } }
  return M_.map((row, i) => row[n] / row[i]); }
function lm(x0, P){ let x = x0.slice(), e = sse(resid(x, P)), lam = 1e-3;
  for (let it = 0; it < 120; it++) { const r0 = resid(x, P), J = [];
    for (let k = 0; k < 6; k++) { const h = k < 3 ? 1e-3 * Math.max(1, size * 0.01) : 1e-4, x1 = x.slice(); x1[k] += h; const r1 = resid(x1, P); J.push(r1.map((v, i) => (v - r0[i]) / h)); }
    const A = [...Array(6)].map((_, i) => [...Array(6)].map((_, j) => J[i].reduce((a, v, t) => a + v * J[j][t], 0))), g = J.map(Ji => Ji.reduce((a, v, t) => a + v * r0[t], 0));
    let ok = false;
    for (let tries = 0; tries < 8 && !ok; tries++) { const Ad = A.map((row, i) => row.map((v, j) => i === j ? v * (1 + lam) + 1e-9 : v)), dx = solve6(Ad, g.map(v => -v));
      if (!dx) { lam *= 10; continue; } const xn = x.map((v, i) => v + dx[i]); xn[5] = Math.max(Math.log(10), Math.min(Math.log(150), xn[5])); xn[4] = Math.max(-1.3, Math.min(1.3, xn[4]));
      const en = sse(resid(xn, P)); if (en < e) { const gain = e - en; x = xn; e = en; lam = Math.max(1e-7, lam / 3); ok = true; if (gain < 1e-12) it = 999; } else lam *= 8; }
    if (!ok) break; }
  return {x, e}; }
function fitCam(quiet){ const P = calPts.filter(q => q.p); if (P.length < 4) { toast("Il faut au moins 4 points."); return; }
  const d0 = controls.target.clone().sub(cam.position).normalize(), lens0 = +$("cLens").value, starts = [];
  starts.push([cam.position.x, cam.position.y, cam.position.z, Math.atan2(d0.x, -d0.z), Math.asin(Math.max(-1, Math.min(1, d0.y))), Math.log(lens0)]);
  const cen = P.reduce((a, q) => a.add(new THREE.Vector3(...q.m)), new THREE.Vector3()).multiplyScalar(1 / P.length), g = groundY();
  for (let k = 0; k < 12; k++) for (const R of [size * 0.9, size * 1.6]) for (const lens of [24, 35]) { const a = k / 12 * 2 * Math.PI, pos = new THREE.Vector3(cen.x + R * Math.sin(a), g + 1.6, cen.z - R * Math.cos(a)), dd = cen.clone().sub(pos).normalize();
    starts.push([pos.x, pos.y, pos.z, Math.atan2(dd.x, -dd.z), Math.asin(dd.y), Math.log(lens)]); }
  // points tous sur un même plan (une seule façade) : la focale et la distance se confondent
  const pm = P.map(q => new THREE.Vector3(...q.m)), cov = [0, 1, 2].map(i => [0, 1, 2].map(j => pm.reduce((a, v) => a + (v.getComponent(i) - cen.getComponent(i)) * (v.getComponent(j) - cen.getComponent(j)), 0) / pm.length));
  const det = cov[0][0] * (cov[1][1] * cov[2][2] - cov[1][2] * cov[2][1]) - cov[0][1] * (cov[1][0] * cov[2][2] - cov[1][2] * cov[2][0]) + cov[0][2] * (cov[1][0] * cov[2][1] - cov[1][1] * cov[2][0]);
  const tr = cov[0][0] + cov[1][1] + cov[2][2], flat = det < Math.pow(tr / 3, 3) * 0.004, ex = (SH[calibK] || {}).lens;
  LP = {lens: ex || 28, w: ex ? (flat ? 0.2 : 0.08) : (flat ? 0.05 : 0.004)};
  if (ex) starts.forEach(x0 => x0[5] = Math.log(ex));
  let best = null; for (const x0 of starts) { const s_ = lm(x0, P); if (!best || s_.e < best.e) best = s_; }
  const [px, py, pz, yaw, pit, ll] = best.x, {f} = camAxes(yaw, pit), rf = $("frameG").getBoundingClientRect();
  const rms = Math.sqrt(best.e / P.length / 2) * rf.height, lens = Math.exp(ll), pos = new THREE.Vector3(px, py, pz);
  anim = null; cam.position.copy(pos); controls.target.copy(pos.clone().add(f.multiplyScalar(Math.max(3, pos.distanceTo(cen))))); useLens(Math.round(lens)); $("cLv").textContent = Math.round(lens);
  controls.update(); dirty = true;
  const msg = "Caméra ajustée : focale " + Math.round(lens) + " mm, hauteur " + (py - g).toFixed(2).replace(".", ",") + " m, écart moyen " + Math.round(rms) + " px" + (rms > 12 ? " : un point est sans doute mal placé, vérifiez les paires." : ".") + (flat ? (ex ? " Points sur un même plan : focale tirée de la photo (" + Math.round(ex) + " mm)." : " Tous les points sont sur un même plan : ajoutez-en sur une autre façade, le faîte ou le sol pour fixer la focale.") : "");
  if (quiet && ptMode) { toast(msg); return; }
  $("calInfo").dataset.keep = "1"; $("calInfo").textContent = msg + " Validez si la maquette colle à la photo."; clearTimeout(calMsgT); calMsgT = setTimeout(() => { delete $("calInfo").dataset.keep; calUI(); }, 8000);
  toast(msg); }

// ---------- base de l'artifact : caméras (gardées partout, lisibles par Claude) et galerie des rendus
var DB = null, dbSeen = null;
function camBody(c){ const o = {}; ["name", "pos", "target", "lens", "ar", "photo", "pts", "sent"].forEach(k => { if (c[k] !== undefined) o[k] = c[k]; }); o.t = c.t || +String(c.id).replace(/\D/g, "").slice(0, 13) || Date.now(); return o; }
async function dbCam(x){ if (!DB) return; try { if (x && x.del) await DB.collection(COLP + "cameras").doc(x.del).delete(); else if (x && x.id) await DB.collection(COLP + "cameras").doc(x.id).set(camBody(x)); }
  catch (e) { if (e && e.code === "invalid_argument") toast("Caméras gardées seulement sur cet appareil (pas le droit d'écrire ici)."); } }
var GALDB = [];
(async () => { try { const d = await window.claude?.use?.("db"); if (!d) return; DB = d;
  DB.collection(COLP + "cameras").onSnapshot(snap => {
    const remote = snap.docs.filter(x => x.exists).map(x => Object.assign({id: x.id}, x.data())), rIds = new Set(remote.map(r => r.id));
    const first = dbSeen === null, local = first ? cams.filter(c => !rIds.has(c.id)) : [];
    // au premier passage, les caméras de cet appareil (ou de la publication) qui manquent dans la base y sont copiées
    cams = remote.concat(local).sort((a, b) => (a.t || 0) - (b.t || 0)); dbSeen = rIds;
    try { localStorage.setItem(CKEY, JSON.stringify(cams)); } catch (e) {} strip(); badge();
    if (first) local.reduce((p, c) => p.then(() => dbCam(c)), Promise.resolve());
  }, () => {});
  DB.collection(COLP + "galerie").onSnapshot(snap => { GALDB = snap.docs.filter(x => x.exists).map(x => Object.assign({id: x.id}, x.data())); galSync(); }, () => {});
} catch (e) {} })();

// ---------- galerie : rendus Blender et Krea, rangés par caméra
const KIND = {blender: "Blender", krea: "Krea", photo: "Photo", lumion: "Lumion", pdf: "Planche PDF", vue: "Vue 3D"};
var GAL = [], galF = "tout", galVer = "", galGrp = "cam", lbList = [], lbI = 0, lbCmpOn = false;
const vShort = v => String(v || "").split("—")[0].trim();
(function(){ let z = innerWidth < 600 ? 150 : 230; try { z = +localStorage.getItem("galZ") || z; } catch (e) {} document.documentElement.style.setProperty("--gz", z + "px"); $("galZ").value = z; })();
$("galZ").oninput = () => { document.documentElement.style.setProperty("--gz", $("galZ").value + "px"); try { localStorage.setItem("galZ", $("galZ").value); } catch (e) {} };
$("galBody").addEventListener("wheel", e => { if (!e.ctrlKey) return; e.preventDefault(); const z = $("galZ"); z.value = Math.max(+z.min, Math.min(+z.max, +z.value - Math.sign(e.deltaY) * 30)); z.oninput(); }, {passive: false});
document.querySelectorAll("#galK button").forEach(b => b.onclick = () => { galF = b.dataset.k; galRender(); });
$("galV").onchange = () => { galVer = $("galV").value; galRender(); }; $("galG").onchange = () => { galGrp = $("galG").value; galRender(); };
function galSrc(g){ return g.src || (g.asset ? "/_blob/" + g.asset : g.url && /^(https:|\/_blob\/)/.test(g.url) ? g.url : ""); }
function galThumb(g){ return g.kind === "pdf" ? (g.thumb ? "/_blob/" + g.thumb : "data:image/svg+xml," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 100"><rect width="160" height="100" fill="#e9e4dc"/><text x="80" y="58" font-family="system-ui" font-size="22" font-weight="700" text-anchor="middle" fill="#7a3b2e">PDF</text></svg>')) : galSrc(g); }
function galSync(){
  const emb = (window.GALLERY || []).concat(RENDERS.map(r => ({id: r.id, kind: "krea", title: r.title, src: r.src, cam: r.cam && r.cam.id, camName: r.cam && r.cam.name})));
  const seen = new Set(); GAL = GALDB.concat(emb).filter(g => galSrc(g) && !seen.has(g.id) && seen.add(g.id)).sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
  if (typeof demSync === "function") demSync(); else { $("gBadge").hidden = !GAL.length; $("gBadge").textContent = GAL.length; } if (!$("gal").hidden) galRender(); if (camEdit) rendersRow(curCam()); }
function galCamName(g){ const c = cams.find(x => x.id === g.cam); return (c && c.name) || g.camName || (g.kind === "photo" ? "Photos de référence" : g.kind === "pdf" ? "Planches" : "Sans caméra"); }
function galRender(){ $("galSub").hidden = galTab !== "img";
  if (galTab !== "img") { const body = $("galBody"); body.innerHTML = ""; (galTab === "cam" ? camsTab : demTab)(body); return; }
  const vs = [...new Set(GAL.map(g => g.version).filter(Boolean))].sort();
  document.querySelectorAll("#galK button").forEach(b => b.classList.toggle("on", b.dataset.k === galF));
  const sv = $("galV"); sv.innerHTML = ""; [["", "Toutes les versions"]].concat(vs.map(v => [v, "Version " + v])).forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; sv.appendChild(o); });
  if (galVer && !vs.includes(galVer)) galVer = ""; sv.value = galVer; sv.hidden = vs.length < 2; $("galG").value = galGrp; $("galG").hidden = vs.length < 2;
  const list = GAL.filter(g => (galF === "tout" || g.kind === galF) && (!galVer || g.version === galVer));
  $("galT").textContent = list.length + " image" + (list.length > 1 ? "s" : ""); const body = $("galBody"); body.innerHTML = "";
  if (!list.length) { const e = document.createElement("div"); e.className = "empty"; e.textContent = GAL.length ? "Aucune image pour ce filtre." : "Pas encore d'image. Les rendus Blender et Krea que je fais pour ce projet arriveront ici, rangés par caméra."; body.appendChild(e); return; }
  const byVer = galGrp === "ver" && vs.length > 1, groups = {}; list.forEach(g => { const k = byVer ? (g.version || "—") : (g.cam || "_"); (groups[k] = groups[k] || []).push(g); });
  Object.keys(groups).sort((a_, b_) => byVer ? a_.localeCompare(b_) : 0).forEach(k => { const h = document.createElement("h3"), sp = document.createElement("span"); sp.textContent = byVer ? "Version " + k : "📷 " + galCamName(groups[k][0]); h.appendChild(sp);
    if (!byVer && cams.some(x => x.id === k)) { const b = document.createElement("button"); b.textContent = "Voir dans la 3D"; b.onclick = () => { galClose(); openCam(k); }; h.appendChild(b); }
    body.appendChild(h); const gg = document.createElement("div"); gg.className = "gg";
    groups[k].forEach(g => { const f = document.createElement("figure"), im = document.createElement("img"), cap = document.createElement("figcaption");
      im.loading = "lazy"; im.src = galThumb(g); im.alt = (KIND[g.kind] || "Image") + " " + (g.title || "");
      const tt = document.createElement("b"), mt = document.createElement("div"); mt.className = "m"; tt.textContent = g.title || (KIND[g.kind] || "Image");
      const i1 = document.createElement("i"); i1.className = g.kind === "krea" ? "k" : ""; i1.textContent = KIND[g.kind] || "Image"; mt.appendChild(i1);
      if (g.version) { const i = document.createElement("i"); i.textContent = "v. " + vShort(g.version); mt.appendChild(i); }
      if (byVer) { const i = document.createElement("span"); i.textContent = "📷 " + galCamName(g); mt.appendChild(i); }
      const C = g.controle; if (C && C.materiaux) { const i = document.createElement("span"); const ok = C.materiaux.every(r => r.etat === "ok");
        i.textContent = C.verdict === "conforme" ? "✅ validé" : C.verdict === "reprendre" ? "↻ à reprendre" : C.verdict === "corrige" ? "🛠 corrigé" : ok ? "✓ contrôlé" : "⚠️ à vérifier"; mt.appendChild(i); }
      cap.append(tt, mt); f.title = [g.title, g.version ? "Version " + g.version : null, "📷 " + galCamName(g)].filter(Boolean).join("\n");
      f.append(im, cap); if (PDFSEL) { const ck = document.createElement("span"); ck.className = "ck"; ck.textContent = PDFSEL.has(g.id) ? "✓" : ""; f.appendChild(ck); f.classList.toggle("sel", PDFSEL.has(g.id)); }
      f.onclick = () => { if (PDFSEL) { PDFSEL.has(g.id) ? PDFSEL.delete(g.id) : PDFSEL.add(g.id); pdfSync(); galRender(); return; } lbOpen(list, list.indexOf(g)); }; gg.appendChild(f); });
    body.appendChild(gg); }); }
function galOpen(t){ closeSheets(); if (document.body.classList.contains("split")) setSplit(false); if (t) { galTab = t; document.querySelectorAll("#galTabs button").forEach(x => x.classList.toggle("on", x.dataset.t === t)); } $("gal").hidden = false; document.body.classList.add("galon"); $("bGal").classList.add("on"); galRender(); }
function galClose(){ $("gal").hidden = true; $("bGal").classList.remove("on"); document.body.classList.remove("galon"); }
$("bGal").onclick = () => { if (!$("gal").hidden) { galClose(); return; } galOpen(); $("bGal").classList.add("on"); }; $("galX").onclick = galClose;
function lbPair(g){ return GAL.find(x => x !== g && x.cam && x.cam === g.cam && x.kind !== g.kind && (x.kind === "blender" || g.kind === "blender") && (x.version || "") === (g.version || ""))
  || GAL.find(x => x !== g && x.cam && x.cam === g.cam && x.kind === g.kind && (x.version || "A") !== (g.version || "A")); }
function lbShow(){ const g = lbList[lbI]; if (!g) return; const p = lbPair(g);
  $("lbA").src = galThumb(g); $("lbAnn").hidden = g.kind === "pdf"; $("lbInfo").textContent = (KIND[g.kind] || "Image") + (g.title ? " · " + g.title : "") + " — 📷 " + galCamName(g) + (g.version ? " · version " + g.version : "") + "  (" + (lbI + 1) + "/" + lbList.length + ")";
  $("lbCmpB").hidden = !p; if (!p) lbCmpOn = false; $("lbCmpB").classList.toggle("on", lbCmpOn); $("lbCmp").hidden = $("lbLine").hidden = $("lbCmpRow").hidden = !lbCmpOn;
  if (lbCmpOn) { const ver = p.kind === g.kind, a_ = ver ? ((g.version || "A") < (p.version || "A") ? g : p) : (g.kind === "blender" ? g : p), b_ = a_ === g ? p : g;
    $("lbA").src = galSrc(a_); $("lbB").src = galSrc(b_); $("lbCmpL").textContent = ver ? "Version " + (a_.version || "A") : "Blender"; $("lbCmpR").textContent = ver ? "Version " + (b_.version || "A") : "Krea"; lbCut(); }
  ctlShow(g); $("lbCam").hidden = !cams.some(x => x.id === g.cam); $("lbPrev").disabled = lbI === 0; $("lbNext").disabled = lbI >= lbList.length - 1; }
// contrôle des matériaux d'un rendu Krea (écrit par Claude après krea-check) : l'utilisateur valide ou demande une reprise
let ctlSel = new Set();
function ctlShow(g){ const C = g && g.controle, box_ = $("lbCtl"); box_.hidden = !C || !C.materiaux; if (box_.hidden) return;
  const ic = {ok: "✅", attention: "⚠️", faux: "❌"}, V = {conforme: "✅ validé", reprendre: "↻ reprise demandée", corrige: "🛠 corrigé, à revoir"};
  $("lbCtlH").innerHTML = ""; $("lbCtlH").append("Contrôle des matériaux "); if (C.verdict) { const v = document.createElement("span"); v.className = "v"; v.textContent = "· " + (V[C.verdict] || C.verdict); $("lbCtlH").appendChild(v); }
  ctlSel = new Set(C.verdict ? (C.points || []) : C.materiaux.filter(r => r.etat !== "ok").map(r => r.materiau));
  const L = $("lbCtlL"); L.innerHTML = "";
  C.materiaux.forEach(r => { const d = document.createElement("div"), sw = document.createElement("i"), sp = document.createElement("span"), em = document.createElement("em");
    d.className = "r" + (ctlSel.has(r.materiau) ? " sel" : ""); sw.style.background = "rgb(" + (r.mesure || [128, 128, 128]).join(",") + ")"; sw.title = "mesuré";
    sp.textContent = (ic[r.etat] || "") + " " + (r.nom && r.nom !== r.materiau ? r.nom : r.materiau.replace(/_/g, " ")); em.textContent = r.reference === "base Blender" ? "comme la base" : "fiche";
    d.append(sw, sp, em); d.setAttribute("role", "button"); d.setAttribute("aria-pressed", ctlSel.has(r.materiau));
    d.onclick = () => { ctlSel.has(r.materiau) ? ctlSel.delete(r.materiau) : ctlSel.add(r.materiau); d.classList.toggle("sel"); d.setAttribute("aria-pressed", ctlSel.has(r.materiau)); };
    L.appendChild(d); });
  $("lbCtlV").textContent = C.a_verifier ? "Vérifié à l'œil : " + C.a_verifier : "Touchez un matériau pour le marquer à reprendre."; $("lbCtlN").value = ""; }
async function ctlSend(verdict){ const g = lbList[lbI]; if (!g || !g.controle) return; const pts = [...ctlSel], note = $("lbCtlN").value.trim();
  if (verdict === "reprendre" && !pts.length && !note) { toast("Touchez le ou les matériaux à reprendre, ou écrivez une remarque."); return; }
  const C = Object.assign({}, g.controle, {verdict, points: verdict === "reprendre" ? pts : [], remarque: note || null, date_verdict: new Date().toISOString().slice(0, 16)}); g.controle = C;
  if (DB && g.id) { try { await DB.collection(COLP + "galerie").doc(g.id).update({controle: C}); } catch (e) {} }
  if (verdict === "reprendre") {
    if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
    try { await CM.sendToClaude({anchor: await CM.anchorFor($("title")), text: ctxT("Contrôle d'un rendu Krea : à reprendre\nV. galerie=" + g.id + "; cam=" + (g.cam || "") + (g.version ? "; version=" + g.version : "") + "; points=" + pts.join(",") + (note ? "; remarque=" + note.replace(/;/g, ",") : ""))});
      demAdd({resume: "Reprise d'un rendu Krea · " + (pts.join(", ") || "remarque"), type: "krea", cams: g.cam ? [g.cam] : []}); toast("Demande de reprise envoyée."); } catch (e) { toast("Envoi impossible : " + (e && e.message || e)); return; } }
  else toast("Rendu validé."); ctlShow(g); }
$("lbOk").onclick = () => ctlSend("conforme"); $("lbRe").onclick = () => ctlSend("reprendre");
function lbCut(){ const v = +$("lbR").value; $("lbCmp").style.clipPath = "inset(0 0 0 " + v + "%)"; $("lbLine").style.left = v + "%"; }
function lbOpen(list, i){ lbList = list; lbI = Math.max(0, i); lbCmpOn = false; $("lb").hidden = false; lbShow(); }
$("lbR").oninput = lbCut; $("lbX").onclick = () => { $("lb").hidden = true; };
$("lbPrev").onclick = () => { if (lbI > 0) { lbI--; lbShow(); } }; $("lbNext").onclick = () => { if (lbI < lbList.length - 1) { lbI++; lbShow(); } };
$("lbCmpB").onclick = () => { lbCmpOn = !lbCmpOn; lbShow(); };
$("lbCam").onclick = () => { const g = lbList[lbI]; $("lb").hidden = true; galClose(); openCam(g.cam); $("ovR").value = 100; setOverlay(galSrc(g), KIND[g.kind] || "Image"); };
let lbX0 = null; $("lbStage").addEventListener("pointerdown", e => { lbX0 = lbCmpOn ? null : e.clientX; });
$("lbStage").addEventListener("pointerup", e => { if (lbX0 == null) return; const dx = e.clientX - lbX0; lbX0 = null; if (Math.abs(dx) > 50) (dx < 0 ? $("lbNext") : $("lbPrev")).click(); });
addEventListener("keydown", e => { if ($("lb").hidden) return; if (e.key === "ArrowLeft") $("lbPrev").click(); if (e.key === "ArrowRight") $("lbNext").click(); if (e.key === "Escape") $("lbX").click(); });
galSync();

// ---------- rendus en lot : caméras × versions, Blender seul ou Blender + Krea, une seule demande
const BT = {cams: new Set(), vers: new Set(), type: "krea", amb: "soleil", photo: true, q: "finale"};
function bAmbBuild(){ if ($("bAmb").children.length) return;   // AMB est défini plus bas : construit à la première ouverture
  AMB.filter(a_ => a_[0] !== "photo").forEach(([k, t]) => { const b = document.createElement("button"); b.textContent = t; b.dataset.k = k; b.onclick = () => { BT.amb = k; bSync(); }; $("bAmb").appendChild(b); }); }
function bVersList(){ return (window.VERSIONS || []).map(v => v.name); }
function bBuild(){ const bc = $("bCams"); bc.innerHTML = "";
  cams.forEach(c => { const b = document.createElement("button"); b.textContent = "📷 " + (c.name || c.id) + (c.photo != null ? " 📎" : ""); b.dataset.id = c.id; b.onclick = () => { BT.cams.has(c.id) ? BT.cams.delete(c.id) : BT.cams.add(c.id); bSync(); }; bc.appendChild(b); });
  const V = bVersList(), bv = $("bVers"); bv.innerHTML = ""; $("bVerBox").hidden = V.length < 2;
  V.forEach(v => { const b = document.createElement("button"); b.textContent = "Version " + v; b.dataset.v = v; b.onclick = () => { BT.vers.has(v) ? BT.vers.delete(v) : BT.vers.add(v); bSync(); }; bv.appendChild(b); }); }
function bSync(){ $("bCams").querySelectorAll("button").forEach(b => b.classList.toggle("on", BT.cams.has(b.dataset.id)));
  $("bVers").querySelectorAll("button").forEach(b => b.classList.toggle("on", BT.vers.has(b.dataset.v)));
  $("bTypeB").classList.toggle("on", BT.type === "blender"); $("bTypeK").classList.toggle("on", BT.type === "krea"); $("bKBox").hidden = BT.type !== "krea";
  $("bQBox").hidden = BT.type !== "blender"; $("bQx").classList.toggle("on", BT.q === "express"); $("bQf").classList.toggle("on", BT.q !== "express");
  $("bAmb").querySelectorAll("button").forEach(b => b.classList.toggle("on", b.dataset.k === BT.amb)); $("bPhoto").classList.toggle("on", BT.photo);
  $("bAllC").textContent = BT.cams.size === cams.length && cams.length ? "Aucune" : "Toutes";
  $("btSun").textContent = SUN.real ? "Soleil réel : le " + new Date(SUN.date + "T12:00").toLocaleDateString("fr-BE", {day: "numeric", month: "long"}) + " à " + hLabel(SUN.hr) + " (réglable avec ☀)." : "Lumière : celle de l'ambiance (ou le vrai soleil, avec ☀).";
  const nv = bVersList().length > 1 ? BT.vers.size : 1, n = BT.cams.size * nv;
  $("bSum").textContent = !n ? "Choisissez au moins une caméra" + (bVersList().length > 1 && !BT.vers.size ? " et une version." : ".") :
    n + " image" + (n > 1 ? "s" : "") + " (" + BT.cams.size + " caméra" + (BT.cams.size > 1 ? "s" : "") + (bVersList().length > 1 ? " × " + nv + " version" + (nv > 1 ? "s" : "") : "") + ")" + (BT.type === "krea" ? " · " + n + " rendu" + (n > 1 ? "s" : "") + " Krea (crédits)" : " · Blender, gratuit");
  $("bOk").disabled = !n; }
function openBatch(){ galClose(); if (!cams.length) { toast("Posez d'abord une caméra (＋ en haut de l'écran)."); return; }
  if (!BT.cams.size) cams.forEach(c => BT.cams.add(c.id)); if (!BT.vers.size && curVersion) BT.vers.add(curVersion);
  bAmbBuild(); bBuild(); bSync(); openSheet($("mBatch")); }
$("tBatch").onclick = openBatch; $("galBatch").onclick = openBatch; $("bCancel").onclick = () => closeSheets();
$("bAllC").onclick = () => { if (BT.cams.size === cams.length) BT.cams.clear(); else cams.forEach(c => BT.cams.add(c.id)); bSync(); };
$("bTypeB").onclick = () => { BT.type = "blender"; bSync(); }; $("bTypeK").onclick = () => { BT.type = "krea"; bSync(); }; $("bPhoto").onclick = () => { BT.photo = !BT.photo; bSync(); };
$("bQx").onclick = () => { BT.q = "express"; bSync(); }; $("bQf").onclick = () => { BT.q = "finale"; bSync(); };
$("bOk").onclick = async () => {
  if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
  try { const can = await CM.canSendToClaude(); if (can !== "available") { toast("L'envoi à Claude n'est pas disponible pour l'instant."); return; } } catch (e) {}
  const V = bVersList().length > 1 ? [...BT.vers] : [null], lines = [], note = $("btNote").value.trim();
  cams.filter(c => BT.cams.has(c.id)).forEach(c => V.forEach(v => {
    const photo = BT.type === "krea" && BT.photo && c.photo != null && SH[c.photo];
    const prm = ["id=" + c.id, "nom=" + (c.name || ""), "type=" + BT.type, BT.type === "blender" && BT.q === "express" ? "qualite=express" : null, "mode=" + (photo ? "photo" : "batiment"), photo ? "photo=" + c.photo + ":" + SH[c.photo].name.replace(/[;\]]/g, " ") : null,
      "ambiance=" + (photo ? "photo" : BT.amb), "soleil=" + (SUN.real ? sunMoment() : "ambiance"), "cadre=" + (c.ar || 1.6).toFixed(3), v ? "version=" + v : null, propsParam()].filter(Boolean).join("; ");
    lines.push("K. [krea:cam:" + c.pos.map(x => (+x).toFixed(2)).join(",") + ">" + c.target.map(x => (+x).toFixed(2)).join(",") + "|" + c.lens + "mm] " + prm); }));
  const parts = []; let cur = [];
  lines.forEach(l => { if ((cur.join("\n") + l).length > 3500) { parts.push(cur); cur = []; } cur.push(l); }); parts.push(cur);
  try { const anchor = await CM.anchorFor($("title"));
    for (let i = 0; i < parts.length; i++) await CM.sendToClaude({anchor, text: ctxT("Demande de rendus en lot (visionneuse) : " + lines.length + " image(s)" + (parts.length > 1 ? " — partie " + (i + 1) + "/" + parts.length : "") + "\n" + parts[i].join("\n") + (note && i === parts.length - 1 ? "\nRemarque : " + note : ""))});
    cams.filter(c => BT.cams.has(c.id)).forEach(c => c.sent = true); saveCams(cams.filter(c => BT.cams.has(c.id)));
    demAdd({resume: "Lot · " + lines.length + " image(s) · " + (BT.type === "krea" ? "Blender + Krea" : "Blender seul") + (V[0] ? " · versions " + V.join(", ") : ""), cams: [...BT.cams], type: BT.type, note: note || ""}); $("btNote").value = ""; closeSheets();
    toast("Demande envoyée : " + lines.length + " image(s). Elles arriveront dans la Galerie."); }
  catch (e) { toast(e && e.code === "consent_required" ? "Autorisez la page à commenter, puis réessayez." : "L'envoi a échoué (" + (e && e.code || "erreur") + ")."); } };

// ---------- dictée des commentaires et remarques (micro de la page ; sinon le micro du clavier du téléphone)
var DICT = null, micT = null;
const MICS = ["nX", "kNote", "btNote", "mdX"].map(id => { const ta = $(id); if (!ta) return null;
  const w = document.createElement("div"); w.className = "micw"; ta.parentNode.insertBefore(w, ta); w.appendChild(ta);
  const b = document.createElement("button"); b.type = "button"; b.className = "mic"; b.textContent = "🎤"; b.hidden = true; b.setAttribute("aria-label", "Dicter"); w.appendChild(b);
  const pv = document.createElement("div"); pv.className = "micp"; w.after(pv);
  const tip = document.createElement("div"); tip.className = "mictip"; tip.hidden = true; tip.textContent = "Pour dicter : touchez le micro 🎤 du clavier de votre téléphone."; pv.after(tip);
  b.onclick = () => micToggle(ta); return {ta, b, pv, tip}; }).filter(Boolean);
function micOff(){ MICS.forEach(m => { m.b.hidden = true; m.tip.hidden = false; }); }
function micDraw(){ const on = DICT && DICT.active(); MICS.forEach(m => { const me = on && micT === m.ta; m.b.classList.toggle("rec", !!me); m.b.textContent = me ? "⏹" : "🎤"; m.b.setAttribute("aria-label", me ? "Arrêter la dictée" : "Dicter"); if (!me) m.pv.textContent = ""; }); }
function micToggle(ta){ if (!DICT) return;
  if (DICT.active() && micT === ta) { DICT.stop().catch(() => {}); return; }
  if (DICT.active()) DICT.stop().catch(() => {});
  micT = ta; const p = DICT.start(); micDraw();   // appelé directement depuis le toucher, rien d'attendu avant
  p.catch(e => { const c = e && e.code; micDraw();
    if (c === "not_granted") { toast("Micro refusé pour cette page : la dictée reste coupée (menu Permissions de l'artifact pour la rétablir)."); micOff(); }
    else if (c === "unavailable") micOff();
    else if (c === "rate_limited") toast("Dictée occupée, réessayez dans un instant.");
    else if (c && c !== "stopped" && c !== "dismissed") toast("La dictée n'a pas marché (" + c + ")."); }); }
(async () => { let d = null; try { d = await window.claude?.use?.("dictation"); } catch (e) {}
  if (!d) { if (matchMedia("(pointer:coarse)").matches) MICS.forEach(m => m.tip.hidden = false); return; }
  DICT = d; MICS.forEach(m => m.b.hidden = false);
  d.onPartial(({text}) => { const m = MICS.find(x => x.ta === micT); if (m) m.pv.textContent = text; });
  d.onFinal(({text}) => { if (!micT) return; micT.value = micT.value ? micT.value + text : text.replace(/^\s+/, ""); micT.dispatchEvent(new Event("input")); });
  d.onState(({state, reason}) => { micDraw(); if (state === "idle" && reason === "unavailable") micOff(); });
})();
function micStop(){ if (DICT && DICT.active()) DICT.stop().catch(() => {}); }

// ---------- Atelier 3D : changer de projet
if (PJ && window.PROJETS) { document.body.classList.add("atelier"); if (!CLIENT) { $("homeBtn").hidden = false; $("homeBtn").onclick = () => { location.hash = "accueil"; location.reload(); }; }
  $("title").addEventListener("click", () => { const L = $("pjList"); L.innerHTML = "";
    window.PROJETS.forEach(p => { const b = document.createElement("button"), t = document.createElement("b"), sm = document.createElement("small");
      t.textContent = p.nom || p.id; sm.textContent = [p.phase ? "phase " + p.phase : null, p.date ? "mis à jour le " + new Date(p.date).toLocaleDateString("fr-BE") : null].filter(Boolean).join(" · ");
      b.append(t, sm); b.className = p.id === PJ.id ? "on" : ""; b.onclick = () => { if (p.id === PJ.id) { closeSheets(); return; }
        try { localStorage.setItem("atelier:dernier", p.id); } catch (e) {} location.hash = p.id; location.reload(); }; L.appendChild(b); });
    openSheet($("mProj")); });
  $("pjHome").onclick = () => { location.hash = "accueil"; location.reload(); };
  const du = PJ.drive && /^https:\/\/drive\.google\.com\//.test(PJ.drive.url || "") ? PJ.drive.url : null;   // dossier Drive du projet
  if (du) { $("pjDrive").href = du; $("pjDrive").hidden = false; }
}
if (CLIENT) document.body.classList.remove("atelier");

// ---------- Notes : commenter, questions de Claude, brouillons, envoi
function notesSheet(){ const L = $("ntList"); L.innerHTML = ""; const qn = (window.QUESTIONS || []).filter(q => !q.done).length;
  $("ntQn").textContent = qn ? "(" + qn + ")" : ""; $("ntQ").disabled = !(window.QUESTIONS || []).length;
  const pc = pendingCams(); $("ntH").textContent = notes.length || pc.length ? "Vos notes pas encore envoyées" : "Aucune note en attente";
  pendingList(L, i => { closeSheets(); if (typeof editNote === "function") editNote(i); });
  $("ntClear").hidden = (notes.length + pc.length) < 2; chatLink($("ntChat"));
  $("ntSend").disabled = !(notes.length + pc.length); $("ntSend").textContent = notes.length + pc.length ? "Envoyer à Claude (" + (notes.length + pc.length) + ")" : "Envoyer à Claude"; }
$("bNotes").onclick = () => { if ($("mNotes").classList.contains("open")) { closeSheets(); return; } if (noteMode) { $("bNote").click(); } notesSheet(); openSheet($("mNotes")); };
$("ntAdd").onclick = () => { closeSheets(); if (!noteMode) $("bNote").click(); syncTb(); };
$("ntQ").onclick = () => { closeSheets(); $("bQ").click(); };
$("ntSend").onclick = () => { closeSheets(); $("bSend").click(); };
$("ntClear").onclick = () => { const n = notes.length + pendingCams().length; if (!confirmTwice($("ntClear"))) return;
  notes = []; saveNotes(); pendingCams().forEach(c => c.sent = true); saveCams(cams); notesSheet(); toast(n + " élément(s) retiré(s) de l'envoi."); };
// pas de boîte de dialogue du navigateur : un second appui confirme
function confirmTwice(b){ if (b.dataset.arm) { delete b.dataset.arm; b.textContent = "Tout retirer"; return true; }
  b.dataset.arm = "1"; b.textContent = "Retirer tout ? Touchez encore"; setTimeout(() => { if (b.dataset.arm) { delete b.dataset.arm; b.textContent = "Tout retirer"; } }, 3000); return false; }
$("fabSend").onclick = () => $("bSend").click();
$("fabNote").onclick = () => { closeSheets(); if (typeof galClose === "function") galClose(); $("bNote").click(); };
function fabNoteSync(){ const on = typeof noteMode !== "undefined" && noteMode; $("fabNote").classList.toggle("on", on); $("fabNoteT").textContent = on ? "Touchez l'endroit… (annuler)" : "Commenter"; }
badge();

// ---------- essai de matériaux en direct
var MAT = {on: false, sel: null, ch: {}, orig: new Map(), cmp: false};
const RALJS = [["9016", "blanc", "#f1f0ea"], ["9010", "blanc pur", "#f4f1e1"], ["1015", "ivoire clair", "#e6d690"], ["7035", "gris clair", "#d7d7d7"], ["7039", "gris quartz", "#6c6960"],
  ["7030", "gris pierre", "#8b8c7a"], ["7012", "gris basalte", "#4e5754"], ["7016", "gris anthracite", "#293133"], ["7021", "gris noir", "#23282b"], ["9005", "noir", "#0a0a0a"],
  ["8017", "brun chocolat", "#45322e"], ["8003", "brun argile", "#804026"], ["3009", "rouge oxyde", "#642424"], ["6009", "vert sapin", "#31372b"], ["5011", "bleu acier", "#232833"]];
const BRICKS = [["rouge", "#8e402e"], ["rouge-brun nuancé", "#7a4031"], ["brun foncé", "#4f3328"], ["orangé", "#b0603c"], ["crème", "#d8c7a3"], ["gris clair", "#b7b4ad"], ["gris foncé", "#5d5b58"], ["blanc peint", "#e9e6df"], ["noir", "#2a2826"]];
const isBrick = n => /Brique|Murs|Crepi|Pierre|Bardage/.test(n), matName = n => (PARTS[n] || PARTS[n.replace(/_var\d+$/, "")] || n.replace(/_var\d+$/, "").replace(/_/g, " "));
function matsOf(name){ const out = []; meshes.forEach(m => { [].concat(m.material).forEach(mt => { if (mt && mt.name && (mt.name === name || mt.name.replace(/_var\d+$/, "") === name)) out.push(mt); }); }); return out; }
function grayMap(tex){ const img = tex && tex.image; if (!img || !img.width) return null;
  const cv = document.createElement("canvas"); cv.width = img.width; cv.height = img.height; const g = cv.getContext("2d"); g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, cv.width, cv.height), a = d.data; let sum = 0; for (let i = 0; i < a.length; i += 4) sum += 0.3 * a[i] + 0.59 * a[i + 1] + 0.11 * a[i + 2]; const mean = sum / (a.length / 4) || 128;
  for (let i = 0; i < a.length; i += 4) { const l = Math.min(255, (0.3 * a[i] + 0.59 * a[i + 1] + 0.11 * a[i + 2]) * 200 / mean); a[i] = a[i + 1] = a[i + 2] = l; }   // gris moyen ~200 : la teinte choisie reste fidèle
  g.putImageData(d, 0, 0); const t = new THREE.CanvasTexture(cv); t.wrapS = tex.wrapS; t.wrapT = tex.wrapT; t.repeat.copy(tex.repeat); t.offset.copy(tex.offset); t.encoding = tex.encoding; t.flipY = tex.flipY; return t; }
function matApply(name, hex){ matsOf(name).forEach(mt => { if (!MAT.orig.has(mt)) MAT.orig.set(mt, {color: mt.color.clone(), map: mt.map});
    if (hex == null) { const o = MAT.orig.get(mt); mt.color.copy(o.color); mt.map = o.map; }
    else { if (MAT.orig.get(mt).map && !mt.userData.gray) mt.userData.gray = grayMap(MAT.orig.get(mt).map); if (mt.userData.gray) mt.map = mt.userData.gray; mt.color.set(hex); if (renderer.outputEncoding === THREE.sRGBEncoding && mt.color.convertSRGBToLinear) mt.color.convertSRGBToLinear(); if (mt.map) mt.color.multiplyScalar(Math.pow(255 / 200, 2.2)); }
    mt.needsUpdate = true; });
  dirty = true; }
function matSet(name, hex, label){ if (hex == null) delete MAT.ch[name]; else MAT.ch[name] = {hex, label}; if (!MAT.cmp) matApply(name, hex); matList(); }
function matList(){ const k = Object.keys(MAT.ch), L = $("mtList"); $("mtSave").disabled = !k.length; $("mtAll").disabled = !k.length; $("mtCmp").disabled = !k.length;
  if (!k.length) { L.textContent = "Rien de changé pour l'instant."; return; } L.innerHTML = "";
  k.forEach(n => { const d = document.createElement("div"); d.style.cssText = "display:flex;align-items:center;gap:8px;margin:3px 0"; const i = document.createElement("i");
    i.style.cssText = "width:16px;height:16px;border-radius:50%;border:1px solid rgba(0,0,0,.2);background:" + MAT.ch[n].hex; const t = document.createElement("span"); t.textContent = matName(n) + " → " + MAT.ch[n].label; d.append(i, t); L.appendChild(d); }); }
function swatch(box, hex, label, name){ const b = document.createElement("button"), i = document.createElement("i"), t = document.createElement("span"); i.style.background = hex; t.textContent = label; b.append(i, t);
  b.onclick = () => matSet(name, hex, label); box.appendChild(b); }
function matSelect(name){ MAT.sel = name; $("mtPick").hidden = false; $("mtHelp").hidden = true; $("mtCur").textContent = "Élément : " + matName(name);
  const pal = (window.PALETTE || []).filter(p => !p.pour || [].concat(p.pour).some(x => name.startsWith(x)));
  $("mtPal").innerHTML = ""; $("mtPalH").hidden = !pal.length; pal.forEach(p => swatch($("mtPal"), p.hex || ("#" + (p.color || [128, 128, 128]).map(v => (+v).toString(16).padStart(2, "0")).join("")), p.nom + (p.ral ? " (RAL " + p.ral + ")" : ""), name));
  $("mtStd").innerHTML = ""; $("mtStdH").textContent = isBrick(name) ? "Teintes de brique" : "Teintes RAL courantes";
  (isBrick(name) ? BRICKS.map(b => [b[1], b[0]]) : RALJS.map(r => [r[2], "RAL " + r[0] + " " + r[1]])).forEach(([h, l]) => swatch($("mtStd"), h, l, name));
  $("mtColor").value = (MAT.ch[name] && MAT.ch[name].hex) || "#808080"; }
$("mtColor").oninput = () => { if (MAT.sel) matSet(MAT.sel, $("mtColor").value, $("mtColor").value); };
$("mtReset1").onclick = () => { if (MAT.sel) matSet(MAT.sel, null); };
$("mtAll").onclick = () => { Object.keys(MAT.ch).forEach(n => matSet(n, null)); };
$("mtCmp").onpointerdown = () => { MAT.cmp = true; Object.keys(MAT.ch).forEach(n => matApply(n, null)); };
const mtBack = () => { if (!MAT.cmp) return; MAT.cmp = false; Object.keys(MAT.ch).forEach(n => matApply(n, MAT.ch[n].hex)); };
$("mtCmp").onpointerup = mtBack; $("mtCmp").onpointerleave = mtBack; $("mtCmp").onclick = e => e.preventDefault();
function fichesSync(){ const FI = window.FICHES || null, box_ = $("mtFiBox"); if (!box_) return;
  const key = String(curVersion || "").split("—")[0].trim(), L = FI && (FI[key] || FI[curVersion] || (Object.keys(FI).length === 1 ? Object.values(FI)[0] : null));
  box_.hidden = !L; if (!L) return; const el = $("mtFi"); el.innerHTML = "";
  L.forEach(f => { const r = document.createElement("div"), i = document.createElement("i"), t = document.createElement("div"), b = document.createElement("b"), sm = document.createElement("small");
    r.className = "fi"; if (f.img) i.style.backgroundImage = "url(" + f.img + ")"; else if (f.hex) i.style.background = f.hex;
    b.textContent = f.nom; sm.textContent = [f.role, f.mat.replace(/_/g, " "), f.ral && !/RAL/.test(f.nom) ? "RAL " + f.ral : null].filter(Boolean).join(" · "); t.append(b, sm); r.append(i, t);
    if (f.url) { const a_ = document.createElement("a"); a_.href = f.url; a_.target = "_blank"; a_.rel = "noopener"; a_.textContent = "Fabricant ↗"; r.appendChild(a_); }
    el.appendChild(r); }); }
function matOpen(){ MAT.on = true; closeSheets(); matList(); fichesSync(); openSheet($("mMat")); toast("Touchez l'élément à changer sur la maquette."); }
$("tMat").onclick = matOpen; $("mtClose").onclick = () => { MAT.on = false; closeSheets(); if (Object.keys(MAT.ch).length) toast("L'essai reste affiché. Vues → Essayer des matériaux pour y revenir."); };
renderer.domElement.addEventListener("pointerup", e => { if (!MAT.on || ptMode || !$("mMat").classList.contains("open")) return; if (!downC0 || Math.hypot(e.clientX - downC0.x, e.clientY - downC0.y) > 8) return;
  const h = pick(e); if (!h || !h.object.userData.mat) return; e.stopImmediatePropagation(); matSelect(h.object.userData.mat.replace(/_var\d+$/, "")); }, true);
var downC0 = null; renderer.domElement.addEventListener("pointerdown", e => { downC0 = {x: e.clientX, y: e.clientY}; }, true);
$("mtSave").onclick = async () => { const k = Object.keys(MAT.ch); if (!k.length) return;
  if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
  const vs = (window.VERSIONS || []).map(v => v.name), next = String.fromCharCode(Math.max(65, ...vs.map(v => v.charCodeAt(0))) + 1);
  const txt = "Nouvelle version " + next + " depuis l'essai de matériaux" + (curVersion ? " (base : version " + curVersion + ")" : "") + " :\n" +
    k.map(n => "M. " + n + " = " + MAT.ch[n].hex + " (" + MAT.ch[n].label + ")").join("\n");
  try { const anchor = await CM.anchorFor($("title")); await CM.sendToClaude({anchor, text: ctxT(txt)}); demAdd({resume: "Version " + next + " · " + k.length + " matériau(x) changé(s)", type: "version", cams: []});
    toast("Demande envoyée : je crée la version " + next + " et vous la retrouverez dans Vues → Versions."); closeSheets(); MAT.on = false; }
  catch (e) { toast(e && e.code === "consent_required" ? "Autorisez la page à commenter, puis réessayez." : "L'envoi a échoué (" + (e && e.code || "erreur") + ")."); } };

// ---------- cotes principales et vue orthographique
var DIMS = null, ORTHO = null;
function bldBox(){ const b = new THREE.Box3(); meshes.forEach(m => { const u = m.userData || {}; if (!m.visible || /^Abords/.test(u.grp || "") || /Pelouse|Voirie|Paves|Gravier|Haie|Cloture|Arbres|Tronc|Voisins/.test(u.mat || "")) return; b.expandByObject(m); }); return b; }
function dimsOn(){ dimsOff(); const b = bldBox(); if (b.isEmpty()) return; const g = new THREE.Group(), mat = new THREE.LineBasicMaterial({color: 0xc94a2e, depthTest: false});
  const x0 = b.min.x, x1 = b.max.x, z0 = b.min.z, z1 = b.max.z, y0 = b.min.y, y1 = b.max.y, off = Math.max(0.8, (x1 - x0) * 0.08);
  const L = (pts) => { const ge = new THREE.BufferGeometry().setFromPoints(pts.map(p => new THREE.Vector3(...p))); const l = new THREE.Line(ge, mat); l.renderOrder = 999; g.add(l); };
  const tick = 0.25;
  L([[x0, y0, z1 + off], [x1, y0, z1 + off]]); L([[x0, y0, z1 + off - tick], [x0, y0, z1 + off + tick]]); L([[x1, y0, z1 + off - tick], [x1, y0, z1 + off + tick]]);   // largeur (façade avant = z max dans la scène)
  L([[x1 + off, y0, z0], [x1 + off, y0, z1]]); L([[x1 + off - tick, y0, z0], [x1 + off + tick, y0, z0]]); L([[x1 + off - tick, y0, z1], [x1 + off + tick, y0, z1]]);   // profondeur
  L([[x0 - off, y0, z1], [x0 - off, y1, z1]]); L([[x0 - off - tick, y0, z1], [x0 - off + tick, y0, z1]]); L([[x0 - off - tick, y1, z1], [x0 - off + tick, y1, z1]]);   // hauteur au faîte
  scene.add(g); const f = v => v.toFixed(2).replace(".", ",") + " m";
  DIMS = {g, labels: [[(x0 + x1) / 2, y0, z1 + off, f(x1 - x0)], [x1 + off, y0, (z0 + z1) / 2, f(z1 - z0)], [x0 - off, (y0 + y1) / 2, z1, "faîte " + f(y1 - y0)]].map(([x, y, z, t]) => {
    const d = document.createElement("div"); d.className = "dimL"; d.textContent = t; document.body.appendChild(d); return {v: new THREE.Vector3(x, y, z), d}; })};
  $("tDims").classList.add("on"); dirty = true; }
function dimsOff(){ if (!DIMS) return; scene.remove(DIMS.g); DIMS.labels.forEach(l => l.d.remove()); DIMS = null; $("tDims").classList.remove("on"); dirty = true; }
function dimsDraw(){ if (!DIMS) return; const r = renderer.domElement.getBoundingClientRect();
  DIMS.labels.forEach(l => { const p = l.v.clone().project(cam), vis = p.z < 1 && Math.abs(p.x) < 1.1 && Math.abs(p.y) < 1.1; l.d.style.display = vis ? "" : "none";
    if (vis) { l.d.style.left = (r.left + (p.x + 1) / 2 * r.width) + "px"; l.d.style.top = (r.top + (1 - p.y) / 2 * r.height) + "px"; } }); }
$("tDims").onclick = () => { DIMS ? dimsOff() : dimsOn(); };
function orthoSet(on){ const t = controls.target, d = cam.position.clone().sub(t), dist = d.length();
  if (on && !ORTHO) { ORTHO = {fov: cam.fov, maxD: controls.maxDistance}; controls.maxDistance = size * 6 * 25; const k = Math.tan(cam.fov * Math.PI / 360) / Math.tan(Math.PI / 360); cam.fov = 2; cam.position.copy(t).add(d.setLength(dist * k)); cam.far = Math.max(2000, dist * k * 4); }
  else if (!on && ORTHO) { const k = Math.tan(Math.PI / 360) / Math.tan(ORTHO.fov * Math.PI / 360); cam.fov = ORTHO.fov; cam.position.copy(t).add(d.setLength(dist * k)); cam.far = 2000; controls.maxDistance = ORTHO.maxD; ORTHO = null; }
  cam.updateProjectionMatrix(); $("tOrtho").classList.toggle("on", !!ORTHO); dirty = true; }
$("tOrtho").onclick = () => { orthoSet(!ORTHO); toast(ORTHO ? "Vue orthographique : choisissez Avant, Arrière, Gauche ou Droite pour une façade sans perspective." : "Perspective normale."); };

// ---------- soleil animé sur la journée
var SUNANIM = null;
$("sunPlay").onclick = () => { if (SUNANIM) { cancelAnimationFrame(SUNANIM.r); SUNANIM = null; $("sunPlay").textContent = "▶"; return; }
  if (SUN.hr >= 21.5) SUN.hr = 6; SUN.real = true; $("sunPlay").textContent = "⏸"; let last = performance.now();
  const step = t => { const dt = (t - last) / 1000; last = t; SUN.hr = Math.min(21.75, SUN.hr + dt * 1.4); applySun();   // ~11 s pour une journée
    if (SUN.hr >= 21.75) { SUNANIM = null; $("sunPlay").textContent = "▶"; return; } SUNANIM.r = requestAnimationFrame(step); };
  SUNANIM = {r: requestAnimationFrame(step)}; };

// ---------- mise en scène : repères arbre, haie, voiture, personne (posés sur le sol, repris par Blender et Krea)
var PROPS = [], PRMODE = null, PRG = new THREE.Group(); scene.add(PRG);
const PRT = {arbre: ["🌳", "Arbre"], arbuste: ["🌿", "Arbuste"], haie: ["🟩", "Haie (2 m)"], voiture: ["🚗", "Voiture"], personne: ["🧍", "Personne"], velo: ["🚲", "Vélo"]};
Object.entries(PRT).forEach(([k, [ic, t]]) => { const b = document.createElement("button"); b.textContent = ic + " " + t; b.dataset.k = k; b.onclick = () => { PRMODE = PRMODE === k ? null : k; prSync(); }; $("prT").appendChild(b); });
const PRKEY = KEY + ":scene";
try { PROPS = JSON.parse(localStorage.getItem(PRKEY) || "[]"); } catch (e) {}
function prMesh(p){ const g = new THREE.Group(), m = (c) => new THREE.MeshStandardMaterial({color: c, roughness: .85}), add = (geo, mat, x, y, z) => { const o = new THREE.Mesh(geo, mat); o.position.set(x, y, z); o.castShadow = true; g.add(o); };
  if (p.t === "arbre") { add(new THREE.CylinderGeometry(.15, .2, 2.2, 8), m(0x6b4a2e), 0, 1.1, 0); add(new THREE.SphereGeometry(1.8, 14, 10), m(0x5c8a3a), 0, 3.6, 0); }
  else if (p.t === "arbuste") add(new THREE.SphereGeometry(.6, 12, 8), m(0x6a9a45), 0, .55, 0);
  else if (p.t === "haie") add(new THREE.BoxGeometry(2, 1.6, .6), m(0x4d7a35), 0, .8, 0);
  else if (p.t === "voiture") { add(new THREE.BoxGeometry(4.4, .8, 1.8), m(0x8d939b), 0, .6, 0); add(new THREE.BoxGeometry(2.4, .65, 1.6), m(0x6b7178), -.2, 1.3, 0); }
  else if (p.t === "personne") { add(new THREE.CylinderGeometry(.2, .22, 1.45, 10), m(0x8a8f96), 0, .72, 0); add(new THREE.SphereGeometry(.14, 10, 8), m(0x8a8f96), 0, 1.6, 0); }
  else if (p.t === "velo") add(new THREE.BoxGeometry(1.7, 1, .12), m(0x8a8f96), 0, .5, 0);
  const v = M(p.x, p.y, p.z || 0); g.position.copy(v); g.rotation.y = (p.r || 0) * Math.PI / 180; g.userData.prop = p; return g; }
function prDraw(){ PRG.clear(); PROPS.forEach(p => PRG.add(prMesh(p))); dirty = true; $("prN").textContent = PROPS.length ? PROPS.length + " élément(s) posé(s)." : ""; }
async function prSave(){ try { localStorage.setItem(PRKEY, JSON.stringify(PROPS)); } catch (e) {} if (DB) { try { await DB.doc(COLP + "scene/props").set({items: PROPS}); } catch (e) {} } }
function prSync(){ document.querySelectorAll("#prT button").forEach(b => b.classList.toggle("on", b.dataset.k === PRMODE)); $("prDel").classList.toggle("on", PRMODE === "del"); }
function propsParam(){ return PROPS.length ? "scene=" + PROPS.map(p => p.t + ":" + p.x.toFixed(2) + "," + p.y.toFixed(2) + (p.r ? "," + Math.round(p.r) : "")).join("|") : null; }
$("tProps").onclick = () => { closeSheets(); PRMODE = "arbre"; prSync(); prDraw(); openSheet($("mProps")); };
$("prDel").onclick = () => { PRMODE = PRMODE === "del" ? null : "del"; prSync(); };
$("prClr").onclick = () => { PROPS = []; prDraw(); prSave(); };
$("prOk").onclick = () => { PRMODE = null; prSync(); closeSheets(); };
var prDown = null; renderer.domElement.addEventListener("pointerdown", e => { prDown = {x: e.clientX, y: e.clientY}; }, true);
renderer.domElement.addEventListener("pointerup", e => { if (!PRMODE || !$("mProps").classList.contains("open") || !prDown || Math.hypot(e.clientX - prDown.x, e.clientY - prDown.y) > 8) return;
  e.stopImmediatePropagation(); const r = renderer.domElement.getBoundingClientRect(); ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, cam);
  if (PRMODE === "del") { const h = ray.intersectObjects(PRG.children, true)[0]; if (!h) { toast("Touchez un élément posé."); return; } let o = h.object; while (o && !o.userData.prop) o = o.parent; PROPS = PROPS.filter(p => p !== o.userData.prop); prDraw(); prSave(); return; }
  const hits = ray.intersectObjects(meshes.filter(m => m.visible), false); let pt = null;
  const gh = hits.find(h => /Pelouse|Voirie|Paves|Gravier|Dalle|Sol/.test(h.object.userData.mat || "")); if (gh) pt = gh.point;
  if (!pt) { const pl = new THREE.Plane(new THREE.Vector3(0, 1, 0), -groundY()), v = new THREE.Vector3(); if (ray.ray.intersectPlane(pl, v)) pt = v; }
  if (!pt) return; const toCam = Math.atan2(cam.position.x - pt.x, cam.position.z - pt.z) * 180 / Math.PI;
  PROPS.push({t: PRMODE, x: +pt.x.toFixed(2), y: +(-pt.z).toFixed(2), z: +(pt.y - groundY()).toFixed(2), r: PRMODE === "voiture" || PRMODE === "haie" || PRMODE === "velo" ? Math.round(toCam + 90) : 0}); prDraw(); prSave(); }, true);
(async () => { try { const d = await window.claude?.use?.("db"); if (!d) { prDraw(); return; } const sn = await d.doc(COLP + "scene/props").get(); if (sn.exists && Array.isArray(sn.data().items)) PROPS = sn.data().items; } catch (e) {} prDraw(); })();

// ---------- formats d'image des caméras
var FMT = [["16:10", 1.6], ["16:9", 16 / 9], ["4:3", 4 / 3], ["A4 portrait", 1 / Math.SQRT2], ["A4 paysage", Math.SQRT2], ["Carré", 1]];
(function(){ const row = $("fmtRow"); FMT.forEach(([t, v]) => { const b = document.createElement("button"); b.textContent = t; b.dataset.ar = v;
  b.onclick = () => { if (calibK != null) { toast("Pendant le calage, le cadre suit la photo."); return; } frameAR = v; showFrame(true); useLens(lensNow); fmtSync(); toast("Cadre " + t + " : « Enregistrer » ou « Mettre à jour » pour le garder."); }; row.appendChild(b); }); })();
function fmtSync(){ document.querySelectorAll("#fmtRow button").forEach(b => b.classList.toggle("on", Math.abs(+b.dataset.ar - frameAR) < 0.01)); }

// ---------- téléchargement, capture de la vue, planche PDF
var DL = null; (async () => { try { DL = await window.claude?.use?.("downloads"); } catch (e) {} })();
async function saveFile(name, blob){ if (!DL) { toast("Le téléchargement n'est pas disponible dans cette vue."); return; }
  try { await DL.save({filename: name, data: blob}); } catch (e) { if (!(e && /cancel|declin|dismiss/i.test(e.code || ""))) toast("Le téléchargement n'a pas abouti."); } }
const slug_ = t => String(t || "image").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^\w-]+/g, "_").replace(/^_|_$/g, "").slice(0, 60);
$("lbDl").onclick = async () => { const g = lbList[lbI]; if (!g) return; try { const b = await (await fetch(galSrc(g))).blob();
  await saveFile([PJ ? PJ.nom : document.title, galCamName(g), KIND[g.kind], g.title, g.version ? "v" + g.version : ""].filter(Boolean).map(slug_).join("_") + (b.type === "application/pdf" ? ".pdf" : b.type === "image/png" ? ".png" : ".jpg"), b); }
  catch (e) { toast("Image introuvable."); } };
var PDFSEL = null;
function pdfSync(){ const n = PDFSEL ? PDFSEL.size : 0; $("pdfN").textContent = n + " image" + (n > 1 ? "s" : "") + " (1 à 6)"; $("pdfGo").disabled = !n || n > 6; }
$("galPdf").onclick = () => { PDFSEL = new Set(); $("pdfBar").hidden = false; pdfSync(); galRender(); toast("Touchez les images à mettre sur la planche."); };
$("pdfX").onclick = () => { PDFSEL = null; $("pdfBar").hidden = true; galRender(); };
$("lbSel").onclick = () => { const g = lbList[lbI]; if (!PDFSEL) { PDFSEL = new Set(); $("pdfBar").hidden = false; } PDFSEL.add(g.id); pdfSync(); $("lb").hidden = true; galRender(); };
$("pdfGo").onclick = async () => { if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
  const ids = [...PDFSEL], fmt = $("pdfFmt").value, items = ids.map(id => GAL.find(g => g.id === id)).filter(Boolean);
  const txt = "Planche PDF (" + fmt + ") demandée depuis la galerie :\n" + items.map((g, i) => "P" + (i + 1) + ". galerie=" + g.id + "; asset=" + (g.asset || "") + "; " + (KIND[g.kind] || "") + " · " + galCamName(g) + (g.title ? " · " + g.title : "") + (g.version ? " · version " + g.version : "")).join("\n");
  try { const anchor = await CM.anchorFor($("title")); await CM.sendToClaude({anchor, text: ctxT(txt)}); demAdd({resume: "Planche PDF " + fmt + " · " + items.length + " image(s)", type: "planche", cams: []});
    toast("Demande envoyée : la planche arrivera dans la galerie."); $("pdfX").click(); }
  catch (e) { toast(e && e.code === "consent_required" ? "Autorisez la page à commenter, puis réessayez." : "L'envoi a échoué (" + (e && e.code || "erreur") + ")."); } };
function shotView(){ renderer.render(scene, cam); const cv = renderer.domElement;
  let src = cv; if (!$("frameG").hidden) { const r = $("frameG").getBoundingClientRect(), rc = cv.getBoundingClientRect(), k = cv.width / rc.width, c2 = document.createElement("canvas");
    c2.width = Math.round(r.width * k); c2.height = Math.round(r.height * k); c2.getContext("2d").drawImage(cv, (r.left - rc.left) * k, (r.top - rc.top) * k, c2.width, c2.height, 0, 0, c2.width, c2.height); src = c2; }
  return new Promise(res => src.toBlob(b => res(b), "image/png")); }
$("tShot").onclick = async () => { closeSheets(); const b = await shotView(); if (b) saveFile(slug_(PJ ? PJ.nom : document.title) + "_vue_" + new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-") + ".png", b); };

// ---------- annoter une image : dessin au doigt + textes, envoyé à Claude
var ANN = null, ASSETS = null; (async () => { try { ASSETS = await window.claude?.use?.("assets"); } catch (e) {} })();
function annRect(){ const im = $("lbA"), st = $("lbStage").getBoundingClientRect(), r = Math.min(st.width / im.naturalWidth, st.height / im.naturalHeight), w = im.naturalWidth * r, h = im.naturalHeight * r;
  return {x: (st.width - w) / 2, y: (st.height - h) / 2, w, h}; }
function annDraw(){ const c = $("annC"), g = c.getContext("2d"); g.clearRect(0, 0, c.width, c.height); const R = c.width;
  ANN.items.forEach(it => { g.strokeStyle = g.fillStyle = it.c; g.lineWidth = R * 0.006; g.lineCap = g.lineJoin = "round";
    if (it.t) { g.font = "700 " + Math.round(R * 0.03) + "px system-ui"; g.lineWidth = R * 0.004; g.strokeStyle = "rgba(0,0,0,.7)"; g.strokeText(it.t, it.p[0] * c.width, it.p[1] * c.height); g.fillText(it.t, it.p[0] * c.width, it.p[1] * c.height); return; }
    g.beginPath(); it.p.forEach((q, i) => i ? g.lineTo(q[0] * c.width, q[1] * c.height) : g.moveTo(q[0] * c.width, q[1] * c.height)); g.stroke(); }); }
function annOpen(){ const g = lbList[lbI]; if (!g) return; lbCmpOn = false; lbShow(); ANN = {g, items: [], c: "#ff3b30", text: false}; $("lb").classList.add("ann"); $("annBar").hidden = false;
  const c = $("annC"), r = annRect(), dpr = Math.min(2, devicePixelRatio || 1); c.hidden = false; c.style.left = r.x + "px"; c.style.top = r.y + "px"; c.style.width = r.w + "px"; c.style.height = r.h + "px";
  c.width = Math.round(r.w * dpr); c.height = Math.round(r.h * dpr); annDraw(); toast("Dessinez au doigt sur l'image. « T » pour écrire un mot."); }
function annClose(){ ANN = null; $("lb").classList.remove("ann"); $("annBar").hidden = true; $("annC").hidden = true; $("annNote").value = ""; }
$("lbAnn").onclick = annOpen; $("annX").onclick = annClose;
document.querySelectorAll("#annBar button[data-c]").forEach(b => b.onclick = () => { ANN.c = b.dataset.c; document.querySelectorAll("#annBar button[data-c]").forEach(x => x.classList.toggle("on", x === b)); });
$("annT").onclick = () => { ANN.text = !ANN.text; $("annT").classList.toggle("on", ANN.text); if (ANN.text) toast("Touchez l'endroit où écrire."); };
$("annU").onclick = () => { ANN.items.pop(); annDraw(); }; $("annClr").onclick = () => { ANN.items = []; annDraw(); };
(function(){ const c = $("annC"); let cur = null; const uv = e => { const r = c.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; };
  c.addEventListener("pointerdown", e => { if (!ANN) return; e.preventDefault(); e.stopPropagation();
    if (ANN.text) { const inp = document.createElement("input"); inp.placeholder = "Votre texte"; inp.style.cssText = "position:fixed;z-index:60;left:" + e.clientX + "px;top:" + e.clientY + "px;font:16px system-ui;padding:6px;border-radius:8px;border:2px solid " + ANN.c;
      const p0 = uv(e); document.body.appendChild(inp); inp.focus(); const done = () => { if (inp.value.trim()) { ANN.items.push({c: ANN.c, t: inp.value.trim(), p: p0}); annDraw(); } inp.remove(); };
      inp.addEventListener("keydown", k => { if (k.key === "Enter") done(); }); inp.addEventListener("blur", done); ANN.text = false; $("annT").classList.remove("on"); return; }
    c.setPointerCapture(e.pointerId); cur = {c: ANN.c, p: [uv(e)]}; ANN.items.push(cur); annDraw(); });
  c.addEventListener("pointermove", e => { if (!cur) return; cur.p.push(uv(e)); annDraw(); });
  c.addEventListener("pointerup", () => { cur = null; }); c.addEventListener("pointercancel", () => { cur = null; }); })();
async function annBlob(){ const im = $("lbA"), W = im.naturalWidth, H = im.naturalHeight, c2 = document.createElement("canvas"); c2.width = W; c2.height = H; const g = c2.getContext("2d"); g.drawImage(im, 0, 0, W, H);
  const c = $("annC"); g.drawImage(c, 0, 0, c.width, c.height, 0, 0, W, H); return new Promise(res => c2.toBlob(b => res(b), "image/jpeg", 0.9)); }
$("annSend").onclick = async () => { if (!ANN) return; if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
  const g = ANN.g, note = $("annNote").value.trim(); let aid = "";
  if (ANN.items.length) { try { if (ASSETS) { const b = await annBlob(); const up = await ASSETS.upload(b); aid = up && up.id || ""; } } catch (e) { toast("L'image annotée n'a pas pu être enregistrée : j'envoie la remarque seule."); } }
  const txt = "Annotation d'un rendu (galerie=" + g.id + (g.asset ? "; image=" + g.asset : "") + ") : " + (KIND[g.kind] || "image") + " · " + galCamName(g) + (g.title ? " · " + g.title : "") + (g.version ? " · version " + g.version : "") +
    (aid ? "\nImage annotée : asset=" + aid : "") + (note ? "\nRemarque : " + note : "");
  try { const anchor = await CM.anchorFor($("title")); await CM.sendToClaude({anchor, text: ctxT(txt)}); demAdd({resume: "Correction · " + galCamName(g) + (note ? " · " + note.slice(0, 40) : ""), type: "annotation", cams: g.cam ? [g.cam] : []});
    toast("Annotation envoyée."); annClose(); }
  catch (e) { toast(e && e.code === "consent_required" ? "Autorisez la page à commenter, puis réessayez." : "L'envoi a échoué (" + (e && e.code || "erreur") + ")."); } };

// ---------- lien de présentation pour le client
$("tClient").onclick = async () => { const base = window.ATELIER_URL || "", link = base ? base + "#client-" + (PJ ? PJ.id : "") : "";
  const msg = link ? link : "Ajoutez « #client » à la fin du lien de cette page.";
  try { if (link && navigator.clipboard) { await navigator.clipboard.writeText(link); toast("Lien copié : partagez d'abord l'Atelier avec votre client (menu Partager de claude.ai), puis envoyez-lui ce lien."); return; } } catch (e) {}
  toast(msg); };
if (CLIENT) { try { localStorage.setItem("atelier:intro-vue", "1"); } catch (e) {} }

// ---------- Rendus : Images / Caméras / Demandes (suivi)
var galTab = "img", DEM = [];
document.querySelectorAll("#galTabs button").forEach(b => b.onclick = () => { galTab = b.dataset.t; document.querySelectorAll("#galTabs button").forEach(x => x.classList.toggle("on", x === b)); galRender(); });
function demLabel(st){ return {envoyee: "envoyée", en_cours: "en cours", faite: "faite", probleme: "à revoir", annulee: "retirée"}[st] || st || "envoyée"; }
function demSync(){ DEM = DEM || []; const n = DEM.filter(d => d.statut !== "faite" && d.statut !== "annulee").length; $("demN").textContent = n || ""; const gb = $("gBadge");
  if (n) { gb.hidden = false; gb.textContent = "⏳" + n; } else { gb.hidden = !GAL.length; gb.textContent = GAL.length; } if (!$("gal").hidden && galTab === "dem") galRender(); }
async function demAdd(o){ const d = Object.assign({date: new Date().toISOString().slice(0, 16), statut: "envoyee"}, o); DEM.unshift(Object.assign({id: "local"}, d)); demSync();
  if (!DB) return; try { await DB.collection(COLP + "demandes").add(d); } catch (e) {} }
(async () => { try { const d = await window.claude?.use?.("db"); if (!d) return;
  d.collection(COLP + "demandes").onSnapshot(snap => { DEM = snap.docs.filter(x => x.exists).map(x => Object.assign({id: x.id}, x.data())).sort((a, b) => String(b.date).localeCompare(String(a.date))); demSync(); }, () => {}); } catch (e) {} })();

// ---------- modifications demandées (mail d'un client, d'un bureau d'études…) : Claude les découpe, on suit leur statut
window.MODS = [];
const MST = {afaire: "À faire", faite: "Faite · à valider", validee: "Validée", question: "Question"}, MNEXT = {afaire: "faite", faite: "validee", validee: "afaire", question: "afaire"};
function modSync(){ const L = $("mdList"); if (!L) return; L.innerHTML = ""; const M_ = window.MODS;
  $("mdEmpty").hidden = M_.length > 0;
  let src = null;
  M_.forEach(m => { const k = m.source ? (m.source.de || "") + "|" + (m.source.date || "") + "|" + (m.source.objet || "") : "";
    if (k !== src) { src = k; if (m.source) { const h = document.createElement("h2"); h.style.marginTop = "10px"; h.textContent = "✉️ " + [m.source.de, m.source.date, m.source.objet].filter(Boolean).join(" · "); L.appendChild(h); } }
    const it = document.createElement("div"), tx = document.createElement("div"), b = document.createElement("b"), sm = document.createElement("small"), st = document.createElement("button");
    it.className = "it " + (m.statut || "afaire"); tx.className = "tx"; b.textContent = "M" + m.n + ". " + (m.texte || "");
    sm.textContent = [m.version ? "version " + m.version : null, m.at || m.plan ? "📍 repère sur la maquette" : null].filter(Boolean).join(" · "); tx.append(b, sm);
    if (m.note) { const c = document.createElement("span"); c.className = "cl"; c.textContent = "Claude : " + m.note; tx.appendChild(c); }
    st.className = "st " + (m.statut || "afaire"); st.textContent = MST[m.statut || "afaire"] || m.statut; st.setAttribute("aria-label", "Statut : " + st.textContent + ". Toucher pour changer");
    st.onclick = e => { e.stopPropagation(); modSet(m.id, MNEXT[m.statut || "afaire"]); };
    tx.onclick = () => modOpen(m.id); it.append(tx, st); L.appendChild(it); });
  const n = M_.filter(m => m.statut === "afaire" || m.statut === "question" || !m.statut).length; $("mdBadge").hidden = !n; $("mdBadge").textContent = n;
  if (typeof renderMarks === "function") renderMarks(); }
async function modSet(id, statut){ const m = window.MODS.find(x => x.id === id); if (!m) return; m.statut = statut; modSync();
  if (DB) { try { await DB.collection(COLP + "modifs").doc(id).update({statut, maj: new Date().toISOString().slice(0, 16)}); } catch (e) { try { await DB.collection(COLP + "modifs").doc(id).set(Object.assign({}, m, {id: undefined})); } catch (e2) {} } } }
function modOpen(id){ const m = window.MODS.find(x => x.id === id); if (!m) return;
  if (m.statut === "question" && typeof newNote === "function") { closeSheets(); newNote({at: m.at, plan: m.at ? undefined : m.plan, where: "Réponse à M" + m.n + " · " + (m.note || m.texte)}); return; }
  if (m.at) { closeSheets(); const v = M(...m.at); fly(v.clone().add(cam.position.clone().sub(controls.target).setLength(Math.max(5, size * .5))), v); toast("M" + m.n + " : " + m.texte); }
  else if (m.plan && SH[m.plan.sheet]) { closeSheets(); if (!document.body.classList.contains("split")) setSplit(true); setTimeout(() => showSheet(m.plan.sheet), 60); toast("M" + m.n + " : " + m.texte); } }
$("bMod").onclick = () => { if ($("mMod").classList.contains("open")) { closeSheets(); return; } modSync(); $("mdMail").hidden = window.MODS.length > 0; $("mdOpen").hidden = !$("mdMail").hidden; openSheet($("mMod")); };
$("mdOpen").onclick = () => { $("mdMail").hidden = false; $("mdOpen").hidden = true; setTimeout(() => $("mdX").focus(), 50); };
$("mdCancel").onclick = () => { $("mdX").value = ""; $("mdG").value = ""; $("mdMail").hidden = true; $("mdOpen").hidden = false; };
$("mdSend").onclick = async () => { const t = $("mdX").value.trim(), g = $("mdG").value.trim();
  if (!t && !g) { toast("Collez le texte du mail, ou dites-moi comment le trouver dans Gmail."); return; }
  if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
  try { const can = await CM.canSendToClaude(); if (can !== "available") { toast("L'envoi à Claude n'est pas disponible pour l'instant."); return; } } catch (e) {}
  const v = (window.VERSIONS || []).length > 1 ? curVersion : null;
  const head = "Mail de modifications à intégrer" + (v ? " (version affichée : " + v + ")" : "") + " :";
  const body = (g ? "MAIL. gmail=" + g.replace(/\n/g, " ") + "\n" : "") + (t ? "MAIL. texte :\n" + t : "");
  const chunks = []; let rest = body; while (rest.length > 3600) { const k = rest.lastIndexOf("\n", 3600) > 2000 ? rest.lastIndexOf("\n", 3600) : 3600; chunks.push(rest.slice(0, k)); rest = rest.slice(k); } chunks.push(rest);
  try { const anchor = await CM.anchorFor($("title"));
    for (let i = 0; i < chunks.length; i++) await CM.sendToClaude({anchor, text: ctxT(head + (chunks.length > 1 ? " — partie " + (i + 1) + "/" + chunks.length : "") + "\n" + chunks[i])});
    demAdd({resume: "Mail de modifications" + (g ? " · Gmail : " + g : ""), type: "mail", note: t ? t.slice(0, 140) : ""});
    $("mdX").value = ""; $("mdG").value = ""; closeSheets(); toast("Mail transmis. Je le découpe en modifications : elles apparaîtront dans « Modifs ».");
  } catch (e) { toast("Envoi impossible : " + (e && e.message || e)); } };
(async () => { try { const d = await window.claude?.use?.("db"); if (!d) { modSync(); return; }
  d.collection(COLP + "modifs").onSnapshot(snap => { window.MODS = snap.docs.filter(x => x.exists).map(x => Object.assign({id: x.id}, x.data())).sort((a, b) => (a.n || 0) - (b.n || 0)); modSync(); }, () => {}); } catch (e) { modSync(); } })();
function camsTab(body){ const top = document.createElement("div"); top.className = "row"; top.style.marginBottom = "10px";
  const nb = document.createElement("button"); nb.textContent = "＋ Nouvelle caméra (vue actuelle)"; nb.style.flex = "1"; nb.onclick = () => { galClose(); newCam(); }; top.appendChild(nb); body.appendChild(top);
  const L = document.createElement("div"); L.className = "lst"; body.appendChild(L);
  if (!cams.length) { const e = document.createElement("div"); e.className = "empty"; e.textContent = "Pas encore de caméra. Cadrez une vue dans la 3D puis « ＋ Nouvelle caméra »."; body.appendChild(e); return; }
  cams.forEach(c => { const it = document.createElement("div"), tx = document.createElement("div"), b = document.createElement("b"), sm = document.createElement("small"); it.className = "it"; tx.className = "tx";
    const last = GAL.find(g => g.cam === c.id); if (last) { const im = document.createElement("img"); im.src = galSrc(last); im.alt = ""; it.appendChild(im); }
    b.textContent = "📷 " + (c.name || c.id); sm.textContent = [Math.round(c.lens) + " mm", c.ar ? (FMT.find(f => Math.abs(f[1] - c.ar) < 0.01) || ["cadre " + (+c.ar).toFixed(2)])[0] : null, c.photo != null ? "calée sur une photo" : null, GAL.filter(g => g.cam === c.id).length + " rendu(s)"].filter(Boolean).join(" · ");
    tx.append(b, sm); it.appendChild(tx);
    const o = document.createElement("button"); o.textContent = "Ouvrir"; o.onclick = () => { galClose(); openCam(c.id); };
    const k = document.createElement("button"); k.textContent = "✨ Krea"; k.onclick = () => { galClose(); openCam(c.id); setTimeout(() => openKrea(), 400); };
    it.append(o, k); L.appendChild(it); });
  const tip = document.createElement("div"); tip.className = "empty"; tip.style.padding = "16px 8px"; tip.textContent = "Caler une caméra sur une de vos photos : envoyez-moi la photo dans la conversation, je cale et je vous montre la superposition."; body.appendChild(tip); }
function demTab(body){ if (!DEM.length) { const e = document.createElement("div"); e.className = "empty"; e.textContent = "Aucune demande de rendu pour l'instant. Les demandes faites ici (Krea, lot) apparaissent avec leur état : envoyée, en cours, faite."; body.appendChild(e); return; }
  const L = document.createElement("div"); L.className = "lst"; body.appendChild(L);
  DEM.filter(d => d.statut !== "annulee").forEach(d => { const it = document.createElement("div"), tx = document.createElement("div"), b = document.createElement("b"), sm = document.createElement("small"), st = document.createElement("span"); it.className = "it"; tx.className = "tx";
    b.textContent = d.resume || "Demande de rendu"; sm.textContent = new Date(d.date).toLocaleString("fr-BE", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}) + (d.note ? " · " + d.note : "");
    st.className = "st " + (d.statut || "envoyee"); st.textContent = demLabel(d.statut); tx.append(b, sm); it.append(tx, st);
    if (d.statut !== "faite" && d.id && d.id !== "local" && DB) {   // retirer une demande dont on ne veut plus : un second appui confirme
      const x = document.createElement("button"); x.className = "rm"; x.textContent = "✕"; x.setAttribute("aria-label", "Retirer cette demande"); x.title = "Retirer cette demande";
      x.onclick = async e => { e.stopPropagation(); if (!x.dataset.arm) { x.dataset.arm = "1"; x.textContent = "Retirer ?"; x.style.borderRadius = "20px"; x.style.padding = "0 10px";
          setTimeout(() => { if (x.dataset.arm) { delete x.dataset.arm; x.textContent = "✕"; x.style.borderRadius = ""; x.style.padding = ""; } }, 3000); return; }
        try { await DB.collection(COLP + "demandes").doc(d.id).update({statut: "annulee", annulee_le: new Date().toISOString().slice(0, 16)}); toast("Demande retirée : je ne la traiterai pas."); }
        catch (err) { toast("Impossible de retirer la demande pour l'instant."); } };
      it.appendChild(x); }
    L.appendChild(it); }); }

// ---------- première ouverture : trois bulles
const INTRO = [["Tourner, zoomer, se déplacer", "Un doigt fait tourner la maquette, deux doigts zooment et la déplacent. « Vues » propose aussi les façades, le dessus, les coupes et les calques."],
  ["Laisser une note à Claude", "« Notes » → « Commenter un endroit », puis touchez la maquette ou un plan. Vos notes partent toutes ensemble avec le bouton bleu « Envoyer »."],
  ["Caméras et rendus", "Le ＋ en haut fige la vue actuelle en caméra. « Rendus » rassemble vos caméras, la galerie des images et vos demandes Blender et Krea."]];
var inI = 0; function introShow(){ $("intro").hidden = false; $("inT").textContent = INTRO[inI][0]; $("inP").textContent = INTRO[inI][1];
  $("inDots").innerHTML = INTRO.map((_, i) => '<i class="' + (i === inI ? "on" : "") + '"></i>').join(""); $("inNext").textContent = inI < INTRO.length - 1 ? "Suivant" : "C'est parti"; }
function introEnd(){ $("intro").hidden = true; try { localStorage.setItem("atelier:intro-vue", "1"); } catch (e) {} }
$("inSkip").onclick = introEnd; $("inNext").onclick = () => { if (inI < INTRO.length - 1) { inI++; introShow(); } else introEnd(); };
try { if (!localStorage.getItem("atelier:intro-vue") && !location.hash.startsWith("#client")) setTimeout(introShow, 900); } catch (e) {}

// ---------- mise en page : la 3D reste visible au-dessus du panneau ouvert (téléphone surtout)
function layout(){ const H = innerHeight, vis = el => el && !el.hidden && getComputedStyle(el).display !== "none";
  const cb = $("camBar"), sb = $("sunBar"), tb = $("tb"), tbTop = tb.style.visibility === "hidden" ? H : tb.getBoundingClientRect().top;
  let top = H;
  if (vis(cb)) top = Math.min(top, cb.getBoundingClientRect().top);
  if (vis(sb)) { sb.style.bottom = (H - Math.min(top, tbTop) + 6) + "px"; top = Math.min(top, sb.getBoundingClientRect().top); }
  const op = sheets.find(x => x.classList.contains("open"));
  if (op && innerWidth < 900 && !document.body.classList.contains("split")) top = Math.min(top, op.getBoundingClientRect().top);
  const pan = top < Math.min(tbTop, H) - 2;
  document.body.classList.toggle("pan", pan); if (pan) document.documentElement.style.setProperty("--pb", (H - top + 4) + "px");
  resize(); placeFrame(); }
const lro = new ResizeObserver(() => layout()); [$("camBar"), $("sunBar")].concat(sheets).forEach(el => lro.observe(el));

// ---------- demande de rendu Krea depuis une caméra
const PH = SH.map((s_, i) => ({s: s_, i})).filter(x => x.s.photo);
const AMB = [["soleil", "Ensoleillé"], ["doux", "Ciel doux"], ["couchant", "Coucher de soleil"], ["hiver", "Hiver"], ["pluie", "Après la pluie"], ["photo", "Comme la photo"]];
let K = {mode: "batiment", photo: PH.length ? PH[0].i : null, amb: "soleil"};
AMB.forEach(([k, t]) => { const b = document.createElement("button"); b.textContent = t; b.dataset.k = k; b.onclick = () => { K.amb = k; kSync(); }; $("kAmb").appendChild(b); });
PH.forEach(x => { const o = document.createElement("option"); o.value = x.i; o.textContent = x.s.name.replace(/^Photo [^—]*— /, ""); $("kPhoto").appendChild(o); });

function curCam(){ return camEdit && camEdit.id ? cams.find(x => x.id === camEdit.id) : null; }
function kSync(){ const c = curCam();
  $("kModeB").classList.toggle("on", K.mode === "batiment"); $("kModeP").classList.toggle("on", K.mode === "photo"); $("kPhotoBox").hidden = K.mode !== "photo";
  if (K.mode === "batiment" && K.amb === "photo") K.amb = "soleil";
  $("kAmb").querySelectorAll("button").forEach(b => { b.classList.toggle("on", b.dataset.k === K.amb); b.hidden = b.dataset.k === "photo" && K.mode !== "photo"; });
  if (K.photo != null) $("kPhoto").value = K.photo;
  const calOk = c && c.photo != null && +c.photo === +K.photo;
  $("kCalibInfo").textContent = K.mode !== "photo" ? "" : calOk ? "✓ Caméra calée sur cette photo. Vous pouvez reprendre le calage si besoin." : "À faire d'abord : superposer la maquette à la photo.";
  $("kCalib").textContent = calOk ? "Reprendre le calage" : "Caler la caméra sur la photo";
  $("kSun").textContent = SUN.real ? "Soleil : le " + new Date(SUN.date + "T12:00").toLocaleDateString("fr-BE", {day: "numeric", month: "long"}) + " à " + hLabel(SUN.hr) + (GEO ? ", orienté sur le vrai nord" : "") + " (réglable avec ☀)."
    : K.mode === "photo" ? "Lumière : celle de la photo." : "Lumière : celle de l'ambiance choisie (ou le vrai soleil, avec ☀).";
  $("kNoPhoto").hidden = PH.length > 0; $("kPhoto").hidden = !PH.length; $("kCalib").parentNode.hidden = !PH.length; if (!PH.length) $("kCalibInfo").textContent = "";
  const an = (AMB.find(a_ => a_[0] === K.amb) || [, ""])[1];
  $("kSum").textContent = "Votre choix : " + (K.mode === "photo" ? "dans une photo" : "bâtiment seul") + " · " + an.toLowerCase();
  $("kOk").disabled = K.mode === "photo" && !calOk; }
function openKrea(mode){ const c = curCam(); if (!c) return; if (mode) K.mode = mode; if (K.mode === "photo" && K.amb === "soleil") K.amb = "photo";
  $("kT").textContent = "Rendu Krea — " + (c.name || "caméra"); kSync(); openSheet($("mKrea")); document.body.classList.add("krea"); }
$("cKrea").onclick = () => { $("cSave").click(); if (calibK == null) openKrea(); };   // la vue affichée est enregistrée, puis la fiche s'ouvre
$("kModeB").onclick = () => { K.mode = "batiment"; kSync(); };
$("kModeP").onclick = () => { K.mode = "photo"; if (K.amb === "soleil") K.amb = "photo"; kSync(); };
$("kPhoto").onchange = () => { K.photo = +$("kPhoto").value; kSync(); };
$("kCancel").onclick = () => closeSheets();
$("kCalib").onclick = async () => { const c = curCam(); if (!c || K.photo == null) return; closeSheets(); const L = +$("cLens").value;
  calibK = K.photo; calPts = (c.photo != null && +c.photo === +K.photo && c.pts) ? c.pts.map(q => ({m: q.m.slice(), p: q.p.slice()})) : []; ptMode = 0;
  frameAR = await imgAR(SH[K.photo].src); showFrame(true); useLens(L); $("ovR").value = 50; setOverlay(SH[K.photo].src, "Photo"); camBar(true, c);
  controls.maxPolarAngle = Math.PI * 0.95;   // une photo prise du trottoir regarde souvent un peu vers le haut
  toast("Calage : touchez « 📍 Point », puis le même angle sur la maquette et sur la photo. Après 4 points, « 🎯 Ajuster » trouve la caméra."); };
$("kOk").onclick = async () => { const c = curCam(); if (!c) return;
  if (!CM || !CM.sendToClaude) { toast("L'envoi n'est pas disponible ici : ouvrez la page sur claude.ai."); return; }
  try { const can = await CM.canSendToClaude(); if (can !== "available") { toast("L'envoi à Claude n'est pas disponible pour l'instant."); return; } } catch (e) {}
  const v = (window.VERSIONS || []).length > 1 ? curVersion : null, ph = K.mode === "photo" ? SH[K.photo] : null;
  const prm = ["id=" + c.id, "nom=" + (c.name || ""), "mode=" + K.mode, ph ? "photo=" + K.photo + ":" + ph.name.replace(/[;\]]/g, " ") : null, "ambiance=" + K.amb,
    "soleil=" + (SUN.real ? sunMoment() : "ambiance"), "cadre=" + (c.ar || 1.6).toFixed(3), v ? "version=" + v : null, propsParam()].filter(Boolean).join("; ");
  const note = $("kNote").value.trim();
  const txt = "Demande de rendu Krea (visionneuse) :\nK. [krea:cam:" + c.pos.map(x => (+x).toFixed(2)).join(",") + ">" + c.target.map(x => (+x).toFixed(2)).join(",") + "|" + c.lens + "mm] " + prm + (note ? "\nRemarque : " + note : "");
  try { const anchor = await CM.anchorFor($("title")); await CM.sendToClaude({anchor, text: ctxT(txt)}); c.sent = true; saveCams(c); demAdd({resume: "Krea · " + (c.name || "caméra") + " · " + (AMB.find(a_ => a_[0] === K.amb) || [, K.amb])[1].toLowerCase() + (v ? " · version " + v : ""), cams: [c.id], type: "krea", note: note || ""}); $("kNote").value = ""; closeSheets();
    toast("Demande envoyée. Le rendu arrivera dans la conversation et sous cette caméra."); }
  catch (e) { toast(e && e.code === "consent_required" ? "Autorisez la page à commenter, puis réessayez." : "L'envoi a échoué (" + (e && e.code || "erreur") + ")."); } };

(function loop(){ requestAnimationFrame(loop); if (anim) anim(); controls.update(); renderer.render(scene, cam); compass(); drawCalMk(); dimsDraw(); if (dirty || anim) { placeMarks(); dirty = false; } })();
resize();
}
</script>
</body>
</html>
"""

ATELIER_BOOT = """<style>
#home{position:fixed;inset:0;z-index:50;overflow-y:auto;background:light-dark(#eef1f3,#14171b);color:light-dark(#1d2329,#e6e9ec);font:15px/1.45 system-ui}
#home .in{max-width:980px;margin:0 auto;padding:calc(22px + env(safe-area-inset-top)) 16px calc(40px + env(safe-area-inset-bottom))}
#home h1{font-size:26px;margin:0}#home .sub{opacity:.7;margin:2px 0 18px}
#home .cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
#home .card{background:light-dark(#fff,#1d2329);border:1px solid light-dark(#d2d9df,#2d353d);border-radius:14px;overflow:hidden;cursor:pointer;text-align:left;padding:0;color:inherit;font:inherit;display:flex;flex-direction:column}
#home .card .th{aspect-ratio:16/10;background:light-dark(#dfe5ea,#262d35) center/cover no-repeat;display:flex;align-items:center;justify-content:center;font-size:30px;position:relative}
#home .card .bd{padding:10px 12px 12px}#home .card b{display:block;font-size:15px}#home .card small{display:block;opacity:.7;font-size:12.5px;margin-top:2px}
#home .tag{position:absolute;left:8px;top:8px;font:700 11px system-ui;background:#fdf0d5;color:#8a5a00;border-radius:9px;padding:2px 8px}#home .tag.prep{background:#e8eef8;color:#2a4f8f}
#home .card.new{border:2px dashed #c2410c;align-items:center;justify-content:center;min-height:170px;color:#c2410c;font-weight:700;background:transparent}
#home .card.new span{font-size:34px;line-height:1}
#np{background:light-dark(#fff,#1d2329);border:1px solid light-dark(#d2d9df,#2d353d);border-radius:16px;padding:16px;margin-top:16px}
#np h2{margin:0 0 10px;font-size:18px}#np label{display:block;font-size:13px;font-weight:600;margin:10px 0 4px}
#np input[type=text]{width:100%;box-sizing:border-box;font:16px system-ui;min-height:44px;border-radius:10px;border:1px solid light-dark(#c9d1d8,#3a434c);background:transparent;color:inherit;padding:0 10px}
#np textarea{width:100%;box-sizing:border-box;font:16px system-ui;min-height:60px;border-radius:10px;border:1px solid light-dark(#c9d1d8,#3a434c);background:transparent;color:inherit;padding:8px 10px}
#np .seg{display:flex;gap:6px}#np .seg button,#np .row button{flex:1;min-height:44px;border-radius:10px;border:1px solid light-dark(#c9d1d8,#3a434c);background:transparent;color:inherit;font:600 14px system-ui;cursor:pointer}
#np .seg button.on{border-color:#c2410c;box-shadow:inset 0 0 0 1px #c2410c;background:light-dark(#fbebe5,#3a2620)}
#drop{margin-top:6px;border:2px dashed light-dark(#b9c3cc,#45505b);border-radius:14px;padding:18px;text-align:center;cursor:pointer}#drop.over{border-color:#2d6cdf;background:light-dark(#eef3fb,#1c2533)}
#np .files{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}#np .files img{width:72px;height:54px;object-fit:cover;border-radius:6px}
#np .plans{font-size:13px;margin-top:8px;padding:8px 10px;border-radius:10px;background:light-dark(#fdf6e7,#2c2618)}
#np .row{display:flex;gap:8px;margin-top:14px}#np .row .pri{background:#2d6cdf;border-color:#2d6cdf;color:#fff}
#np .msg{font-size:13.5px;margin-top:10px}
.card{position:relative}.card.info{cursor:default;padding:14px;text-align:center}.card.info small{display:block;font-size:12.5px;opacity:.75;margin-top:6px;line-height:1.4}.card a.chat{position:absolute;right:8px;top:8px;width:40px;height:40px;border-radius:50%;background:rgba(255,255,255,.92);display:flex;align-items:center;justify-content:center;text-decoration:none;font-size:20px;box-shadow:0 2px 8px rgba(0,0,0,.2)}
</style>
<div id="home"><div class="in"><h1>Atelier 3D</h1><div class="sub" id="hSub">Chargement…</div><div class="cards" id="hCards"></div><div id="npBox"></div></div></div>
<script>
(async () => {
  const $h = id => document.getElementById(id), runJS = t => { const s = document.createElement("script"); s.textContent = t; document.head.appendChild(s); };
  const msg = t => { $h("hSub").textContent = t; };
  const esc = t => String(t == null ? "" : t).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
  let db = null; try { db = await (window.claude && window.claude.use ? window.claude.use("db") : null); } catch (e) {}
  if (!db) { msg("L'Atelier s'ouvre sur claude.ai, connecté à votre compte."); return; }
  let P = [];
  try { const snap = await Promise.race([db.collection("projets").get(), new Promise((_, no) => setTimeout(() => no("lent"), 12000))]);
    P = snap.docs.filter(d => d.exists).map(d => Object.assign({id: d.id}, d.data())).sort((a, b) => String(b.date || "").localeCompare(String(a.date || ""))); }
  catch (e) { msg("La liste des projets ne répond pas pour l'instant. Rouvrez la page dans un moment."); return; }
  window.ATELIER_URL = "__ATELIER_URL__";
  window.PROJETS = P.map(p => ({id: p.id, nom: p.nom, phase: p.phase, date: p.date}));
  let id = location.hash.slice(1); if (/^client/.test(id)) { window.CLIENT_MODE = true; id = id.replace(/^client-?/, ""); }
  if (id === "accueil") id = "";
  addEventListener("hashchange", () => location.reload());

  async function openProject(pj){
    if (!pj.scripts || !pj.scripts.length) { msg("« " + (pj.nom || pj.id) + " » est en préparation : j'attends ses plans pour monter la maquette."); return false; }
    window.PROJET = {id: pj.id, nom: pj.nom || pj.id, discussion: /^https:\\/\\//.test(pj.discussion || "") ? pj.discussion : "", drive: pj.drive || null};
    window.ATELIER_FICHIERS = pj.fichiers || {};
    document.title = (pj.titre || pj.nom || "Projet") + " — Atelier 3D"; document.getElementById("title").textContent = pj.titre || pj.nom || "Projet";
    try { for (const [i, a] of pj.scripts.entries()) { msg("Ouverture de « " + (pj.nom || pj.id) + " »… " + (i + 1) + "/" + pj.scripts.length);
        const r = await fetch(/[\\/.]/.test(a) ? a : "/_blob/" + a); if (!r.ok) throw new Error(a); runJS(await r.text()); } }
    catch (e) { msg("Un fichier du projet manque (" + e.message + "). Dites-le-moi dans la conversation."); return false; }
    if (!window.MODEL_B64) { msg("La maquette de ce projet n'est pas encore là."); return false; }
    runJS(document.getElementById("app").textContent); document.getElementById("home").remove(); return true; }

  // ---- mise à jour en direct : quand Claude publie une nouvelle phase, la page le voit
  function liveProject(pj){ let first = true, waiting = false;
    const sig = d => JSON.stringify([d.date || "", d.scripts || [], d.phase || ""]), base = sig(pj);
    const reloadNow = () => { try { sessionStorage.setItem("atelier:recharge", "1"); } catch (e) {} location.reload(); };
    const busy = () => !!document.querySelector(".sheet.open") || (typeof noteMode !== "undefined" && noteMode);
    addEventListener("visibilitychange", () => { if (waiting && document.visibilityState === "visible" && !busy()) reloadNow(); });
    try { db.doc("projets/" + pj.id).onSnapshot(s => { if (!s.exists) return; const d = s.data(); if (first && sig(d) === base) { first = false; return; } first = false;
      if (sig(d) === base || !d.scripts || !d.scripts.length) return; waiting = true;
      if (document.visibilityState !== "visible") return;
      let b = document.getElementById("liveBar"); if (!b) { b = document.createElement("button"); b.id = "liveBar"; b.onclick = reloadNow;
        b.style.cssText = "position:fixed;left:50%;top:calc(env(safe-area-inset-top) + 58px);transform:translateX(-50%);z-index:60;padding:10px 16px;border-radius:999px;border:0;background:#2d6cdf;color:#fff;font:600 14px system-ui;box-shadow:0 4px 18px rgba(0,0,0,.25)";
        document.body.appendChild(b); }
      b.textContent = "🔄 Nouvelle version" + (d.phase ? " — " + d.phase : "") + " · Afficher"; }, () => {}); } catch (e) {} }
  if (id) { const pj = P.find(p => p.id === id); if (pj) { $h("hCards").innerHTML = ""; if (await openProject(pj)) { liveProject(pj); return; } }
    else if (window.CLIENT_MODE) { msg("Ce projet n'existe plus."); return; } }
  if (window.CLIENT_MODE) return;

  // ---- accueil : cartes des projets
  msg(P.length ? P.length + " projet" + (P.length > 1 ? "s" : "") : "Pas encore de projet : créez le premier.");
  const C = $h("hCards"); C.innerHTML = "";
  for (const p of P) { const b = document.createElement("button"); b.className = "card";
    const prep = !p.scripts || !p.scripts.length;
    b.innerHTML = '<div class="th">🏠' + (prep ? '<span class="tag prep">en préparation</span>' : '<span class="tag" hidden></span>') + '</div><div class="bd"><b>' + esc(p.nom || p.id) + '</b><small>' +
      esc([p.phase ? "phase " + p.phase : null, p.date ? new Date(p.date).toLocaleDateString("fr-BE") : null].filter(Boolean).join(" · ")) + '</small></div>';
    b.onclick = () => { location.hash = p.id; }; C.appendChild(b);
    if (/^https:\\/\\//.test(p.discussion || "")) { const a = document.createElement("a"); a.href = p.discussion; a.target = "_blank"; a.rel = "noopener"; a.className = "chat"; a.textContent = "💬";
      a.title = "Ouvrir la discussion du projet"; a.onclick = e => e.stopPropagation(); b.appendChild(a); }
    (async () => { try { const g = await db.collection("projets/" + p.id + "/galerie").orderBy("date", "desc").limit(6).get();
        const im = g.docs.map(d => d.data()).find(x => x && x.asset && x.kind !== "pdf"); if (im) { const th = b.querySelector(".th"); th.style.backgroundImage = "url('/_blob/" + im.asset + "')"; th.firstChild.textContent = ""; }
        const dm = await db.collection("projets/" + p.id + "/demandes").where("statut", "in", ["envoyee", "en_cours"]).get();
        if (dm.size) { const t = b.querySelector(".tag"); t.hidden = false; t.textContent = "⏳ " + dm.size + " en cours"; } } catch (e) {} })(); }
  // accueil en direct : ne recharge que si la liste a vraiment changé (un instantané peut arriver plusieurs fois)
  const homeSig = L => JSON.stringify(L.map(p => [p.id, p.date || "", p.phase || "", (p.scripts || []).length, p.discussion || ""]).sort((x, y) => x[0] < y[0] ? -1 : 1)), sig0 = homeSig(P);
  try { db.collection("projets").onSnapshot(snap => { const L = snap.docs.filter(d => d.exists).map(d => Object.assign({id: d.id}, d.data()));
      if (homeSig(L) !== sig0 && document.getElementById("home") && document.visibilityState === "visible") location.reload(); }, () => {}); } catch (e) {}
  // nouveau projet : tout part de la discussion (plans, photos, adresse), Claude crée la carte ici
  const nb = document.createElement("div"); nb.className = "card new info"; nb.innerHTML = "<span>＋</span><b>Nouveau projet</b><small>Ouvrez une discussion dans le Projet « Atelier 3D », joignez plans et photos, et écrivez « nouveau projet », avec le nom et l'adresse. La carte apparaîtra ici.</small>"; C.appendChild(nb);

  // ---- nouveau projet
  function newProject(){ const box = $h("npBox"); const st = {sit: "existant", photos: [], plans: []};
    box.innerHTML = '<div id="np"><h2>Nouveau projet</h2>' +
      '<label for="npN">Nom du projet</label><input type="text" id="npN" placeholder="ex. Maison Dupont">' +
      '<label for="npC">Client (facultatif)</label><input type="text" id="npC">' +
      '<label for="npA">Adresse ou commune</label><input type="text" id="npA" placeholder="sert au vrai nord et au relevé des abords">' +
      '<label>Situation</label><div class="seg"><button data-s="existant" class="on">Bâtiment existant</button><button data-s="terrain">Terrain nu</button></div>' +
      '<label>Plans et photos de référence</label><div id="drop">Glissez ici un dossier ou des fichiers<br><small>ou touchez pour choisir des photos</small></div>' +
      '<input type="file" id="npF" accept="image/*,.pdf,.dxf,.dwg" multiple hidden>' +
      '<div class="files" id="npPh"></div><div class="plans" id="npPl" hidden></div>' +
      '<label for="npR">Remarque (facultatif)</label><textarea id="npR" placeholder="matériaux voulus, nombre de versions…"></textarea>' +
      '<div class="row"><button id="npCancel">Annuler</button><button id="npOk" class="pri">Créer le projet</button></div><div class="msg" id="npM"></div></div>';
    box.scrollIntoView({behavior: "smooth"}); $h("npN").focus();
    box.querySelectorAll(".seg button").forEach(b => b.onclick = () => { st.sit = b.dataset.s; box.querySelectorAll(".seg button").forEach(x => x.classList.toggle("on", x === b)); });
    const add = f => { if (!/\\.(dxf|dwg|pdf)$/i.test(f.name) && (/^image\\//.test(f.type) || /\\.(jpe?g|png|webp|heic)$/i.test(f.name))) { st.photos.push(f); const im = document.createElement("img"); im.alt = f.name; im.src = URL.createObjectURL(f); $h("npPh").appendChild(im); }
      else if (/\\.(dxf|dwg|pdf)$/i.test(f.name)) { st.plans.push(f); const pl = $h("npPl"); pl.hidden = false;
        pl.innerHTML = "<b>Plans repérés (" + st.plans.length + ")</b> : " + st.plans.map(x => esc(x.name)).join(", ") + "<br>Ceux-là, envoyez-les-moi dans la conversation avec le trombone 📎 : je ne peux récupérer un plan que par là."; } };
    const walk = async (entry) => { if (entry.isFile) await new Promise(r => entry.file(f => { add(f); r(); }, r)); else if (entry.isDirectory) { const rd = entry.createReader(); let ents = [];
        do { const batch = await new Promise(r => rd.readEntries(r, () => r([]))); ents = batch; for (const e of batch) await walk(e); } while (ents.length); } };
    const dz = $h("drop"); dz.onclick = () => $h("npF").click(); $h("npF").onchange = e => [...e.target.files].forEach(add);
    dz.ondragover = e => { e.preventDefault(); dz.classList.add("over"); }; dz.ondragleave = () => dz.classList.remove("over");
    dz.ondrop = async e => { e.preventDefault(); dz.classList.remove("over"); const items = [...(e.dataTransfer.items || [])];
      if (items.length && items[0].webkitGetAsEntry) { for (const it of items) { const en = it.webkitGetAsEntry(); if (en) await walk(en); } } else [...e.dataTransfer.files].forEach(add); };
    $h("npCancel").onclick = () => { box.innerHTML = ""; };
    $h("npOk").onclick = async () => { const nom = $h("npN").value.trim(); if (!nom) { $h("npM").textContent = "Donnez un nom au projet."; return; }
      $h("npOk").disabled = true; const M = t => { $h("npM").textContent = t; };
      const pid = nom.normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) + "-" + Math.random().toString(36).slice(2, 6);
      const now = new Date().toISOString().slice(0, 16);
      let assets = null; try { assets = await window.claude.use("assets"); } catch (e) {}
      const ph = [];
      for (const [i, f] of st.photos.entries()) { M("Envoi des photos… " + (i + 1) + "/" + st.photos.length);
        try { const bmp = await createImageBitmap(f); const k = Math.min(1, 1800 / Math.max(bmp.width, bmp.height)), cv = document.createElement("canvas"); cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
          cv.getContext("2d").drawImage(bmp, 0, 0, cv.width, cv.height); const blob = await new Promise(r => cv.toBlob(r, "image/jpeg", 0.85)); const up = assets ? await assets.upload(blob) : null; if (up && up.id) ph.push({nom: f.name, asset: up.id}); }
        catch (e) {} }
      try { await db.doc("projets/" + pid).set({nom, titre: nom, phase: "plans à recevoir", date: now, client: $h("npC").value.trim(), adresse: $h("npA").value.trim(), situation: st.sit, remarque: $h("npR").value.trim(), scripts: [], plans_annonces: st.plans.map(x => x.name)});
        for (const [i, x] of ph.entries()) await db.doc("projets/" + pid + "/galerie/photo-" + (i + 1)).set({kind: "photo", title: x.nom, asset: x.asset, date: now});
        await db.collection("projets/" + pid + "/demandes").add({date: now, statut: "envoyee", type: "projet", resume: "Nouveau projet : en attente des plans"}); }
      catch (e) { M("Le projet n'a pas pu être créé (" + (e && e.code || "erreur") + ")."); $h("npOk").disabled = false; return; }
      let sent = false; try { const cm = await window.claude.use("comments"); if (cm && cm.sendToClaude) { const anchor = await cm.anchorFor($h("npBox"));
          await cm.sendToClaude({anchor, text: "[projet:" + pid + " — " + nom + "]\\nNouveau projet créé depuis l'Atelier : « " + nom + " »" + ($h("npC").value.trim() ? " ; client " + $h("npC").value.trim() : "") + ($h("npA").value.trim() ? " ; " + $h("npA").value.trim() : "") + " ; " + (st.sit === "terrain" ? "terrain nu" : "bâtiment existant") +
            " ; " + ph.length + " photo(s) dans projets/" + pid + "/galerie" + (st.plans.length ? " ; plans annoncés : " + st.plans.map(x => x.name).join(", ") : "") + ($h("npR").value.trim() ? "\\nRemarque : " + $h("npR").value.trim() : "")}); sent = true; } } catch (e) {}
      $h("np").innerHTML = "<h2>« " + esc(nom) + " » est créé</h2><p>" + ph.length + " photo(s) enregistrée(s) dans le projet." + (sent ? " Je suis prévenu." : "") + "</p><p><b>Dernière étape :</b> envoyez-moi les plans (DXF de préférence, sinon DWG ou PDF) dans la conversation avec le trombone 📎. Je monte la maquette et le projet s'ouvrira ici.</p>" +
        (st.plans.length ? "<p>Plans à joindre : " + st.plans.map(x => esc(x.name)).join(", ") + "</p>" : "") + '<div class="row"><button onclick="location.reload()">Retour aux projets</button></div>'; }; }
})();
</script>"""

def atelier_html(html, url=""):
    """Visionneuse en mode Atelier : les données du projet choisi sont chargées depuis la base et les fichiers de l'artifact."""
    for f in ("sheets", "questions", "variants", "model", "extras"):
        html = html.replace(f'<script src="{f}.js"></script>\n', "", 1)
    i = html.rindex("<script>\n{"); j = html.rindex("</script>")
    return html[:i] + ATELIER_BOOT.replace("__ATELIER_URL__", url) + '\n<script type="text/plain" id="app">\n' + html[i + len("<script>\n"):j] + "</script>" + html[j + len("</script>"):]

def cmd_atelier(a):
    """Atelier 3D : prépare un projet pour l'appli unique.
    1. viewer … --out vis (comme d'habitude) ; 2. upload_asset de vis/*.js sauf variants.js → map.json {"model.js": "<opaque_id>", …} ;
    3. atelier --vis vis --map map.json → réécrit variants.js (versions) : upload, ajoute son id à map.json ;
    4. atelier --vis vis --map map.json --id … --nom … → la fiche à écrire (db_write set projets/<id>)."""
    m = json.load(open(a.map)) if os.path.exists(a.map) else {}
    vj = os.path.join(a.vis, "variants.js"); txt = open(vj).read()
    for k, v in m.items():
        if k.startswith("model_") and k.endswith(".js"): txt = txt.replace(f'"file": "{k}"', f'"file": "/_blob/{v}"')
    if "variants.js" not in m:
        out = os.path.join(a.vis, "variants_atelier.js"); open(out, "w").write(txt)
        print(json.dumps({"etape": "téléverse ce fichier sous le nom variants.js, ajoute son id à map.json sous \"variants.js\", puis relance", "fichier": out}, ensure_ascii=False)); return
    order = [m[f] for f in ("sheets.js", "questions.js", "variants.js", "model.js", "extras.js") if f in m]
    from datetime import datetime
    doc = {"nom": a.nom, "titre": a.titre or a.nom, "phase": a.phase or "", "date": datetime.now().strftime("%Y-%m-%dT%H:%M"), "scripts": order,
           "fichiers": m}
    print(json.dumps({"db_write": {"op": "set", "path": f"projets/{a.id}", "data": doc},
                      "note": "les caméras et la galerie du projet vont dans projets/<id>/cameras et projets/<id>/galerie"}, ensure_ascii=False, indent=1))

def slim_glb(data):
    """Allège le GLB pour la visionneuse (téléphone) : sans normales (ombrage à facettes recalculé par la visionneuse,
    juste pour des faces planes) et textures PNG opaques passées en JPEG. Le GLB livré, lui, reste complet."""
    import struct, io
    from PIL import Image
    try:
        jl = struct.unpack("<I", data[12:16])[0]; j = json.loads(data[20:20 + jl])
        o2 = 20 + jl; bl = struct.unpack("<I", data[o2:o2 + 4])[0]; binb = data[o2 + 8:o2 + 8 + bl]
        drop = set()
        for m in j.get("meshes", []):
            for pr in m.get("primitives", []):
                n = pr.get("attributes", {}).pop("NORMAL", None)
                if n is not None: drop.add(n)
        repl = {}
        for im in j.get("images", []):
            if im.get("mimeType") == "image/png" and "bufferView" in im:
                bv = j["bufferViews"][im["bufferView"]]; raw = binb[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
                pim = Image.open(io.BytesIO(raw))
                if pim.mode in ("RGBA", "LA") and min(pim.getchannel("A").getextrema()) < 255: continue
                buf = io.BytesIO(); pim.convert("RGB").save(buf, "JPEG", quality=85); repl[im["bufferView"]] = buf.getvalue(); im["mimeType"] = "image/jpeg"
        if drop:   # retire les accesseurs des normales et renumérote les autres
            keep = [i_ for i_ in range(len(j.get("accessors", []))) if i_ not in drop]; amap = {o_: n_ for n_, o_ in enumerate(keep)}
            j["accessors"] = [j["accessors"][i_] for i_ in keep]
            for m in j.get("meshes", []):
                for pr in m.get("primitives", []):
                    pr["attributes"] = {k_: amap[v_] for k_, v_ in pr.get("attributes", {}).items()}
                    if "indices" in pr: pr["indices"] = amap[pr["indices"]]
            drop = set()
        used = {acc.get("bufferView") for i_, acc in enumerate(j.get("accessors", [])) if i_ not in drop}
        used |= {im.get("bufferView") for im in j.get("images", [])}
        newbin = bytearray(); remap = {}; views = []
        for i_, bv in enumerate(j["bufferViews"]):
            if i_ not in used: continue
            chunk = repl.get(i_) or binb[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
            while len(newbin) % 4: newbin.append(0)
            nb = dict(bv); nb["byteOffset"] = len(newbin); nb["byteLength"] = len(chunk); newbin += chunk
            remap[i_] = len(views); views.append(nb)
        while len(newbin) % 4: newbin.append(0)
        j["bufferViews"] = views
        for acc in j.get("accessors", []):
            if "bufferView" in acc: acc["bufferView"] = remap.get(acc["bufferView"], 0)
        for im in j.get("images", []):
            if "bufferView" in im: im["bufferView"] = remap[im["bufferView"]]
        j["buffers"] = [{"byteLength": len(newbin)}]
        js = json.dumps(j, separators=(",", ":")).encode()
        while len(js) % 4: js += b" "
        total = 12 + 8 + len(js) + 8 + len(newbin)
        return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
                + struct.pack("<II", len(newbin), 0x004E4942) + bytes(newbin))
    except Exception as e:
        print("allègement du GLB impossible, GLB complet utilisé :", e); return data

def cmd_viewer(a):
    """Écrit index.html + model.js (GLB en base64) : à publier avec publish_files, puis déclarer
    capabilities {"comments": {"customAnchors": true}} pour épingler des commentaires sur la maquette."""
    import base64
    os.makedirs(a.out, exist_ok=True)
    b64 = base64.b64encode(slim_glb(open(a.glb, "rb").read())).decode()
    open(os.path.join(a.out, "model.js"), "w").write('window.MODEL_B64="' + b64 + '";\n')
    import re as _re
    vers = [{"name": a.base_name, "file": None}]
    for spec in a.variant:
        nm, _, path = spec.partition("=")
        fn = "model_" + _re.sub(r"[^A-Za-z0-9_-]", "_", nm) + ".js"
        vb = base64.b64encode(slim_glb(open(path, "rb").read())).decode()
        open(os.path.join(a.out, fn), "w").write('window.MODEL_B64_V=window.MODEL_B64_V||{};window.MODEL_B64_V[' + json.dumps(nm) + ']="' + vb + '";\n')
        vers.append({"name": nm, "file": fn})
    extra_js = ""
    if getattr(a, "backup", None): extra_js += "window.BACKUP_URL=" + json.dumps(a.backup) + ";"
    if getattr(a, "hub", None): extra_js += "window.HUB_URL=" + json.dumps(a.hub) + ";"
    open(os.path.join(a.out, "variants.js"), "w").write(extra_js + "window.VERSIONS=" + json.dumps(vers if len(vers) > 1 else [], ensure_ascii=False).replace("<", "\\u003c") + ";\n")
    t = a.title.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    sheets = []
    if a.sheets and os.path.exists(a.sheets):
        for sh in json.load(open(a.sheets)):
            from PIL import Image
            import io
            im = Image.open(sh["file"]).convert("RGB"); im.thumbnail((2400, 2400)); buf = io.BytesIO(); im.save(buf, "JPEG", quality=86)
            e_ = {"name": sh["name"], "view": sh.get("view"), "clip": sh.get("clip"),
                  "src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}
            if sh.get("overlay") and os.path.exists(sh["overlay"]):
                ov = Image.open(sh["overlay"]).convert("RGBA"); ov.thumbnail((2400, 2400)); b2 = io.BytesIO(); ov.save(b2, "PNG", optimize=True)
                e_["overlay"] = "data:image/png;base64," + base64.b64encode(b2.getvalue()).decode()
            sheets.append(e_)
    if getattr(a, "photos", None) and os.path.exists(a.photos):
        # photos du terrain nu ou du bâtiment existant : mêmes feuilles que les plans, repérées en % de l'image
        # (clip [0,-100,100,0] → un commentaire « plan:k:X,Y » donne X = % depuis la gauche, -Y = % depuis le haut)
        from PIL import Image, ImageOps
        import io
        for ph in json.load(open(a.photos)):
            im0 = Image.open(ph["file"]); f35 = None
            try: f35 = float(im0.getexif().get_ifd(0x8769).get(41989) or 0) or None
            except Exception: f35 = None
            im = ImageOps.exif_transpose(im0).convert("RGB"); ar_ = im.width / im.height; im.thumbnail((2000, 2000))
            lens_w = ph.get("lens") or (round(f35 * 36 / (43.27 * ar_ / math.sqrt(1 + ar_ * ar_)), 1) if f35 else None)
            buf = io.BytesIO(); im.save(buf, "JPEG", quality=84)
            kind = {"terrain": "terrain nu", "existant": "existant"}.get(ph.get("kind"), ph.get("kind") or "photo")
            sheets.append({"name": "Photo " + kind + " — " + ph.get("name", os.path.basename(ph["file"])), "view": ph.get("view"),
                           "clip": [0, -100, 100, 0], "photo": True, **({"lens": lens_w} if lens_w else {}),
                           "src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
    open(os.path.join(a.out, "sheets.js"), "w").write("window.SHEETS=" + json.dumps(sheets, ensure_ascii=False).replace("<", "\\u003c") + ";\n")
    # nord réel (config.json → geo), rendus Krea reçus, caméras déjà envoyées
    ex = {}
    if getattr(a, "config", None) and os.path.exists(a.config):
        g_ = json.load(open(a.config)).get("geo")
        if g_: ex["GEO"] = {k: g_[k] for k in ("lat", "lng", "nord_plan", "tz") if k in g_}
        pal = json.load(open(a.config)).get("palette")   # liste du client : [{"nom", "ral" ou "color" [r,g,b] ou "hex", "pour": "Brique" | ["Menuiseries"]}]
        if pal:
            for p_ in pal:
                if p_.get("ral") and not p_.get("hex") and str(p_["ral"]) in RAL: p_["hex"] = "#%02x%02x%02x" % RAL[str(p_["ral"])]
            ex["PALETTE"] = pal
        # fiches matériaux (fabricant, lien, teinte, échantillon) par version, pour le panneau Matériaux
        cfg_ = json.load(open(a.config)); cdir = os.path.dirname(os.path.abspath(a.config)); FI = {}
        for vk in [a.base_name] + [x.split("=", 1)[0] for x in (a.variant or [])]:
            vc = cfg_ if vk == a.base_name else _krea_cfg(cfg_, vk); lst = []
            for n, f in _fiches(vc, cdir).items():
                if not (f.get("fabricant") or f.get("reference") or f.get("ral") or f.get("echantillon")): continue
                e = {"mat": n, "nom": " ".join(x for x in (f.get("fabricant"), f.get("reference")) if x) or (f"RAL {f['ral']}" if f.get("ral") else n),
                     **{k: f[k] for k in ("url", "ral", "role") if f.get(k)}, **({"hex": "#%02x%02x%02x" % tuple(int(x) for x in f["rgb"])} if f.get("rgb") else {})}
                if f.get("echantillon"):
                    from PIL import Image as _Im; import io as _io, base64 as _b64
                    im_ = _Im.open(f["echantillon"]).convert("RGB"); im_.thumbnail((180, 180)); bf = _io.BytesIO(); im_.save(bf, "JPEG", quality=80)
                    e["img"] = "data:image/jpeg;base64," + _b64.b64encode(bf.getvalue()).decode()
                lst.append(e)
            if lst: FI[vk] = lst
        if FI: ex["FICHES"] = FI
    if getattr(a, "cameras", None) and os.path.exists(a.cameras):
        cs = json.load(open(a.cameras)); cs = cs.get("cameras", cs) if isinstance(cs, dict) else cs
        ex["CAMERAS"] = [{"id": c.get("id") or "s" + str(i + 1), "name": c.get("note") or c.get("name") or f"Vue {i + 1}", "pos": c["pos"], "target": c["target"],
                          "lens": c.get("lens", 28), **({"ar": c["ar"]} if c.get("ar") else {}), **({"photo": c["photo"]} if c.get("photo") is not None else {})}
                         for i, c in enumerate(cs)]
    if getattr(a, "renders", None) and os.path.exists(a.renders):
        from PIL import Image
        import io
        rs = []
        for r_ in json.load(open(a.renders)):
            im = Image.open(r_["file"]).convert("RGB"); im.thumbnail((1800, 1800)); buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
            rs.append({"id": r_.get("id") or os.path.basename(r_["file"]), "title": r_.get("title", "Rendu Krea"), "cam": r_["cam"],
                       "src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
        ex["RENDERS"] = rs
    if getattr(a, "galerie", None) and os.path.exists(a.galerie):
        from PIL import Image
        import io
        gs = []
        for i, g_ in enumerate(json.load(open(a.galerie))):
            im = Image.open(g_["file"]).convert("RGB"); im.thumbnail((1800, 1800)); buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
            gs.append({k: g_[k] for k in ("cam", "camName", "kind", "title", "version", "date") if k in g_} | {"id": g_.get("id") or f"g{i + 1}",
                       "src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
        ex["GALLERY"] = gs
    open(os.path.join(a.out, "extras.js"), "w").write("".join(f"window.{k}=" + json.dumps(v, ensure_ascii=False).replace("<", "\\u003c") + ";\n" for k, v in ex.items()) or "\n")
    qs = json.load(open(a.questions)) if a.questions and os.path.exists(a.questions) else []
    open(os.path.join(a.out, "questions.js"), "w").write("window.QUESTIONS=" + json.dumps(qs, ensure_ascii=False).replace("<", "\\u003c") + ";\n")
    html_ = VIEWER_HTML.replace("__TITLE__", t)
    open(os.path.join(a.out, "index.html"), "w").write(atelier_html(html_, getattr(a, "atelier_url", "") or "") if getattr(a, "atelier", False) else html_)
    print(json.dumps({"index": os.path.join(a.out, "index.html"), "model": os.path.join(a.out, "model.js"),
                      "taille_mo": round(len(b64) / 1e6, 1)}))

def cmd_cams(a):
    """Caméras posées par l'utilisateur dans la visionneuse ([cam:x,y,z>tx,ty,tz|28mm] dans ses commentaires) → JSON pour --beauty."""
    import re
    txt = open(a.text).read() if os.path.exists(a.text) else a.text
    out = json.load(open(a.out)) if os.path.exists(a.out) else {}
    cams = []
    for i, m in enumerate(re.finditer(r"\[cam:(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)>(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)\|([\d.]+)mm\]\s*(?:Caméra de rendu\s*—\s*)?([^\n]*)", txt)):
        v = [float(g) for g in m.groups()[:7]]
        cams.append({"name": f"cam{i + 1}", "pos": v[:3], "target": v[3:6], "lens": v[6], "note": m.group(8).strip()})
    out["cameras"] = cams
    json.dump(out, open(a.out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))

# ----------------------------------------------------------------- rendus Krea demandés depuis la visionneuse
KREA_AMB = {
    "soleil":   ("Sunny late-spring day, clear blue sky with a few light clouds, crisp natural shadows", {"sun_elevation": 38, "front": 125}),
    "doux":     ("Soft bright overcast light, luminous diffuse sky, gentle soft shadows", {"sun_elevation": 30, "front": 140, "sun_strength": 1.2, "haze": 4.0}),
    "couchant": ("Golden hour just before sunset, warm low sunlight grazing the facades, long soft shadows, glowing warm sky", {"sun_elevation": 6, "front": 115}),
    "hiver":    ("Clear winter day, cold crisp light, bare deciduous trees, light frost on the lawn", {"sun_elevation": 14, "front": 130}),
    "pluie":    ("Just after a rain shower, wet reflective paving, dramatic clearing sky with sunlight breaking through", {"sun_elevation": 24, "front": 135, "sun_strength": 2.2}),
    "photo":    ("Match the lighting, sun direction, colours, white balance, weather and grain of the photograph exactly", {"sun_elevation": 30, "front": 125}),
}

def parse_krea(text):
    """« K. [krea:cam:x,y,z>tx,ty,tz|28mm] id=…; nom=…; mode=…; … » (+ « Remarque : … ») → liste de demandes."""
    out = []
    for m in re.finditer(r"\[krea:cam:(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)>(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)\|([\d.]+)mm\]\s*([^\n]*)(?:\n\s*Remarque\s*:\s*([^\n]*))?", text):
        v = [float(g) for g in m.groups()[:7]]
        kv = {}
        for part in m.group(8).split(";"):
            k_, _, val = part.partition("=")
            if k_.strip(): kv[k_.strip()] = val.strip()
        ph = kv.get("photo")
        out.append({"id": kv.get("id") or f"k{len(out) + 1}", "name": kv.get("nom") or f"vue{len(out) + 1}", "pos": v[:3], "target": v[3:6], "lens": v[6],
                    "mode": kv.get("mode", "batiment"), "photo": int(ph.split(":")[0]) if ph and ph.split(":")[0].isdigit() else None,
                    "photo_name": ph.split(":", 1)[1] if ph and ":" in ph else None, "ambiance": kv.get("ambiance", "soleil"),
                    "soleil": kv.get("soleil", "ambiance"), "ar": float(kv.get("cadre", 1.6)), "version": kv.get("version"), "type": kv.get("type", "krea"),
                    "qualite": kv.get("qualite") or ("express" if kv.get("type", "krea") == "krea" else "finale"),
                    "note": (m.group(9) or "").strip(),
                    "scene": [dict(zip(("t", "x", "y", "r"), [it.split(":")[0]] + [float(v) for v in it.split(":")[1].split(",")])) for it in kv.get("scene", "").split("|") if ":" in it]})
    return out

def krea_materials(cfg, refs=None):
    """Phrase des matériaux pour Krea : la teinte décrite (Krea ne connaît pas les références commerciales) et la couleur,
    plus le rôle des images d'échantillon jointes (image 2, 3…)."""
    import numpy as np
    fs = _fiches(cfg, cfg.get("_dir", "."))
    parts = []
    for n, f in fs.items():
        if not (f.get("teinte") or f.get("ral")): continue
        what = f.get("role") or n.replace("_", " ").lower()
        col = f" (RAL {f['ral']})" if f.get("ral") else ""
        rgb = f" — colour close to RGB {tuple(int(x) for x in np.clip(np.array(f['rgb']) * (1 if f.get('ral') else KREA_SUN), 0, 255))} in sunlight" if f.get("rgb") and not f.get("approx") else ""
        parts.append(f"{what}: {f.get('teinte') or 'smooth matt aluminium'}{col}{rgb}")
    if not parts: return ""
    txt = " Materials, match these colours exactly: " + "; ".join(parts) + "."
    if refs: txt += " " + " ".join(f"Image {i + 2} is the manufacturer sample of the {r['role']}: match its colour, texture and joints." for i, r in enumerate(refs))
    return txt

def krea_prompt(req, cfg, refs=None):
    """Prompt strict (leçons Marchisello) : garder cadrage et géométrie à l'identique, rien ajouter ni enlever, décrire les éléments
    de gauche à droite (krea.elements, par caméra si besoin), les matériaux par leur teinte et non par leur nom commercial."""
    k = cfg.get("krea", {})
    el = k.get("elements")
    if isinstance(el, dict): el = el.get(req.get("id")) or el.get(req.get("name")) or el.get("*")
    desc = el or k.get("description") or "the materials and colours shown in the source image"
    strict = ("STRICT: keep the identical camera, framing and composition (no crop, zoom or shift); keep every element exactly where it is with the same shape and size. "
              "Do NOT add, remove, move, resize or redesign anything: same openings, glazing divisions, doors, roofs, chimneys, walls and fences.")
    amb = KREA_AMB.get(req["ambiance"], KREA_AMB["soleil"])[0]
    note = (" " + req["note"].rstrip(".") + ".") if req.get("note") else ""
    if req.get("scene"):
        names = {"arbre": "the green ball-on-trunk shapes with real mature deciduous trees", "arbuste": "the small green balls with real shrubs", "haie": "the green boxes with a real trimmed hedge",
                 "voiture": "the grey box shapes with a real modern car", "personne": "the grey standing figures with real people", "velo": "the thin grey panel with a real bicycle"}
        kinds = sorted({p["t"] for p in req["scene"] if p["t"] in names})
        note += " The simple grey and green volumes are placeholders: replace " + "; ".join(names[k] for k in kinds) + ", keeping exactly their position and size in the image."
    extra = (" " + k["extra"].rstrip(".") + ".") if k.get("extra") else ""
    mats = krea_materials(cfg, refs)
    if req["mode"] == "photo":
        return (f"This is a real photograph into which a 3D model of a planned house has been inserted. Make the house look as if it had truly been "
                f"photographed there: same light, sun direction, shadows, white balance, depth of field, sharpness and grain as the rest of the photo; "
                f"add realistic contact shadows and ground transitions, slight weathering. {strict} The house, left to right: {desc}.{mats} "
                f"Keep every other part of the photograph unchanged (street, neighbouring buildings, sky, trees, cars). {amb}.{extra}{note}")
    ground = "" if cfg.get("site") else " Replace the plain ground with a well-kept lawn, a simple paved path to the entrance and low planting; quiet residential street context."
    return (f"Photorealistic edit of this exact 3D architectural render. {strict} Only turn it into a real photograph with real materials. "
            f"Left to right: {desc}.{mats} {amb}.{ground}{extra}{note}")

def cmd_krea(a):
    """Prépare une demande de rendu Krea venue de la visionneuse : beauty.json (caméra, soleil réel ou d'ambiance, cadre, fond
    transparent pour une photo), commande Blender, prompt ; --composite incruste le rendu transparent dans la photo."""
    if a.composite:
        from PIL import Image
        ph = Image.open(a.photo).convert("RGB"); rd = Image.open(a.composite).convert("RGBA").resize(ph.size, Image.LANCZOS)
        ph.paste(rd, (0, 0), rd); ph.save(a.out, quality=93); print(json.dumps({"composite": a.out, "size": ph.size})); return
    txt = open(a.text).read() if os.path.exists(a.text) else a.text
    cfg = json.load(open(a.config)) if a.config and os.path.exists(a.config) else {}
    reqs = parse_krea(txt)
    if not reqs: sys.exit("aucune demande [krea:…] trouvée dans le texte")
    mg = re.search(r"\n\s*Remarque\s*:\s*([^\n]*)\s*$", txt)   # remarque commune d'une demande en lot
    for q in reqs:
        if not q["note"] and mg: q["note"] = mg.group(1).strip()
    vglb = dict(x.split("=", 1) for x in (a.variant_glb or []))
    cfg["_dir"] = os.path.dirname(os.path.abspath(a.config)) if a.config else "."
    geo = cfg.get("geo"); res = []
    for q in reqs:
        d = os.path.join(a.out, (re.sub(r"[^\w-]+", "_", q["name"]) or q["id"]) + (f"_v{q['version']}" if q.get("version") else "")); os.makedirs(d, exist_ok=True)
        xp = q["qualite"] == "express"   # Krea repeint matériaux et lumière : la base n'a besoin que de la géométrie, du cadrage et des ombres
        L_ = 1280 if xp else 1600; W = L_ if q["ar"] >= 1 else int(round(L_ * q["ar"])); H = int(round(W / q["ar"]))
        smp = min(a.samples, 16) if xp else a.samples
        B = {"qualite": q["qualite"], "cameras": [{"name": "base", "pos": q["pos"], "target": q["target"], "lens": q["lens"], **({"exact": True} if q["mode"] == "photo" else {})}],
             "size": f"{W}x{H}"}
        if q["mode"] == "photo": B["transparent"] = True
        if q["type"] == "krea": B["masks"] = True   # aplats par matériau, pour le contrôle après Krea
        if q.get("scene"): B["proxies"] = q["scene"]
        vcfg = _krea_cfg(cfg, q.get("version")); vcfg["_dir"] = cfg["_dir"]
        refs = [{"image": f["echantillon"], "materiau": n, "role": f.get("role") or n.replace("_", " ").lower()}
                for n, f in _fiches(vcfg, cfg["_dir"]).items() if f.get("echantillon") and (vcfg.get("materials", {}).get(n, {}) or {}).get("krea_ref", True)][:3]
        if q["soleil"] not in ("", "ambiance") and geo:
            B["geo"] = geo; B["sun_time"] = q["soleil"]
            az, el, _ = sun_in_model(geo, q["soleil"])
            if el < 2: B["warning"] = "soleil couché ou très bas à cette heure : lumière de fin de journée"
        else:   # soleil d'ambiance : de 3/4 face par rapport à la caméra, pour faire ressortir la brique
            pr = KREA_AMB.get(q["ambiance"], KREA_AMB["soleil"])[1]
            head = math.degrees(math.atan2(q["target"][0] - q["pos"][0], q["target"][1] - q["pos"][1]))   # cap de la caméra, depuis +y horaire
            B["sun_azimuth"] = round((head + 180 + pr["front"] - 180 + 360) % 360, 1); B["sun_elevation"] = pr["sun_elevation"]
            for k_ in ("sun_strength", "haze"):
                if k_ in pr: B[k_] = pr[k_]
        bj = os.path.join(d, "beauty.json"); json.dump(B, open(bj, "w"), indent=1, ensure_ascii=False)
        glb = vglb.get(q.get("version") or "", a.glb or "sortie/<Projet>.glb")
        base = os.path.join(d, "base.png" if q["mode"] == "photo" else "base.jpg")
        r = {"demande": q, "dossier": d, "beauty": bj,
             "blender": f"python3 plan3d.py blender --glb {glb} --beauty {bj} --render {base} --samples {smp}",
             "image_base": os.path.splitext(base)[0] + "_base" + (".png" if q["mode"] == "photo" else ".jpg"),
             **({"prompt": krea_prompt(q, vcfg, refs), "references": refs,
                 "modele_conseille": "Nano Banana 2 (google/nano-banana-2, ~59 unités ; aperçu du coût avec preflight). Nano Banana Pro (~111) seulement si la fidélité ne suffit pas ; jamais Lite ni Kontext (ils déplacent ou inventent des éléments)",
                 "controle": f"python3 plan3d.py krea-check --krea {os.path.join(d, 'krea.jpg')} --base {os.path.splitext(base)[0]}_base{'.png' if q['mode'] == 'photo' else '.jpg'} --config {a.config or 'config.json'}" + (f" --version '{q['version']}'" if q.get("version") else "") + f" --out {os.path.join(d, 'controle')}"}
                if q["type"] == "krea" else {"krea": "non : rendu Blender seul"}),
             "galerie": [{"kind": "blender", "file": "<image_base>", "cam": q["id"], "camName": q["name"], "version": q.get("version"), "title": q["ambiance"] if q["type"] == "krea" else "rendu"}]
                        + ([{"kind": "krea", "file": os.path.join(d, "krea.jpg"), "cam": q["id"], "camName": q["name"], "version": q.get("version"), "title": q["ambiance"]}] if q["type"] == "krea" else []),
             "renders_entry": {"file": os.path.join(d, "krea.jpg"), "title": q["ambiance"].capitalize(),
                               "cam": {"id": q["id"], "name": q["name"], "pos": q["pos"], "target": q["target"], "lens": q["lens"], "ar": q["ar"],
                                       **({"photo": q["photo"]} if q["photo"] is not None else {})}}}
        if q["mode"] == "photo":
            r["composite"] = f"python3 plan3d.py krea --composite {r['image_base']} --photo <photo d'origine> --out {os.path.join(d, 'incrustation.jpg')}"
        if B.get("warning"): r["attention"] = B["warning"]
        res.append(r)
    json.dump(res, open(os.path.join(a.out, "demandes.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))


# ----------------------------------------------------------------- contrôle et correction d'un rendu Krea (krea-check / krea-fix)
for _k, _v in {"1013": (227, 217, 198), "1015": (230, 210, 181), "3004": (107, 28, 35), "3005": (89, 25, 31), "5010": (13, 79, 139), "6005": (17, 66, 50),
       "6009": (39, 53, 42), "7001": (138, 149, 151), "7004": (150, 153, 146), "7012": (87, 93, 94), "7015": (81, 84, 92), "7016": (56, 62, 66),
       "7021": (46, 50, 52), "7022": (75, 74, 68), "7024": (71, 74, 81), "7030": (146, 142, 133), "7035": (197, 199, 196), "7037": (122, 123, 122),
       "7039": (108, 105, 97), "7040": (157, 161, 165), "8014": (74, 53, 38), "8017": (68, 47, 41), "8019": (61, 54, 53), "9001": (233, 224, 210),
       "9005": (10, 10, 13), "9006": (161, 161, 160), "9007": (135, 133, 129), "9010": (241, 236, 225), "9016": (241, 241, 234), "9011": (28, 30, 32)}.items():   # teintes complémentaires (la table principale est plus haut)
    RAL.setdefault(_k, _v)
KREA_SUN = 1.25   # un échantillon fabricant (éclairage neutre) paraît environ 1,25 fois plus clair au soleil dans un rendu

def _lab(rgb):
    import numpy as np
    c = np.asarray(rgb, float) / 255; c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ M.T / np.array([0.95047, 1.0, 1.08883]); f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)

def _unlab(lab):
    import numpy as np
    L, A, B_ = lab[..., 0], lab[..., 1], lab[..., 2]; fy = (L + 16) / 116; fx = fy + A / 500; fz = fy - B_ / 200
    f = np.stack([fx, fy, fz], -1); xyz = np.where(f > 0.2069, f ** 3, (f - 16 / 116) / 7.787) * np.array([0.95047, 1.0, 1.08883])
    Mi = np.array([[3.2406, -1.5372, -0.4986], [-0.9689, 1.8758, 0.0415], [0.0557, -0.2040, 1.0570]]); c = np.clip(xyz @ Mi.T, 0, 1)
    return np.clip(np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, 12.92 * c) * 255, 0, 255)

def _mat_family(name):
    return re.sub(r"(_var\d+|\.\d{3})$", "", name)

def _krea_cfg(cfg, version):
    """Config de la version demandée (« B — Equitone NU154 » → variants["B"])."""
    if not version: return cfg
    k = str(version).split("—")[0].split(" - ")[0].strip()
    vs = cfg.get("variants", {})
    return deep_merge(cfg, vs[k]) if k in vs else cfg

def _sample_stats(path, fiche=None):
    """Couleur et dispersion d'un échantillon fabricant (médiane RGB, moyenne et écart-type Lab), bords exclus."""
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("RGB"); w, h = im.size; im = im.crop((int(w * .08), int(h * .08), int(w * .92), int(h * .92)))
    im.thumbnail((600, 600)); a = np.asarray(im).reshape(-1, 3).astype(float); lab = _lab(a)
    return {"rgb": [int(round(x)) for x in np.median(a, 0)], "lab_mean": lab.mean(0).tolist(), "lab_std": lab.std(0).tolist()}

def _fiches(cfg, base_dir):
    """Fiches matériaux de la config : fabricant, référence, lien, teinte décrite, échantillon, couleur de référence."""
    out = {}
    for n, m in (cfg.get("materials") or {}).items():
        if not isinstance(m, dict): continue
        f = {k: m[k] for k in ("fabricant", "reference", "url", "teinte", "ral", "role", "type") if m.get(k)}
        ech = m.get("echantillon") or (m.get("texture_file") if m.get("fabricant") or m.get("reference") else None)
        if ech:
            p = ech if os.path.isabs(ech) else os.path.join(base_dir, ech)
            if os.path.exists(p): f["echantillon"] = p; f.update({k: v for k, v in _sample_stats(p).items() if k != "rgb" or not m.get("rgb")})
        if m.get("rgb"): f["rgb"] = list(m["rgb"])
        elif m.get("ral") and str(m["ral"]) in RAL: f["rgb"] = list(RAL[str(m["ral"])])
        elif "rgb" not in f and m.get("color"): f["rgb"] = list(m["color"])[:3]; f["approx"] = True
        if f: out[n] = f
    return out

def _align(base, krea):
    """Recale la base Blender sur l'image Krea (Krea recadre et rééchantillonne : 1264 × 848 pour 1280 × 800).
    Affine par ECC sur les contours, en essayant étirement / largeur / hauteur. Renvoie (matrice 2×3 krea→base, score) :
    à utiliser avec cv2.WARP_INVERSE_MAP pour amener une image de la base dans le repère Krea."""
    import numpy as np, cv2
    Hk, Wk = krea.shape[:2]; Hb, Wb = base.shape[:2]; s = 640 / Wk
    def edges(im, size):
        g = cv2.cvtColor(cv2.resize(im, size, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32)
        g = cv2.GaussianBlur(g, (0, 0), 1.2); e = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
        return cv2.GaussianBlur(e / (e.max() + 1e-6), (0, 0), 2.0)
    sk = (int(Wk * s), int(Hk * s)); ek = edges(krea, sk); eb = edges(base, (int(Wb * s), int(Hb * s)))
    best = (None, -1)
    for kind in ("stretch", "width", "height"):
        if kind == "stretch": M0 = np.array([[Wb / Wk, 0, 0], [0, Hb / Hk, 0]], np.float32)
        else:   # krea → base : même échelle sur les deux axes, centré
            k = Wb / Wk if kind == "width" else Hb / Hk
            M0 = np.array([[k, 0, (Wb - Wk * k) / 2], [0, k, (Hb - Hk * k) / 2]], np.float32)
        M = M0.copy(); M[:, 2] *= s   # même rapport dans l'espace réduit (les deux images réduites du même facteur)
        try:
            cc, M = cv2.findTransformECC(ek, eb, M, cv2.MOTION_AFFINE, (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-5), None, 5)
        except cv2.error: continue
        if cc > best[1]: M2 = M.copy(); M2[:, 2] /= s; best = (M2, float(cc))
    if best[0] is None: return np.array([[Wb / Wk, 0, 0], [0, Hb / Hk, 0]], np.float32), 0.0
    return best

def _zones(masks_png, masks_json, M, size):
    """Masques par famille de matériau, dans le repère de l'image Krea. Les joints rejoignent le mur qui les entoure."""
    import numpy as np, cv2
    from PIL import Image
    mk = np.asarray(Image.open(masks_png).convert("RGB")).astype(int); pal = json.load(open(masks_json))["materials"]
    fam = {}
    for n, c in pal.items():
        m = (np.abs(mk - np.array(c)).sum(2) < 6)
        if m.sum() < 30: continue
        fam.setdefault(_mat_family(n), np.zeros(m.shape, bool)).__ior__(m)
    joints = [k for k in fam if re.match(r"(?i)joint", k)]
    for j in joints:   # chaque pixel de joint va au mur voisin le plus présent
        jm = fam.pop(j); walls = {k: v for k, v in fam.items() if v.sum() > 200}
        if not walls: fam[j] = jm; continue
        dil = {k: cv2.dilate(v.astype(np.uint8), np.ones((9, 9), np.uint8)) for k, v in walls.items()}
        ks = list(dil); st = np.stack([dil[k] for k in ks]); arg = st.argmax(0); has = st.max(0) > 0
        for i, k in enumerate(ks): fam[k] |= jm & has & (arg == i)
    W, H = size; out = {}
    for k, m in fam.items():
        w = cv2.warpAffine(m.astype(np.uint8) * 255, M, (W, H), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP)
        out[k] = w > 127
    return out

def _lit_median(img, m):
    import numpy as np
    px = img[m]
    if len(px) < 50: return None
    L = px.mean(1); sel = px[L >= np.percentile(L, 50)]   # partie éclairée : le soleil, pas les ombres
    return np.median(sel, 0)

def cmd_krea_check(a):
    """Contrôle d'un rendu Krea : recalage sur la base Blender, couleur mesurée de chaque matériau comparée à sa fiche
    (échantillon fabricant, RAL) ou, à défaut, à la base Blender (dérive du voisinage, des toits…), planche de contrôle."""
    import numpy as np, cv2
    from PIL import Image, ImageDraw, ImageFont
    cfg = _krea_cfg(json.load(open(a.config)) if a.config else {}, a.version); bdir = os.path.dirname(os.path.abspath(a.config)) if a.config else "."
    krea = np.asarray(Image.open(a.krea).convert("RGB")); base = np.asarray(Image.open(a.base).convert("RGB"))
    root = os.path.splitext(a.base)[0]; mpng = a.masks or root + "_masks.png"; mjson = os.path.splitext(mpng)[0] + ".json"
    if not os.path.exists(mpng): sys.exit(f"masques introuvables : {mpng} (relance la commande Blender de la demande : elle les produit)")
    M, score = _align(base, krea); Hk, Wk = krea.shape[:2]
    zones = _zones(mpng, mjson, M, (Wk, Hk)); fiches = _fiches(cfg, bdir)
    base_w = cv2.warpAffine(base, M, (Wk, Hk), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    lim = {"ok": a.seuil, "attention": a.seuil * 2}
    rows = []; ignore = set((cfg.get("krea", {}) or {}).get("controle_ignore", [])) | {"Vitrage", "Pelouse", "Ciel"}
    for k, m in sorted(zones.items(), key=lambda kv: -kv[1].sum()):
        area = m.sum() / m.size
        if area < 0.002 or k in ignore: continue
        er = cv2.erode(m.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        mes = _lit_median(krea, er if er.sum() > 80 else m)
        if mes is None: continue
        f = fiches.get(k, {})
        if f.get("rgb") and not f.get("approx"):
            ref = np.clip(np.array(f["rgb"], float) * (1.0 if f.get("ral") else KREA_SUN), 0, 255); src = "fiche" if not f.get("ral") else "RAL " + str(f["ral"])
        else:
            ref = _lit_median(base_w, er if er.sum() > 80 else m); src = "base Blender"
            if ref is None: continue
        l1, l2 = _lab(mes), _lab(ref)
        dE = float(np.sqrt(((l1[0] - l2[0]) * 0.5) ** 2 + (l1[1] - l2[1]) ** 2 + (l1[2] - l2[2]) ** 2))   # clarté pondérée 0,5 : l'exposition de Krea varie
        tol = 1.6 if src == "base Blender" else 1.0   # sans fiche : tolérance plus large (Blender n'est pas la réalité)
        etat = "ok" if dE <= lim["ok"] * tol else "attention" if dE <= lim["attention"] * tol else "faux"
        rows.append({"materiau": k, "nom": " ".join(x for x in (f.get("fabricant"), f.get("reference")) if x) or k, "reference": src,
                     "attendu": [int(x) for x in ref], "mesure": [int(x) for x in mes], "ecart": round(dE, 1), "etat": etat,
                     "surface_pct": round(100 * area, 1), **({"url": f["url"]} if f.get("url") else {})})
    geo = "ok" if score >= 0.55 else "attention" if score >= 0.35 else "faux"
    visuel = (cfg.get("krea", {}) or {}).get("controle_visuel") or [
        "baies : nombre, position, partitions identiques à la base", "portes : vantail plein ou vitré, poignées / tirants comme la référence",
        "vitrages restés transparents", "muret, clôture, boîtes aux lettres présents et du bon matériau",
        "toits et façades des voisins : mêmes teintes que la base", "rien d'ajouté ni de supprimé (lucarnes, cheminées, fenêtres)", "cadrage : pas de recadrage gênant"]
    res = {"krea": a.krea, "base": a.base, "version": a.version, "alignement": {"score": round(score, 3), "etat": geo, "matrice": np.round(M, 4).tolist()},
           "materiaux": rows, "a_verifier_visuellement": visuel,
           "resume": ("✅" if all(r["etat"] == "ok" for r in rows) and geo == "ok" else "⚠️") + " " +
                     ", ".join(f"{r['materiau']} {'✅' if r['etat'] == 'ok' else '⚠️' if r['etat'] == 'attention' else '❌'}" for r in rows[:8])}
    os.makedirs(a.out, exist_ok=True); json.dump(res, open(os.path.join(a.out, "controle.json"), "w"), indent=1, ensure_ascii=False)
    # planche : base recalée | Krea avec contours des écarts | pastilles attendu / mesuré
    sc_ = 900 / Wk; tw, th = 900, int(Hk * sc_)
    kimg = Image.fromarray(krea).resize((tw, th)); bimg = Image.fromarray(base_w).resize((tw, th)); dr = ImageDraw.Draw(kimg)
    for r in rows:
        if r["etat"] == "ok": continue
        m = cv2.resize(zones[r["materiau"]].astype(np.uint8), (tw, th), interpolation=cv2.INTER_NEAREST)
        cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cs:
            if len(c) > 2: dr.line([tuple(p[0]) for p in c] + [tuple(c[0][0])], fill=(255, 60, 40) if r["etat"] == "faux" else (255, 190, 0), width=3)
    try: fnt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15); fb = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 16)
    except Exception: fnt = fb = ImageFont.load_default()
    rh = 34; pl = Image.new("RGB", (tw * 2 + 30, th + 60 + rh * max(1, len(rows)) + 20), (246, 244, 240)); d = ImageDraw.Draw(pl)
    pl.paste(bimg, (10, 40)); pl.paste(kimg, (tw + 20, 40))
    d.text((12, 12), "Base Blender (recalée)", font=fb, fill=(30, 30, 30)); d.text((tw + 22, 12), f"Krea — recalage {score:.2f} ({geo})", font=fb, fill=(30, 30, 30))
    y = th + 56
    for r in rows:
        ic = {"ok": (60, 140, 70), "attention": (220, 150, 0), "faux": (210, 50, 40)}[r["etat"]]
        d.rectangle((12, y + 4, 40, y + 28), fill=tuple(r["attendu"])); d.rectangle((44, y + 4, 72, y + 28), fill=tuple(r["mesure"]))
        d.ellipse((82, y + 8, 98, y + 24), fill=ic)
        d.text((108, y + 7), f"{r['materiau']}  ·  {r['nom'] if r['nom'] != r['materiau'] else ''}  attendu ({r['reference']}) / mesuré — écart {r['ecart']}", font=fnt, fill=(30, 30, 30))
        y += rh
    pl.save(os.path.join(a.out, "controle.jpg"), quality=88)
    res["planche"] = os.path.join(a.out, "controle.jpg"); print(json.dumps(res, indent=1, ensure_ascii=False))

def _bandeau(img, txt):
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(img); W, H = img.size
    try: f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", max(13, W // 70))
    except Exception: f = ImageFont.load_default()
    bb = d.textbbox((0, 0), txt, font=f); h = bb[3] - bb[1] + 14
    ov = img.crop((0, H - h, W, H)).point(lambda v: int(v * 0.35)); img.paste(ov, (0, H - h)); d.text((12, H - h + 6), txt, font=f, fill=(255, 255, 255))
    return img

def cmd_krea_fix(a):
    """Correction locale d'un rendu Krea, sans repasser par Krea : teinte de chaque matériau en écart ramenée à sa fiche
    (transfert de couleur Lab qui garde le relief, les joints et l'ombre de l'image Krea), menuiseries recolorées en RAL,
    bandeau d'étiquette. S'appuie sur le controle.json de krea-check (recalage et zones)."""
    import numpy as np, cv2
    from PIL import Image
    ctl = json.load(open(os.path.join(a.controle, "controle.json") if os.path.isdir(a.controle) else a.controle))
    cfg = _krea_cfg(json.load(open(a.config)) if a.config else {}, ctl.get("version")); bdir = os.path.dirname(os.path.abspath(a.config)) if a.config else "."
    krea = np.asarray(Image.open(ctl["krea"]).convert("RGB")).astype(float); Hk, Wk = krea.shape[:2]
    root = os.path.splitext(ctl["base"])[0]; mpng = root + "_masks.png"; M = np.array(ctl["alignement"]["matrice"], np.float32)
    zones = _zones(mpng, os.path.splitext(mpng)[0] + ".json", M, (Wk, Hk)); fiches = _fiches(cfg, bdir)
    todo = [x.strip() for x in a.materiaux.split(",")] if a.materiaux else [r["materiau"] for r in ctl["materiaux"] if r["etat"] != "ok" and r["reference"] != "base Blender"]
    out = krea.copy(); faits = []
    def soft(m, er=2):
        m = cv2.erode(m.astype(np.uint8) * 255, np.ones((er * 2 + 1,) * 2, np.uint8)) if er else m.astype(np.uint8) * 255
        return (cv2.GaussianBlur(m, (0, 0), 1.0).astype(float) / 255)[..., None]
    for k in todo:
        if k not in zones: continue
        f = fiches.get(k, {}); m = zones[k]; row = next((r for r in ctl["materiaux"] if r["materiau"] == k), None)
        if f.get("rgb") and not f.get("approx"): tgt = np.clip(np.array(f["rgb"], float) * (1.0 if f.get("ral") else KREA_SUN), 0, 255)
        elif row: tgt = np.array(row["attendu"], float); f = {}   # sans fiche : on revient à la couleur de la base Blender (toit voisin, muret…)
        else: continue
        lab = _lab(out[m]); tl = _lab(tgt)
        lit = lab[:, 0] >= np.percentile(lab[:, 0], 50); mu = lab[lit].mean(0); sd = lab.std(0) + 1e-3
        ts = np.array(f.get("lab_std") or [sd[0], min(sd[1], 4), min(sd[2], 4)])
        new = lab.copy()
        new[:, 0] = lab[:, 0] + (tl[0] - mu[0])                                  # clarté : décalage seul, garde ombres et joints
        for c in (1, 2): new[:, c] = tl[c] + (lab[:, c] - mu[c]) * min(1.5, ts[c] / sd[c])   # teinte : moyenne et nuances de l'échantillon
        full = out.copy(); full[m] = _unlab(new); w = soft(m, 1 if f.get("ral") else 2)
        out = out * (1 - w) + full * w; faits.append({"materiau": k, "vers": [int(x) for x in tgt]})
    if a.ral:   # variantes de teinte des menuiseries sur la même image Krea (une image Krea par parement suffit)
        fam = [x.strip() for x in (a.menuiseries or "Menuiseries,Chassis").split(",")]
        m = np.zeros((Hk, Wk), bool)
        for k in fam:
            if k in zones: m |= zones[k]
        c = np.array(RAL.get(str(a.ral)) or sys.exit(f"RAL inconnu : {a.ral} (connus : {', '.join(sorted(RAL))})"), float)
        px = out[m]; L = px.mean(1, keepdims=True); Lr = np.median(L[L[:, 0] >= np.percentile(L, 50)])
        ref = np.array(RAL.get(str(a.ral_rendu or "7039")), float).mean() if a.ral_rendu else Lr
        full = out.copy(); full[m] = np.clip(c * (L / max(ref, 1)), 0, 255); w = soft(m, 1)
        out = out * (1 - w) + full * w; faits.append({"menuiseries": f"RAL {a.ral}"})
    img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    if a.bandeau: img = _bandeau(img, a.bandeau)
    img.save(a.out, quality=92)
    side = Image.new("RGB", (Wk * 2 + 10, Hk), (255, 255, 255)); side.paste(Image.fromarray(krea.astype(np.uint8)), (0, 0)); side.paste(img, (Wk + 10, 0))
    side.thumbnail((1800, 900)); sp_ = os.path.splitext(a.out)[0] + "_avant_apres.jpg"; side.save(sp_, quality=85)
    print(json.dumps({"image": a.out, "avant_apres": sp_, "corrections": faits}, indent=1, ensure_ascii=False))

# ----------------------------------------------------------------- calage d'une caméra sur une photo (fait par Claude)
def _cal_axes(yaw, pit):
    import numpy as np
    f = np.array([math.sin(yaw) * math.cos(pit), math.cos(yaw) * math.cos(pit), math.sin(pit)])   # repère maquette, Z haut, yaw depuis +y horaire
    r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r); u = np.cross(r, f)
    return f, r, u

def cal_project(cam, pts, W, H):
    """Projette des points maquette (Z haut) dans une image W×H : caméra {pos, target, lens} sans roulis, capteur 36 mm en largeur."""
    import numpy as np
    pos = np.array(cam["pos"], float); d = np.array(cam["target"], float) - pos; d /= np.linalg.norm(d)
    yaw = math.atan2(d[0], d[1]); pit = math.asin(max(-1, min(1, d[2]))); f, r, u = _cal_axes(yaw, pit); th = 18 / cam["lens"]; ar = W / H
    out = []
    for P in pts:
        v = np.array(P, float) - pos; z = v @ f
        out.append(None if z < 0.05 else ((0.5 + 0.5 * (v @ r) / z / th) * W, (0.5 - 0.5 * (v @ u) / z / (th / ar)) * H))
    return out

def _cal_mesh(glb):
    import trimesh, numpy as np
    sc = trimesh.load(glb, force="scene"); parts = {}
    for name, g in sc.geometry.items():
        try: T = sc.graph.get(name)[0] if name in sc.graph.nodes else np.eye(4)
        except Exception: T = np.eye(4)
        nodes = [n for n in sc.graph.nodes_geometry if sc.graph[n][1] == name]
        for n in nodes or [None]:
            T = sc.graph[n][0] if n else np.eye(4); m = g.copy(); m.apply_transform(T)
            m.vertices = np.column_stack([m.vertices[:, 0], -m.vertices[:, 2], m.vertices[:, 1]])   # glTF (Y haut) → maquette (Z haut)
            mat = getattr(getattr(m.visual, "material", None), "name", None) or name
            parts.setdefault((n or name), (m, str(mat)))
    return parts

def cal_reperes(glb):
    """Points de repère faciles à reconnaître sur une photo : angles des murs (bas et haut), faîte, coins des baies."""
    import numpy as np, trimesh
    from shapely.geometry import Polygon, MultiPolygon
    from shapely.ops import unary_union
    parts = _cal_mesh(glb); reps = []
    bld = [(k, m, mat) for k, (m, mat) in parts.items() if not str(k).startswith("Abords") and not mat.startswith(("Pelouse", "Voirie", "Paves", "Gravier"))]
    walls = [m for k, m, mat in bld if re.match(r"(Brique|Crepi|Murs|Enduit|Bardage|Pierre)", mat) and not mat.startswith("Enduit_interieur")]
    roofs = [m for k, m, mat in bld if re.match(r"(Toiture|Toit_plat|Rives|Couvre_mur)", mat)]
    if walls:
        W_ = trimesh.util.concatenate(walls); z0 = float(W_.vertices[:, 2].min())
        polys = []
        for t in W_.triangles:
            pg = Polygon(t[:, :2])
            if pg.area > 1e-4: polys.append(pg.buffer(0.01))
        fp = unary_union(polys).buffer(0.05).buffer(-0.05).simplify(0.06)
        geoms = list(fp.geoms) if isinstance(fp, MultiPolygon) else [fp]
        big = max(geoms, key=lambda g: g.area)
        V = W_.vertices
        for (x, y) in list(big.exterior.coords)[:-1]:
            near = V[np.hypot(V[:, 0] - x, V[:, 1] - y) < 0.35]
            ztop = float(near[:, 2].max()) if len(near) else z0 + 2.6
            reps.append({"label": "angle de mur, au sol", "xyz": [round(x, 3), round(y, 3), round(z0, 3)]})
            reps.append({"label": "angle de mur, en haut", "xyz": [round(x, 3), round(y, 3), round(ztop, 3)]})
    if roofs:
        R = trimesh.util.concatenate(roofs).vertices; zt = R[:, 2].max(); top = R[R[:, 2] > zt - 0.08]
        if len(top):
            dv = top[:, :2] - top[:, :2].mean(0); ax = np.linalg.svd(dv, full_matrices=False)[2][0]; t = dv @ ax
            for i in (int(t.argmin()), int(t.argmax())): reps.append({"label": "bout du faîte", "xyz": [round(float(c), 3) for c in top[i]]})
    for k, m, mat in bld:
        if not re.match(r"(Menuiseries|Chassis|Portes)", mat): continue
        for comp in m.split(only_watertight=False):
            b = comp.bounds; ext = b[1] - b[0]
            if ext[2] < 0.4 or max(ext[0], ext[1]) < 0.4: continue
            hz = 0 if ext[0] >= ext[1] else 1; dep = 1 - hz   # axe horizontal de la baie, axe de profondeur
            out_ = b[0][dep] if abs(b[0][dep]) > abs(b[1][dep]) else b[1][dep]
            for zlab, z in (("bas", b[0][2]), ("haut", b[1][2])):
                for slab, hv in (("gauche", b[0][hz]), ("droit", b[1][hz])):
                    P = [0, 0, z]; P[hz] = hv; P[dep] = out_
                    reps.append({"label": f"coin {zlab} {slab} d'une baie", "xyz": [round(float(c), 3) for c in P]})
    uniq = []
    for r_ in reps:
        if all(math.dist(r_["xyz"], q["xyz"]) > 0.12 for q in uniq): uniq.append(r_)
    for i, r_ in enumerate(uniq): r_["id"] = i + 1
    return uniq

def _cal_visible(glb, cam, pts):
    import numpy as np, trimesh
    parts = _cal_mesh(glb); M_ = trimesh.util.concatenate([m for k, (m, mat) in parts.items() if not mat.startswith("Vitrage")])
    pos = np.array(cam["pos"], float); vis = []
    for P in pts:
        d = np.array(P, float) - pos; L = np.linalg.norm(d); d /= L
        try: locs, _, _ = M_.ray.intersects_location([pos], [d]); hit = min((np.linalg.norm(l - pos) for l in locs), default=1e9)
        except Exception: hit = 1e9
        vis.append(hit > L - 0.25)
    return vis

def _blender_view(glb, cam, W, H, out, transparent=False, samples=12):
    bj = out + ".json"; json.dump({"cameras": [dict(cam, name="v", exact=True)], "size": f"{W}x{H}", "transparent": transparent,
                                   "sun_azimuth": 150, "sun_elevation": 40}, open(bj, "w"))
    subprocess.run([sys.executable, os.path.abspath(__file__), "blender", "--glb", glb, "--beauty", bj, "--render", out, "--samples", str(samples)],
                   capture_output=True, text=True)
    root, ext = os.path.splitext(out); res = f"{root}_v{'.png' if transparent else ext}"
    return res if os.path.exists(res) else None

def cmd_calage(a):
    """Calage d'une caméra sur une photo, fait par Claude :
    grille   → la photo avec une grille en pixels, pour relever les coordonnées des points ;
    reperes  → points de repère numérotés de la maquette, dessinés sur des vues (ou sur la vue d'une caméra approchée) ;
    resoudre → position, cap, inclinaison et focale depuis des paires repère ↔ pixel, puis superposition à valider."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import numpy as np
    os.makedirs(a.out, exist_ok=True)
    try: font = ImageFont.truetype("DejaVuSans-Bold.ttf", 15); fs = ImageFont.truetype("DejaVuSans.ttf", 13)
    except Exception: font = fs = ImageFont.load_default()
    if a.mode == "grille":
        im = ImageOps.exif_transpose(Image.open(a.photo)).convert("RGB"); W, H = im.size; k = 1600 / max(W, H); im = im.resize((int(W * k), int(H * k)))
        d = ImageDraw.Draw(im); step = 50 if max(W, H) <= 1200 else 100 if max(W, H) <= 2600 else 200
        for x in range(0, W, step):
            X = x * k; major = x % (step * 2) == 0; d.line([(X, 0), (X, im.height)], fill=(255, 255, 0) if major else (255, 255, 255), width=1)
            if major: d.text((X + 2, 2), str(x), fill=(255, 255, 0), font=fs, stroke_width=2, stroke_fill=(0, 0, 0))
        for y in range(0, H, step):
            Y = y * k; major = y % (step * 2) == 0; d.line([(0, Y), (im.width, Y)], fill=(255, 255, 0) if major else (255, 255, 255), width=1)
            if major: d.text((2, Y + 2), str(y), fill=(255, 255, 0), font=fs, stroke_width=2, stroke_fill=(0, 0, 0))
        out = os.path.join(a.out, "photo_grille.jpg"); im.save(out, quality=90)
        print(json.dumps({"grille": out, "taille_photo": [W, H], "pas_px": step, "note": "coordonnées en pixels de la photo d'origine, origine en haut à gauche"})); return
    if a.mode == "reperes":
        reps = cal_reperes(a.glb); json.dump(reps, open(os.path.join(a.out, "reperes.json"), "w"), indent=1, ensure_ascii=False)
        P = np.array([r_["xyz"] for r_ in reps]); c = (P.min(0) + P.max(0)) / 2; sz = float(np.linalg.norm(P.max(0) - P.min(0)))
        if a.cam:
            v = [float(x) for x in a.cam.split(",")]; cams = [{"pos": v[0:3], "target": v[3:6], "lens": v[6] if len(v) > 6 else 28}]
        else:
            cams = [{"pos": [c[0] + sx * sz * 0.9, c[1] + sy * sz * 0.9, 1.6], "target": [c[0], c[1], 2.0], "lens": 28} for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        W, H = (int(x) for x in a.size.split("x")); files = []
        for i, cm in enumerate(cams):
            img = _blender_view(a.glb, cm, W, H, os.path.join(a.out, f"vue{i + 1}.jpg"))
            im = Image.open(img).convert("RGB") if img else Image.new("RGB", (W, H), (200, 210, 220)); d = ImageDraw.Draw(im)
            pr = cal_project(cm, P, W, H); vis = _cal_visible(a.glb, cm, P)
            for r_, q, ok in zip(reps, pr, vis):
                if not q or not ok or not (0 <= q[0] < W and 0 <= q[1] < H): continue
                d.ellipse([q[0] - 4, q[1] - 4, q[0] + 4, q[1] + 4], fill=(47, 111, 214), outline=(255, 255, 255))
                d.text((q[0] + 6, q[1] - 16), str(r_["id"]), fill=(255, 255, 255), font=font, stroke_width=3, stroke_fill=(20, 40, 90))
            f_ = os.path.join(a.out, f"reperes_vue{i + 1}.jpg"); im.save(f_, quality=90); files.append({"image": f_, "camera": cm})
        print(json.dumps({"reperes": os.path.join(a.out, "reperes.json"), "nombre": len(reps), "vues": files}, ensure_ascii=False)); return
    # resoudre
    from scipy.optimize import least_squares
    im0 = Image.open(a.photo); f35 = None
    try: f35 = float(im0.getexif().get_ifd(0x8769).get(41989) or 0) or None
    except Exception: pass
    photo = ImageOps.exif_transpose(im0).convert("RGB"); W, H = photo.size; ar = W / H
    lens_ex = a.lens or (f35 * 36 / (43.27 * ar / math.sqrt(1 + ar * ar)) if f35 else None)
    reps = {r_["id"]: r_ for r_ in json.load(open(a.reperes))} if a.reperes and os.path.exists(a.reperes) else {}
    pairs = json.load(open(a.paires)); Pm, Px = [], []
    for q in pairs:
        xyz = q.get("xyz") or reps[int(q["id"])]["xyz"]; Pm.append(xyz); Px.append(q["px"])
    Pm = np.array(Pm, float); Px = np.array(Px, float)
    if len(Pm) < 4: sys.exit("il faut au moins 4 paires")
    cen = Pm.mean(0); cov = np.cov((Pm - cen).T); ev = np.sort(np.linalg.eigvalsh(cov)); flat = ev[0] < ev[2] * 0.004
    prior_l = lens_ex or 28.0; wp = (0.2 if flat else 0.08) if lens_ex else (0.05 if flat else 0.004)
    def res(x):
        px_, py_, pz_, yaw, pit, ll = x; f, r, u = _cal_axes(yaw, pit); th = 18 / math.exp(ll); out = []
        for P, q in zip(Pm, Px):
            v = P - np.array([px_, py_, pz_]); z = v @ f
            if z < 0.1: out += [3.0, 3.0]; continue
            out += [((0.5 + 0.5 * (v @ r) / z / th) * W - q[0]) / H, ((0.5 - 0.5 * (v @ u) / z / (th / ar)) * H - q[1]) / H]
        return np.array(out + [(ll - math.log(prior_l)) * wp])
    sz = float(np.linalg.norm(Pm.max(0) - Pm.min(0))) or 10.0; z0 = float(Pm[:, 2].min()); best = None
    for k in range(16):
        for R in (sz * 0.8, sz * 1.4, sz * 2.2):
            ang = k / 16 * 2 * math.pi; pos = np.array([cen[0] + R * math.sin(ang), cen[1] - R * math.cos(ang), z0 + 1.6]); d = cen - pos; d /= np.linalg.norm(d)
            x0 = [*pos, math.atan2(d[0], d[1]), math.asin(d[2]), math.log(prior_l)]
            try: s_ = least_squares(res, x0, loss="soft_l1", f_scale=0.01, bounds=([-1e4, -1e4, -1e4, -1e3, -1.3, math.log(8)], [1e4, 1e4, 1e4, 1e3, 1.3, math.log(200)]))
            except Exception: continue
            if best is None or s_.cost < best.cost: best = s_
    px_, py_, pz_, yaw, pit, ll = best.x; f, r, u = _cal_axes(yaw, pit); pos = np.array([px_, py_, pz_])
    cam = {"name": a.name, "pos": [round(float(v), 3) for v in pos], "target": [round(float(v), 3) for v in pos + f * max(3.0, float(np.linalg.norm(cen - pos)))],
           "lens": round(math.exp(ll), 2), "ar": round(ar, 4)}
    if a.photo_index is not None: cam["photo"] = a.photo_index
    pr = cal_project(cam, Pm, W, H); err = [math.dist(p, q) if p else 1e9 for p, q in zip(pr, Px)]; rms = math.sqrt(sum(e * e for e in err) / len(err))
    json.dump(cam, open(os.path.join(a.out, "camera.json"), "w"), indent=1)
    # superposition : photo + maquette à moitié transparente + paires (photo en orange, maquette recalculée en bleu)
    lay = _blender_view(a.glb, cam, min(W, 1600), int(round(min(W, 1600) / ar)), os.path.join(a.out, "maquette.png"), transparent=True)
    ph = photo.resize((min(W, 1600), int(round(min(W, 1600) / ar)))); k = ph.width / W
    if lay:
        L = Image.open(lay).convert("RGBA").resize(ph.size); A = L.split()[3].point(lambda v: int(v * 0.55)); L.putalpha(A); ph.paste(L, (0, 0), L)
    d = ImageDraw.Draw(ph)
    for i, (p, q, e) in enumerate(zip(pr, Px, err)):
        qx, qy = q[0] * k, q[1] * k
        d.rectangle([qx - 5, qy - 5, qx + 5, qy + 5], outline=(232, 137, 26), width=3)
        if p: px2, py2 = p[0] * k, p[1] * k; d.line([(qx, qy), (px2, py2)], fill=(255, 60, 60), width=2); d.ellipse([px2 - 4, py2 - 4, px2 + 4, py2 + 4], fill=(47, 111, 214))
        d.text((qx + 7, qy - 18), str(pairs[i].get("id", i + 1)), fill=(255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 0, 0))
    ov = os.path.join(a.out, "superposition.jpg"); ph.save(ov, quality=90)
    g = float(z0)
    print(json.dumps({"camera": cam, "fichier_camera": os.path.join(a.out, "camera.json"), "superposition": ov, "ecart_moyen_px": round(rms, 1),
                      "ecart_par_point_px": {str(pairs[i].get("id", i + 1)): round(e, 1) for i, e in enumerate(err)},
                      "focale_exif": round(lens_ex, 1) if lens_ex else None, "points_sur_un_plan": bool(flat),
                      "hauteur_camera_m": round(float(pz_) - g, 2)}, ensure_ascii=False, indent=1))


# ----------------------------------------------------------------- planche de présentation PDF
def cmd_planche(a):
    """Planche PDF (A3 ou A4) : 1 à 6 images avec légendes, bandeau titre et cartouche (config.json → "cartouche": {client, auteur, logo})."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    from datetime import date
    cfg = json.load(open(a.config)) if a.config and os.path.exists(a.config) else {}
    ct = cfg.get("cartouche", {})
    W, H = {"A3": (2480, 1754), "A4": (1754, 1240), "A4P": (1240, 1754)}[a.format]
    k = W / 2480 if a.format != "A4P" else 1754 / 2480
    def F(sz, bold=False):
        try: return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", max(10, int(sz * k)))
        except Exception: return ImageFont.load_default()
    pg = Image.new("RGB", (W, H), (255, 255, 255)); d = ImageDraw.Draw(pg); M = int(70 * k)
    titre = a.titre or cfg.get("name", "Projet"); d.text((M, M), titre, fill=(27, 33, 39), font=F(64, True))
    sous = a.sous_titre or "Vues 3D de présentation"; d.text((M, M + int(84 * k)), sous, fill=(110, 110, 110), font=F(30))
    if ct.get("logo") and os.path.exists(ct["logo"]):
        lg = Image.open(ct["logo"]).convert("RGBA"); lg.thumbnail((int(360 * k), int(120 * k))); pg.paste(lg, (W - M - lg.width, M), lg)
    top = M + int(150 * k); d.line([(M, top - int(20 * k)), (W - M, top - int(20 * k))], fill=(200, 200, 200), width=max(1, int(3 * k)))
    cart_h = int(170 * k); bottom = H - M - cart_h - int(30 * k)
    imgs = [ImageOps.exif_transpose(Image.open(f)).convert("RGB") for f in a.images]; leg = (a.legendes or []) + [""] * len(imgs)
    n = len(imgs); g = int(28 * k); cap = int(46 * k); X0, X1, Y0, Y1 = M, W - M, top, bottom
    if n == 1: cells = [(X0, Y0, X1, Y1)]
    elif n == 2: w = (X1 - X0 - g) // 2; cells = [(X0, Y0, X0 + w, Y1), (X0 + w + g, Y0, X1, Y1)]
    elif n == 3: w = int((X1 - X0 - g) * 0.62); h2 = (Y1 - Y0 - g) // 2; cells = [(X0, Y0, X0 + w, Y1), (X0 + w + g, Y0, X1, Y0 + h2), (X0 + w + g, Y0 + h2 + g, X1, Y1)]
    elif n == 4: w = (X1 - X0 - g) // 2; h2 = (Y1 - Y0 - g) // 2; cells = [(X0 + i % 2 * (w + g), Y0 + i // 2 * (h2 + g), X0 + i % 2 * (w + g) + w, Y0 + i // 2 * (h2 + g) + h2) for i in range(4)]
    else: w = (X1 - X0 - 2 * g) // 3; h2 = (Y1 - Y0 - g) // 2; cells = [(X0 + i % 3 * (w + g), Y0 + i // 3 * (h2 + g), X0 + i % 3 * (w + g) + w, Y0 + i // 3 * (h2 + g) + h2) for i in range(n)]
    for im, (x0, y0, x1, y1), lg_ in zip(imgs, cells, leg):
        bw, bh = x1 - x0, y1 - y0 - (cap if lg_ else 0); r = min(bw / im.width, bh / im.height); im2 = im.resize((int(im.width * r), int(im.height * r)), Image.LANCZOS)
        px = x0 + (bw - im2.width) // 2; pg.paste(im2, (px, y0))
        if lg_: d.text((px, y0 + im2.height + int(10 * k)), lg_, fill=(60, 60, 60), font=F(24))
    cx0 = W - M - int(900 * k); cy0 = H - M - cart_h; d.rectangle([cx0, cy0, W - M, H - M], outline=(27, 33, 39), width=max(1, int(3 * k)))
    rows = [("Projet", titre), ("Client", ct.get("client", "")), ("Date", a.date or date.today().strftime("%d/%m/%Y")), ("Auteur", ct.get("auteur", ""))]
    rh = cart_h // 4
    for i, (lab, val) in enumerate(rows):
        yy = cy0 + i * rh
        if i: d.line([(cx0, yy), (W - M, yy)], fill=(180, 180, 180), width=1)
        d.text((cx0 + int(18 * k), yy + int(10 * k)), lab, fill=(120, 120, 120), font=F(20)); d.text((cx0 + int(190 * k), yy + int(8 * k)), str(val), fill=(27, 33, 39), font=F(24, True))
    d.text((M, H - M - int(30 * k)), "Images de présentation non contractuelles.", fill=(140, 140, 140), font=F(20))
    pg.save(a.out, "PDF", resolution=150); th = os.path.splitext(a.out)[0] + "_vignette.jpg"; t_ = pg.copy(); t_.thumbnail((640, 640)); t_.save(th, quality=85)
    print(json.dumps({"planche": a.out, "vignette": th, "format": a.format, "images": n}, ensure_ascii=False))

# ----------------------------------------------------------------- sauvegarde du projet
def project_files(cfg_path):
    """Fichiers qui suffisent à refaire tout le projet : config, plans sources, textures, photos, questions, caméras.
    Les sorties (GLB, FBX, rendus) n'y sont pas : elles se recalculent."""
    base = os.path.dirname(os.path.abspath(cfg_path)); cfg = json.load(open(cfg_path)); out = {os.path.basename(cfg_path)}
    def add(p_):
        if p_ and isinstance(p_, str) and not os.path.isabs(p_) and os.path.exists(os.path.join(base, p_)): out.add(p_)
    add(cfg.get("source"))
    for lv in cfg.get("levels", []): add(lv.get("source"))
    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("texture_file", "file", "source", "photo") and isinstance(v, str): add(v)
                else: walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(cfg)
    for extra in ("questions.json", "photos.json", "cameras_rendu.json", "fiche.md", "materiaux_client.md"):
        add(extra)
    if os.path.exists(os.path.join(base, "photos.json")):
        for ph in json.load(open(os.path.join(base, "photos.json"))): add(ph.get("file"))
    for d in ("photos", "textures_client"):
        if os.path.isdir(os.path.join(base, d)):
            for f in os.listdir(os.path.join(base, d)): out.add(os.path.join(d, f))
    return base, sorted(out)

def cmd_pack(a):
    """Paquet de sauvegarde : zip des fichiers du projet, en morceaux base64 de 3 Mo (texte), à déposer comme assets
    de l'artifact du projet ; read_asset les relit dans une autre conversation (4 Mo au plus par lecture)."""
    import zipfile, io, base64, hashlib, time
    base, files = project_files(a.config)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in files: z.write(os.path.join(base, f), f)
        z.writestr("_sauvegarde.json", json.dumps({"date": time.strftime("%Y-%m-%d %H:%M"), "fichiers": files, "config": os.path.basename(a.config)}, ensure_ascii=False, indent=1))
    raw = buf.getvalue()
    if a.zip:   # un seul zip daté, à déposer dans le dossier Drive du projet (docs/versions-sauvegarde.md)
        os.makedirs(a.out, exist_ok=True); nom = f"sauvegarde_{time.strftime('%Y-%m-%d_%Hh%M')}.zip"; fz = os.path.join(a.out, nom)
        open(fz, "wb").write(raw)
        print(json.dumps({"zip": os.path.abspath(fz), "nom": nom, "sha256": hashlib.sha256(raw).hexdigest(), "zip_mo": round(len(raw) / 1e6, 2), "fichiers": len(files)}, ensure_ascii=False)); return
    b64 = base64.b64encode(raw).decode(); n = 3_000_000
    os.makedirs(a.out, exist_ok=True); parts = []
    for i in range(0, len(b64), n):
        fn = os.path.join(a.out, f"projet_{i // n + 1:02d}.b64.txt"); open(fn, "w").write(b64[i:i + n]); parts.append(fn)
    man = {"parties": [os.path.basename(p_) for p_ in parts], "sha256": hashlib.sha256(raw).hexdigest(), "taille_zip": len(raw), "fichiers": files}
    json.dump(man, open(os.path.join(a.out, "sauvegarde.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps({"parties": parts, "zip_mo": round(len(raw) / 1e6, 2), "fichiers": len(files)}, ensure_ascii=False))

def cmd_unpack(a):
    """Reconstitue le dossier du projet : un zip (sauvegarde Drive) ou les morceaux base64 relus (dans l'ordre)."""
    import zipfile, io, base64
    if len(a.parts) == 1 and zipfile.is_zipfile(a.parts[0]): data = open(a.parts[0], "rb").read()
    else: data = base64.b64decode("".join(open(p_).read().strip() for p_ in a.parts))
    os.makedirs(a.out, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for m in z.namelist():
            if m.startswith("/") or ".." in m.split("/"): continue   # pas de chemin hors du dossier
            z.extract(m, a.out)
        print(z.read("_sauvegarde.json").decode())

# ----------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("inspect"); p.add_argument("plan"); p.add_argument("--out", default="inspection")
    p.add_argument("--clip", nargs=4); p.add_argument("--layers"); p.add_argument("--unit", choices=list(UNIT_NAMES))
    p = sp.add_parser("pdf2dxf"); p.add_argument("pdf"); p.add_argument("--scale", type=float, required=True)
    p.add_argument("--page", type=int, default=1); p.add_argument("--out")
    p = sp.add_parser("build"); p.add_argument("config"); p.add_argument("--phase", choices=PHASES)
    p.add_argument("--variant", help="nom d'une version de \"variants\" (sortie dans <out_dir>/version_<nom>)")
    p = sp.add_parser("blender"); p.add_argument("--glb", required=True); p.add_argument("--fbx")
    p.add_argument("--blend"); p.add_argument("--engine", choices=["cycles", "eevee"]); p.add_argument("--beauty", help="rendu soigné ; facultatif : fichier JSON (soleil, caméras, exposition)"); p.add_argument("--tris", action="store_true", help="garder le maillage triangulé brut"); p.add_argument("--render"); p.add_argument("--cams"); p.add_argument("--elevations")
    p.add_argument("--samples", type=int, default=24); p.add_argument("--size", default="1200x800")
    p = sp.add_parser("viewer"); p.add_argument("--glb", required=True); p.add_argument("--title", default="Maquette 3D")
    p.add_argument("--out", default="visionneuse"); p.add_argument("--sheets", help="planches/planches.json produit par build")
    p.add_argument("--variant", action="append", default=[], metavar="NOM=GLB", help="autre version du projet, à comparer dans la visionneuse (répétable)")
    p.add_argument("--backup", help="url /_blob/<id> de la sauvegarde (bouton de téléchargement)"); p.add_argument("--hub", help="lien vers la page « Mes projets 3D »")
    p.add_argument("--base-name", default="A", help="nom de la version principale (--glb)")
    p.add_argument("--photos", help="photos.json : [{file, name, kind: existant|terrain, view: avant|arriere|gauche|droite}]")
    p.add_argument("--questions", help="questions.json : [{id, title, text, at:[x,y,z] (maquette), view, plan:{sheet, x, y} (dessin)}]")
    p.add_argument("--config", help="config.json du projet : nord réel (geo) pour la boussole et le soleil")
    p.add_argument("--cameras", help="cameras_rendu.json : caméras déjà posées, gardées d'une publication à l'autre")
    p.add_argument("--atelier-url", help="adresse claude.ai de l'Atelier (pour le lien client)")
    p.add_argument("--atelier", action="store_true", help="page de l'Atelier 3D (appli unique) au lieu d'une visionneuse de projet")
    p.add_argument("--galerie", help="galerie.json embarquée (essai sans base) : [{file, kind: blender|krea, cam, camName, title, version, date}]")
    p.add_argument("--renders", help="renders.json : [{file, title, cam:{id, name, pos, target, lens, ar, photo}}] rendus Krea à montrer sous leur caméra")
    p = sp.add_parser("pack"); p.add_argument("config"); p.add_argument("--out", default="sauvegarde"); p.add_argument("--zip", action="store_true", help="un seul zip daté (pour le Drive)")
    p = sp.add_parser("unpack"); p.add_argument("parts", nargs="+"); p.add_argument("--out", default="projet")
    p = sp.add_parser("cams"); p.add_argument("text", help="texte des commentaires (ou fichier)"); p.add_argument("--out", default="cameras_rendu.json")
    p = sp.add_parser("krea", help="demande de rendu Krea venue de la visionneuse → beauty.json, commande Blender, prompt")
    p.add_argument("text", nargs="?", default="", help="texte du commentaire (ou fichier)"); p.add_argument("--config"); p.add_argument("--glb")
    p.add_argument("--out", default="krea"); p.add_argument("--samples", type=int, default=96)
    p.add_argument("--variant-glb", action="append", help="maquette d'une version : B=sortie/version_B/_phase_toit.glb (répétable)")
    p.add_argument("--composite", help="rendu transparent (PNG) à incruster"); p.add_argument("--photo", help="photo d'origine pour --composite")
    p = sp.add_parser("krea-check", help="contrôle d'un rendu Krea : recalage, teinte de chaque matériau comparée à sa fiche, planche")
    p.add_argument("--krea", required=True); p.add_argument("--base", required=True, help="image de base Blender (…_base.jpg)"); p.add_argument("--masks")
    p.add_argument("--config"); p.add_argument("--version"); p.add_argument("--seuil", type=float, default=9.0); p.add_argument("--out", default="controle")
    p = sp.add_parser("krea-fix", help="correction locale d'un rendu Krea : teintes des matériaux, menuiseries en RAL, bandeau")
    p.add_argument("--controle", required=True, help="dossier ou controle.json de krea-check"); p.add_argument("--config"); p.add_argument("--out", default="krea_corrige.jpg")
    p.add_argument("--materiaux", help="matériaux à corriger (par défaut : ceux en écart à leur fiche ; un matériau sans fiche revient à la couleur de la base)"); p.add_argument("--ral", help="recolorer les menuiseries dans ce RAL")
    p.add_argument("--ral-rendu", help="RAL des menuiseries dans le rendu (pour garder la clarté relative)"); p.add_argument("--menuiseries", help="familles de matériaux à recolorer (défaut Menuiseries,Chassis ; ajouter Portes si elles sont dans la même teinte)")
    p.add_argument("--bandeau", help="texte du bandeau en bas de l'image")
    p = sp.add_parser("calage", help="caler une caméra sur une photo : grille, reperes, resoudre")
    p.add_argument("mode", choices=["grille", "reperes", "resoudre"]); p.add_argument("--photo"); p.add_argument("--glb"); p.add_argument("--out", default="calage")
    p.add_argument("--reperes", help="reperes.json (pour resoudre avec des id)"); p.add_argument("--paires", help='paires.json : [{"id": 3, "px": [812, 455]}, {"xyz": [x, y, z], "px": [...]}]')
    p.add_argument("--cam", help="caméra approchée pour reperes : x,y,z,tx,ty,tz[,focale]"); p.add_argument("--size", default="1200x800")
    p.add_argument("--lens", type=float, help="focale connue (équivalent largeur 36 mm)"); p.add_argument("--name", default="photo"); p.add_argument("--photo-index", type=int)
    p = sp.add_parser("atelier", help="Atelier 3D : préparer la fiche d'un projet (fichiers téléversés → projets/<id>)")
    p.add_argument("--vis", required=True); p.add_argument("--map", required=True); p.add_argument("--id"); p.add_argument("--nom"); p.add_argument("--titre"); p.add_argument("--phase")
    p = sp.add_parser("planche", help="planche de présentation PDF (A3/A4) avec cartouche")
    p.add_argument("--images", nargs="+", required=True); p.add_argument("--legendes", nargs="*"); p.add_argument("--titre"); p.add_argument("--sous-titre")
    p.add_argument("--format", choices=["A3", "A4", "A4P"], default="A3"); p.add_argument("--config"); p.add_argument("--date"); p.add_argument("--out", default="planche.pdf")
    a = ap.parse_args()
    {"inspect": cmd_inspect, "pdf2dxf": cmd_pdf2dxf, "build": cmd_build, "blender": cmd_blender, "viewer": cmd_viewer, "cams": cmd_cams, "krea": cmd_krea, "calage": cmd_calage, "krea-check": cmd_krea_check, "krea-fix": cmd_krea_fix, "atelier": cmd_atelier, "planche": cmd_planche, "pack": cmd_pack, "unpack": cmd_unpack}[a.cmd](a)

if __name__ == "__main__":
    main()
