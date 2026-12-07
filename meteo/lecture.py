"""Lecture des chiffres : chaque valeur avec ce qu'elle veut dire sur le terrain.

Échelles reconnues (mêmes seuils que ceux affichés dans la page « Apprendre à lire ») :
- pluie : intensités de l'American Meteorological Society (faible < 2,5 mm/h, modérée 2,5-7,6, forte > 7,6,
  violente > 50) ;
- vent : échelle de Beaufort (Organisation météorologique mondiale) ;
- mer : échelle de Douglas (état de la mer, OMM) ;
- instabilité : descripteurs CAPE du Storm Prediction Center (NOAA).
Les règles propres à l'outil (seuils de pénalité) sont signalées comme telles.
"""

from __future__ import annotations

import math

PLUIE = [(0.1, "sec"), (2.5, "pluie faible"), (7.6, "pluie modérée"), (50, "forte pluie"), (math.inf, "pluie violente")]
BEAUFORT = [(1, 0, "calme"), (6, 1, "très légère brise"), (12, 2, "légère brise"), (20, 3, "petite brise"),
            (29, 4, "jolie brise"), (39, 5, "bonne brise"), (50, 6, "vent frais"), (62, 7, "grand frais"),
            (75, 8, "coup de vent"), (89, 9, "fort coup de vent"), (103, 10, "tempête"),
            (118, 11, "violente tempête"), (math.inf, 12, "ouragan")]
DOUGLAS = [(0.05, 0, "calme"), (0.1, 1, "ridée"), (0.5, 2, "belle"), (1.25, 3, "peu agitée"), (2.5, 4, "agitée"),
           (4, 5, "forte"), (6, 6, "très forte"), (9, 7, "grosse"), (14, 8, "très grosse"), (math.inf, 9, "énorme")]
CAPE = [(1000, "instabilité marginale"), (2500, "instabilité modérée"), (4000, "très instable"),
        (math.inf, "extrêmement instable")]


def _f1(x):
    return f"{x:.1f}".replace(".", ",")


def pluie_h(mm):
    lab = next(l for lim, l in PLUIE if mm < lim)
    return lab


def beaufort(kmh):
    return next((f, l) for lim, f, l in BEAUFORT if kmh < lim)


def douglas(m):
    return next((f, l) for lim, f, l in DOUGLAS if m < lim)


def cape(j):
    return next(l for lim, l in CAPE if j < lim)


PERIODE = [(10, "houle de vent (courte) : vagues désordonnées"), (13, "houle moyenne"),
           (math.inf, "houle longue (groundswell) : vagues rangées et puissantes")]


def periode(s):
    """Repères surf usuels : ~10 s et moins = houle de vent locale, ~13 s et plus = houle lointaine."""
    return next(l for lim, l in PERIODE if s < lim)


