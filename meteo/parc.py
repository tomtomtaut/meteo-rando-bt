"""Itinéraires officiels du Parc national de la Guadeloupe (API Geotrek, données ouvertes).

À chaque rapport : la liste des itinéraires, leur trace, leur statut (« impraticable ») et les conseils du Parc.
Une copie est gardée dans l'historique pour le jour où l'API ne répond pas. Les itinéraires déjà dans la liste
personnelle (spots.json) sont fusionnés : ils gardent leurs réglages et prennent le statut officiel.
"""

from __future__ import annotations

import html
import json
import logging
import math
import re
import unicodedata
from pathlib import Path

import requests

log = logging.getLogger(__name__)

API = "https://geotrek.guadeloupe-parcnational.fr/api/v2"
FIELDS = ("id,name,practice,departure,duration,difficulty,route,length_2d,ascent,max_elevation,themes,"
          "impracticable,published,geometry,advice,pdf")
MATCH_KM = 1.5       # distance max pour reconnaître un itinéraire de la liste personnelle
MATCH_JACCARD = 0.34
STOP = set("""de du des la le les l d a au aux et par sur en depuis vers chute boucle trace sentier
cascade riviere bassin littoral tour grand grande petit petite mont morne piton saut anse pointe
liaison circuit randonnee via aire amenagee amenage accueil bngt etape complete jour famille canyoning descente
canoe remontee nage kayak guide""".split())
ORDINAUX = {"1re": "o1", "1ere": "o1", "premiere": "o1", "2e": "o2", "2eme": "o2", "deuxieme": "o2",
            "3e": "o3", "3eme": "o3", "troisieme": "o3"}


def _get(path: str, **params) -> dict:
    r = requests.get(f"{API}/{path}/", params={"language": "fr", "format": "json", **params}, timeout=60)
    r.raise_for_status()
    return r.json()


def _labels(path: str, field: str) -> dict[int, str]:
    try:
        js = _get(path, page_size=200)
        return {x["id"]: x.get(field) or "" for x in js.get("results", [])}
    except (requests.RequestException, ValueError, KeyError) as e:
        log.warning("Parc national : %s indisponible (%s)", path, e)
        return {}


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return 111.2 * math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(16)))


def _txt(h: str | None, n: int = 320) -> str:
    t = html.unescape(re.sub(r"<[^>]+>", " ", h or ""))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def _coords(geom: dict | None) -> list[tuple[float, float, float]]:
    if not geom:
        return []
    c = geom.get("coordinates") or []
    if geom.get("type") == "MultiLineString":
        c = [p for line in c for p in line]
    return [(p[1], p[0], p[2] if len(p) > 2 else 0.0) for p in c if len(p) >= 2]


def _ile(lat: float, lon: float) -> str:
    if lat < 15.92 and lon < -61.5:
        return "Les Saintes"
    if lat < 16.06 and lon > -61.42:
        return "Marie-Galante"
    if lon > -61.15 and lat < 16.21:
        return "Petite-Terre"
    if lon > -61.2 and lat > 16.25:
        return "La Désirade"
    if lon > -61.55 and lat > 16.18:
        return "Grande-Terre"
    return "Basse-Terre"


def fetch(cache: Path | None) -> list[dict]:
    """Itinéraires du Parc, simplifiés (pas de trace complète). En cas d'échec : la dernière copie gardée."""
    try:
        themes = _labels("theme", "label")
        diffs = _labels("trek_difficulty", "label")
        routes = _labels("trek_route", "route")
        js = _get("trek", fields=FIELDS, page_size=300)
        out = []
        for t in js.get("results", []):
            if not t.get("published", True) or t.get("practice") not in (1, None):
                continue
            pts = _coords(t.get("geometry"))
            if len(pts) < 2:
                continue
            dep = pts[0]
            top = max(pts, key=lambda p: p[2])
            far = max(pts, key=lambda p: _km(dep[:2], p[:2]))
            out.append({
                "id": t["id"], "nom": t.get("name", "").strip(), "depart": t.get("departure") or "",
                "duree_h": t.get("duration"), "km": round((t.get("length_2d") or 0) / 1000, 1),
                "denivele": t.get("ascent"), "alt_max": t.get("max_elevation") or round(top[2]),
                "difficulte": diffs.get(t.get("difficulty"), ""), "type_parcours": routes.get(t.get("route"), ""),
                "themes": [themes.get(x, "") for x in t.get("themes") or []],
                "impraticable": bool(t.get("impracticable")), "conseil": _txt(t.get("advice")),
                "pdf": t.get("pdf") or "",
                "dep": [round(dep[0], 5), round(dep[1], 5), round(dep[2])],
                "top": [round(top[0], 5), round(top[1], 5), round(top[2])],
                "far": [round(far[0], 5), round(far[1], 5), round(far[2])],
            })
        log.info("Parc national : %d itinéraires (%d impraticables)", len(out), sum(x["impraticable"] for x in out))
        if cache and out:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
        return out
    except (requests.RequestException, ValueError, KeyError) as e:
        log.warning("Parc national indisponible (%s) : dernière copie gardée", e)
        if cache and cache.exists():
            return json.loads(cache.read_text(encoding="utf-8"))
        return []


