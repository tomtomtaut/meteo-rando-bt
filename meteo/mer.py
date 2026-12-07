"""Scores des activités en mer, heure par heure.

- « calme » (kayak, snorkeling, plongée, traversée en bateau) : petite mer et peu de vent ;
- « surf » : houle assez grande et longue, venant du bon côté pour le spot ;
- « kite » (kitesurf, wingfoil) : alizé établi, ni trop faible ni trop fort.
Seuils de départ, à ajuster avec vos sorties.
"""

from __future__ import annotations

import math

WAVE_CALM = [(0.6, 0), (1.0, 20), (1.5, 45), (math.inf, 75)]          # m → pénalité
WIND_CALM = [(15, 0), (25, 15), (35, 35), (math.inf, 60)]             # km/h
SWELL_SURF = [(0.5, 70), (0.8, 45), (1.2, 20), (2.5, 0), (3.5, 10), (math.inf, 40)]
PERIOD_SURF = [(7, 20), (9, 5), (math.inf, 0)]                        # s
WIND_KITE = [(18, 70), (22, 40), (30, 10), (45, 0), (55, 15), (math.inf, 50)]
# Direction du vent par rapport au spot (écart entre la direction d'où vient le vent et celle où regarde le spot)
REL = [(30, "de mer"), (60, "travers-mer"), (110, "travers"), (150, "travers-terre"), (181, "de terre")]
KITE_DIR = {"de mer": 10, "travers-terre": 40, "de terre": 100}   # 100 = Non (le vent pousse vers le large)
# Grains (kite, wing) : part des scénarios avec averse dans l'heure, et rapport rafales / vent moyen
GRAIN_PROBA_FORT, GRAIN_PROBA, GRAIN_RAFALES, IRREG_RAFALES = 0.5, 0.3, 1.5, 1.6
DIRS = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]


def _lk(table, x):
    for lim, v in table:
        if x < lim:
            return v
    return table[-1][1]


def _get(m, k, ti, cols):
    if k not in m.data:
        return float("nan")
    vals = [m.data[k][ti, c] for c in cols]
    vals = [v for v in vals if not math.isnan(v)]
    return max(vals) if vals else float("nan")


def face_of(spot: dict) -> float | None:
    """Direction vers laquelle regarde le spot (d'où vient un vent de mer). À défaut : milieu de sa fenêtre de houle."""
    if spot.get("face") is not None:
        return float(spot["face"])
    h = spot.get("houle")
    if not h:
        return None
    a, b = h
    return ((a + ((b - a) % 360) / 2) % 360)


def rel_wind(wd: float, face: float | None) -> tuple[float | None, str | None]:
    """(écart en degrés 0-180, catégorie : de mer, travers-mer, travers, travers-terre, de terre)."""
    if face is None or wd is None or math.isnan(wd):
        return None, None
    d = abs((wd - face + 180) % 360 - 180)
    return d, next(c for lim, c in REL if d < lim)