def lines(spot: dict, r: dict) -> list[dict]:
    """Chiffres clés du créneau, chacun avec sa lecture et la section de « Apprendre à lire » qui l'explique."""
    m = r.get("mesures") or {}
    out = []

    class _Out(list):
        def append(self, t, aide=None):
            super().append({"t": t, "aide": aide})
    out = _Out()
    if m.get("pluie_creneau") is not None:
        pm = m.get("pluie_max_h") or 0
        hmax = "moins de 0,1" if pm < 0.05 else _f1(pm)
        txt = f"Pluie : {_f1(m['pluie_creneau'])} mm sur le créneau, au plus {hmax} mm/h par heure → {pluie_h(pm)} (AMS)"
        if m.get("proba_max"):
            txt += f" ; risque d'averse {m['proba_max']} % (part des scénarios ≥ 0,5 mm/h, non calibrée)"
        out.append(txt, "pluie")
    if m.get("bassin_1h") is not None:
        from .scoring import RIVER_FLASH_1H, RIVER_FLASH_3H, RIVER_FLASH_BEFORE
        h1, h3 = m["bassin_1h"], m["bassin_3h"] or 0
        lect = ("crue éclair possible : ne pas s'engager" if h1 >= RIVER_FLASH_1H or h3 >= RIVER_FLASH_3H
                else "pas de pluie intense prévue sur le bassin")
        out.append(f"Pluie la plus intense sur le bassin, de {RIVER_FLASH_BEFORE} h avant le départ à la fin : "
                   f"{_f1(h1)} mm en 1 h, {_f1(h3)} mm en 3 h (10 % des scénarios les plus pluvieux) → {lect} "
                   f"(seuils de l'outil : {RIVER_FLASH_1H} mm en 1 h, {RIVER_FLASH_3H} mm en 3 h)", "riviere")
    if m.get("pluie_amont_24h") is not None:
        from .scoring import RIVER_HIGH_24H, RIVER_NOGO_24H
        a = m["pluie_amont_24h"]
        (l1, _), (l2, _) = RIVER_HIGH_24H
        lect = ("rivière à son niveau habituel probable" if a < l1 else "rivière grossie, eau possiblement trouble"
                if a < l2 else "eaux hautes : gués difficiles, prudence" if a < RIVER_NOGO_24H else
                "rivière en crue probable : ne pas s'engager")
        out.append(f"Pluie sur le bassin les 24 h avant le départ (scénario médian) : {_f1(a)} mm → {lect} "
                   f"(seuils de l'outil : {l1} / {l2} / {RIVER_NOGO_24H} mm)", "riviere")
    if m.get("rafales_max"):
        g = m["rafales_max"]
        f, l = beaufort(g)
        crete = " ; gênant sur les crêtes (seuil de l'outil 50 km/h)" if spot.get("_high") and g >= 50 else ""
        out.append(f"Rafales max : {g} km/h, en pointes → serait force {f} Beaufort ({l}) "
                   f"si ça soufflait en continu{crete}", "vent")
    if m.get("vent_moy") is not None and spot["type"] == "mer":
        w = m["vent_moy"]
        f, l = beaufort(w)
        kn = round(w / 1.852)
        usage = {"kite": "navigable en kite/wing" if 22 <= w <= 45 else ("trop faible pour le kite, possible en wing foil "
                 "léger" if w < 22 else "très fort : réservé aux confirmés"),
                 "calme": "agréable en kayak" if w < 15 else ("kayak fatigant face au vent" if w < 25 else "kayak déconseillé au large"),
                 "surf": "vent faible, vagues propres" if w < 15 else "vent qui hache les vagues" if w > 30 else "vent modéré"}
        out.append(f"Vent moyen : {w} km/h ({kn} nœuds) → force {f} Beaufort, {l} ; {usage.get(spot.get('mer'), '')}", "vent")
    if m.get("vent_spot") and spot.get("mer") in ("kite", "surf"):
        from . import mer
        rel, wd = m["vent_spot"], m.get("dir_vent")
        card = mer.dir_name(wd) if wd is not None else "?"
        face = mer.face_of(spot)
        if spot["mer"] == "kite":
            lect = {"de terre": "dangereux, il pousse vers le large : Non",
                    "travers-terre": "il t'éloigne du bord : réservé aux confirmés (−40)",
                    "de mer": "il te ramène vers la plage, attention aux obstacles au bord (−10)",
                    "travers": "idéal", "travers-mer": "idéal"}[rel]
            regle = "écoles : vent de travers ou travers-mer, jamais de terre"
        else:
            lect = {"de terre": "vagues propres", "travers-terre": "vagues propres", "travers": "vagues un peu marquées",
                    "travers-mer": "vagues hachées", "de mer": "vagues hachées"}[rel]
            regle = "surf : vent de terre ou pas de vent = vagues propres"
        cote = f", le spot regarde vers {mer.dir_name(face)}" if face is not None else ""
        out.append(f"Vent par rapport au spot : {rel} (vient {mer.de(card)}{cote}) → {lect} ({regle})", "kite" if spot["mer"] == "kite" else "houle")
    if spot.get("mer") == "kite" and m.get("rafales_rapport"):
        from . import mer
        gf, pr = m["rafales_rapport"], m.get("proba_max") or 0
        lect = ("grains probables : rafales avant le grain, trou de vent après" if pr >= mer.GRAIN_PROBA_FORT * 100 and gf >= mer.GRAIN_RAFALES
                else "grains possibles" if pr >= mer.GRAIN_PROBA * 100 else "vent irrégulier" if gf >= mer.IRREG_RAFALES
                else "vent assez régulier")
        out.append(f"Rafales jusqu'à {_f1(gf)} fois le vent moyen, averse dans {pr} % des scénarios → {lect} "
                   f"(seuils de l'outil : ×{_f1(mer.GRAIN_RAFALES)} et {round(mer.GRAIN_PROBA_FORT * 100)} %)", "kite")
    if m.get("vagues") is not None:
        f, l = douglas(m["vagues"])
        out.append(f"Mer : creux {_f1(m['vagues'])} m → mer {l} (Douglas {f})", "mer")
    if m.get("houle") is not None and spot.get("mer") == "surf":
        per = m.get("periode") or 0
        out.append(f"Houle : {_f1(m['houle'])} m, période {per:.0f} s → {periode(per)} (repère surf usuel)", "houle")
    if m.get("cape_max", 0) >= 300:
        out.append(f"Instabilité (CAPE) : {m['cape_max']} J/kg → {cape(m['cape_max'])} (SPC) ; "
                   "un orage n'est signalé que si une averse est aussi prévue", "cape")
    if m.get("temp_max") is not None and (spot["type"] == "littoral" or spot.get("expose")):
        t = m["temp_max"]
        out.append(f"Température max : {t} °C → " + ("chaleur marquée, partir tôt" if t >= 30 else "supportable") + " (seuil de l'outil 30 °C)", "chaleur")
    return list(out)


def scales() -> dict:
    """Les échelles, pour la carte (JavaScript) : mêmes seuils qu'ici."""
    inf = 1e9
    return {
        "pluie": [[lim if lim != math.inf else inf, l] for lim, l in PLUIE],
        "beaufort": [[lim if lim != math.inf else inf, f, l] for lim, f, l in BEAUFORT],
        "douglas": [[lim if lim != math.inf else inf, f, l] for lim, f, l in DOUGLAS],
        "cape": [[lim if lim != math.inf else inf, l] for lim, l in CAPE],
        "periode": [[lim if lim != math.inf else inf, l] for lim, l in PERIODE],
    }