def _tokens(name: str) -> set[str]:
    """Mots significatifs d'un nom : sans accents ni mots courants, au singulier ; les ordinaux (1re, 2e…) gardés."""
    s = unicodedata.normalize("NFKD", name.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    out = set()
    for w in re.split(r"[^a-z0-9]+", s):
        if not w or w.isdigit():
            continue
        if w in ORDINAUX:
            out.add(ORDINAUX[w])
            continue
        if len(w) > 4 and w.endswith("s"):
            w = w[:-1]
        if w not in STOP:
            out.add(w)
    return out


def to_spot(t: dict, stations: dict) -> dict:
    """Un itinéraire du Parc → une activité au format de spots.json (points météo pris sur la trace)."""
    themes = " ".join(t["themes"]).lower()
    if "rivi" in themes or "cascade" in themes:
        typ = "riviere"
    elif (t["alt_max"] or 0) >= 900:
        typ = "sommet"
    elif "littoral" in themes or "bord de mer" in themes or "mer" in themes.split():
        typ = "littoral"
    else:
        typ = "rando"
    dep, top, far = t["dep"], t["top"], t["far"]
    P = lambda p, role, nom: {"lat": p[0], "lon": p[1], "alt": int(p[2]), "role": role, "nom": nom}  # noqa: E731
    pts = []
    if typ == "sommet":
        pts.append(P(top, "objectif", t["nom"]))
    elif typ == "riviere":
        pts.append(P(far, "objectif", t["nom"]))
        # Point amont estimé : la trace prolongée de 1,5 km au-delà du bout (on remonte la rivière)
        d = _km(dep[:2], far[:2])
        if d > 0.2:
            k = 1.5 / d
            am = [far[0] + (far[0] - dep[0]) * k, far[1] + (far[1] - dep[1]) * k, far[2] + 200]
            pts.append(P(am, "amont", "Amont (estimé)"))
        if top[2] >= far[2] + 100 and _km(top[:2], far[:2]) > 0.3:
            pts.append(P(top, "amont", "Point haut de la trace"))
    else:
        pts.append(P(far, "objectif", t["nom"]))
        if _km(top[:2], far[:2]) > 0.3:
            pts.append(P(top, "objectif", "Point haut"))
    diff = (t.get("difficulte") or "").lower()
    duree = t.get("duree_h") or max(1.0, (t.get("km") or 3) / 3)
    ville = t["depart"].split(",")[-1].strip() if t["depart"] else ""
    spot = {
        "id": f"parc-{t['id']}", "nom": t["nom"], "secteur": ville or "Parc national", "type": typ,
        "niveau": "Touristique" if "facile" in diff else "Intermédiaire",
        "duree_h": round(float(duree), 1), "points": pts, "ile": _ile(far[0], far[1]), "zone": "gp",
        "liste": "parc", "auto": True,
        "officiel": {"id": t["id"], "impraticable": t["impraticable"], "pdf": t["pdf"], "conseil": t["conseil"],
                     "difficulte": t.get("difficulte"), "km": t.get("km"), "denivele": t.get("denivele")},
    }
    if t["conseil"]:
        spot["conseil"] = t["conseil"]
    if typ == "riviere" and stations:
        best = min(stations.items(), key=lambda kv: _km((kv[1][2], kv[1][3]), (far[0], far[1])))
        if _km((best[1][2], best[1][3]), (far[0], far[1])) <= 6:
            spot["station"] = best[0]
            spot["station_lien"] = "station la plus proche (association automatique, à vérifier)"
    return spot


def merge(own: list[dict], treks: list[dict], stations: dict) -> tuple[list[dict], dict]:
    """Ajoute les itinéraires du Parc à la liste personnelle. Un itinéraire déjà présent (nom proche, à moins de
    1,5 km) n'est pas ajouté : l'activité personnelle prend son statut officiel. Appariement un pour un."""
    cand = []
    for t in treks:
        tt = _tokens(t["nom"])
        tp = [t["dep"][:2], t["far"][:2], t["top"][:2]]
        for s in own:
            # Les sentiers du Parc ne s'apparient qu'à des activités à pied : un spot de surf ou de kayak
            # au même endroit n'est pas le même itinéraire (sa fermeture ne doit pas fermer le spot)
            if s.get("zone", "gp") != "gp" or s["type"] == "mer":
                continue
            st = _tokens(s["nom"])
            if not tt or not st:
                continue
            jac = len(tt & st) / len(tt | st)
            if jac < MATCH_JACCARD:
                continue
            d = min(_km(a, (p["lat"], p["lon"])) for a in tp for p in s["points"])
            if d <= MATCH_KM:
                cand.append((-jac, d, t["id"], s["id"]))
    cand.sort()
    used_t, used_s, matched = set(), set(), {}
    for _, d, tid, sid in cand:
        if tid in used_t or sid in used_s:
            continue
        used_t.add(tid)
        used_s.add(sid)
        matched[sid] = tid
    by_id = {t["id"]: t for t in treks}
    for s in own:
        s.setdefault("liste", "moi")
        if s["id"] in matched:
            t = by_id[matched[s["id"]]]
            s["officiel"] = {"id": t["id"], "impraticable": t["impraticable"], "pdf": t["pdf"],
                             "conseil": t["conseil"], "nom": t["nom"]}
    added = [to_spot(t, stations) for t in treks if t["id"] not in used_t]
    log.info("Parc national : %d itinéraires reconnus dans ta liste, %d ajoutés", len(matched), len(added))
    return own + added, {"reconnus": {sid: by_id[tid]["nom"] for sid, tid in matched.items()},
                         "ajoutes": len(added)}