def dir_name(deg: float) -> str:
    return "?" if deg is None or math.isnan(deg) else DIRS[int(((deg % 360) + 22.5) // 45) % 8]


def _in_range(deg: float, rng) -> bool:
    a, b = rng
    return (a <= deg <= b) if a <= b else (deg >= a or deg <= b)


def hour_eval(spot: dict, m, ti: int, rain: float, prob, storm: bool, gust: float) -> tuple[float, dict]:
    from .scoring import RAIN_PENALTY, _lookup  # import local : évite une boucle d'import
    cols = spot["_obj"]
    hs, sw, per, d = (_get(m, k, ti, cols) for k in ("hs", "sw", "per", "dir"))
    ws = _get(m, "ws10", ti, cols)
    wd = float(m.data["wd10"][ti, cols[0]]) if "wd10" in m.data else float("nan")
    kind = spot.get("mer", "calme")
    delta, rel = rel_wind(wd, face_of(spot))
    gf = gust / ws if not math.isnan(gust) and not math.isnan(ws) and ws >= 10 else float("nan")
    pens = {"p": round(_lookup(RAIN_PENALTY, rain) * 0.5), "o": 25 if storm else 0}
    nodata = all(math.isnan(x) for x in (hs, ws))
    if kind == "calme":
        pens["m"] = _lk(WAVE_CALM, 0 if math.isnan(hs) else hs)
        pens["v"] = _lk(WIND_CALM, 0 if math.isnan(ws) else ws)
    elif kind == "surf":
        pens["h"] = _lk(SWELL_SURF, 0 if math.isnan(sw) else sw)
        pens["t"] = _lk(PERIOD_SURF, 0 if math.isnan(per) else per)
        if spot.get("houle") and not math.isnan(d) and not _in_range(d, spot["houle"]):
            pens["d"] = 40
        if not math.isnan(ws) and ws >= 8 and rel:
            if delta >= 110:                       # vent de terre ou travers-terre : vagues propres
                pens["w"] = 10 if ws > 35 else 0
            elif delta >= 60:                      # travers
                pens["w"] = 20 if ws >= 25 else 10 if ws >= 15 else 0
            else:                                  # de mer : vagues hachées
                pens["w"] = 40 if ws >= 20 else 20 if ws >= 12 else 0
        elif not math.isnan(ws) and ws > 35 and not rel:
            pens["v"] = 20                         # direction inconnue : ancienne règle
        nodata = math.isnan(sw)
    elif kind == "kite":
        pens["v"] = _lk(WIND_KITE, 0 if math.isnan(ws) else ws)
        if rel:
            pens["w"] = KITE_DIR.get(rel, 0)
        p_ = prob or 0
        if p_ >= GRAIN_PROBA_FORT and gf >= GRAIN_RAFALES:
            pens["g"] = 30
        elif p_ >= GRAIN_PROBA:
            pens["g"] = 15
        elif gf >= IRREG_RAFALES:
            pens["k"] = 10
        nodata = math.isnan(ws)
    pens = {k: v for k, v in pens.items() if v}
    score = None if nodata else max(0.0, 100.0 - sum(pens.values()))
    return score, {"hs": hs, "sw": sw, "per": per, "dir": d, "ws": ws, "wd": wd, "rel": rel, "delta": delta,
                   "gf": gf, "pens": pens}


def reasons(spot: dict, evals: list[dict]) -> list[str]:
    def mean(k):
        v = [e[k] for e in evals if e.get(k) is not None and not math.isnan(e[k])]
        return sum(v) / len(v) if v else float("nan")
    hs, sw, per, d, ws = mean("hs"), mean("sw"), mean("per"), mean("dir"), mean("ws")
    out = []
    if not math.isnan(hs):
        out.append(f"mer {hs:.1f} m".replace(".", ","))
    if spot.get("mer") == "surf" and not math.isnan(sw):
        out.append(f"houle {sw:.1f} m / {per:.0f} s de {dir_name(d)}".replace(".", ","))
        if spot.get("houle") and not math.isnan(d) and not _in_range(d, spot["houle"]):
            out.append("houle pas orientée pour ce spot")
    if not math.isnan(ws):
        kn = ws / 1.852
        out.append(f"vent {ws:.0f} km/h ({kn:.0f} nœuds)")
    rels = [e.get("rel") for e in evals if e.get("rel")]
    if rels and spot.get("mer") in ("kite", "surf"):
        rel = max(set(rels), key=rels.count)
        wd = circ_mean([e["wd"] for e in evals if e.get("wd") is not None and not math.isnan(e["wd"])])
        out.append(f"vent {rel} (vient {de(dir_name(wd))})")
    if spot.get("mer") == "kite":
        g = [e for e in evals if (e.get("pens") or {}).get("g")]
        if g:
            gmax = max((e.get("gust") if e.get("gust") == e.get("gust") and e.get("gust") else 0) for e in evals)
            fort = any(e["pens"]["g"] >= 30 for e in g)
            out.append(f"grains {'probables' if fort else 'possibles'} : rafales jusqu'à {gmax / 1.852:.0f} nœuds, "
                       "puis possibles trous de vent")
    return out


def circ_mean(degs: list[float]) -> float:
    if not degs:
        return float("nan")
    x = sum(math.cos(math.radians(a)) for a in degs)
    y = sum(math.sin(math.radians(a)) for a in degs)
    return math.degrees(math.atan2(y, x)) % 360


def de(card: str) -> str:
    """« de l'E », « du N », « du SO »…"""
    return "de l'" + card if card[:1] in "EO" else "du " + card
