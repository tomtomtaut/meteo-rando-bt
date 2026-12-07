"""Fusion AROME + ECMWF et calcul d'un score par activité, par jour et par créneau de départ.

Tous les seuils sont regroupés en haut du fichier pour être ajustés après quelques sorties.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import numpy as np

from .heure import TZ  # noqa: E402

# --- Seuils (à calibrer) --------------------------------------------------------------------
RAIN_PENALTY = [(0.1, 0), (0.5, 15), (1.0, 30), (2.5, 50), (5.0, 70), (math.inf, 90)]  # mm/h → pénalité
CLOUD_FULL = 85          # % de nuages bas au-dessus duquel le sommet est « dans le nuage »
CLOUD_PARTIAL = 60
RH_FOG = 97              # % d'humidité à 2 m = brouillard
GUST_SUMMIT = [(50, 0), (65, 15), (math.inf, 35)]  # km/h
GUST_OTHER = [(70, 0), (math.inf, 20)]
CAPE_UNSTABLE = 2000     # J/kg. Sous les tropiques 1 000-1 500 est courant sans orage : on ne signale
                         # l'instabilité que si elle est forte ET qu'une averse est prévue autour.
RAIN_WET = 0.5           # mm/h : seuil d'« averse » pour les probabilités
RAIN_PCTL = 70           # percentile des scénarios (voisinage x runs) retenu pour la pluie au point
RIVER_PCTL = 90          # crue éclair : 90e percentile des scénarios (les 10 % les plus pluvieux)
RIVER_STATE_PCTL = 50    # eaux hautes : scénario médian (l'état probable de la rivière)
HOT = 31                 # °C, pour le littoral
# Rivières (valeurs de départ de l'outil, à caler sur les stations de la DEAL) — pluie moyenne sur le bassin
RIVER_FLASH_1H = 8       # mm en 1 h sur le bassin, de 3 h avant le départ à la fin : crue éclair → Non
RIVER_FLASH_3H = 15      # mm en 3 h, même période
RIVER_FLASH_BEFORE = 3   # heures avant le départ prises en compte
RIVER_SHOWER_1H = 4      # mm en 1 h pendant la sortie : −25
RIVER_HIGH_24H = [(20, 15), (40, 35)]  # mm sur 24 h avant le départ (scénario médian) → pénalité
RIVER_NOGO_24H = 80      # mm sur 24 h : rivière en crue probable → Non
FIRST_START, LAST_END = 6, 18  # heures locales
NIVEAU_BONUS = {"Hors sentiers": 8, "Intermédiaire": 4, "Touristique": 0}  # pour classer le « top du top »


def _lookup(table, x):
    for limit, val in table:
        if x < limit:
            return val
    return table[-1][1]


@dataclass
class Merged:
    times: list[datetime]                 # UTC, pas horaire
    data: dict[str, np.ndarray]           # var -> (T, P)
    source: list[str]                     # "AROME" | "ECMWF" par heure
    index: dict[datetime, int] = field(default_factory=dict)
    summit_state: dict = field(default_factory=dict)  # (i_point, t) -> (état, détails, source)

    def __post_init__(self):
        self.index = {t: i for i, t in enumerate(self.times)}


def merge(arome: dict | None, ecmwf: dict | None, n_points: int,
          arome_lag: dict | None = None, ens: dict | None = None) -> Merged:
    """Base horaire ECMWF, remplacée par AROME là où AROME a des valeurs.

    Pluie en scénarios (« precip_ens », (T, P, M)) :
    - heures AROME : les 9 mailles autour du point, pour le dernier run ET le run précédent
      (méthode de voisinage + ensemble décalé : une averse prévue à 2 km près compte) ;
    - heures ECMWF : les 51 scénarios de l'ensemble ECMWF si disponibles, sinon la valeur unique."""
    if ecmwf is None and arome is None:
        raise RuntimeError("Aucune source météo disponible")
    base = ecmwf or arome
    times = list(base["times"])
    if ecmwf and arome:
        known = set(times)
        extra = [t for t in arome["times"] if t not in known]
        times = sorted(times + extra)
    idx = {t: i for i, t in enumerate(times)}
    T = len(times)
    data, source = {}, ["ECMWF" if ecmwf else "—"] * T
    for var in ("precip", "lcc", "mcc", "rh", "rh850", "rh700", "ws925", "ws10", "gust", "t2m", "cape", "sp", "wd10"):
        arr = np.full((T, n_points), np.nan)
        if ecmwf and var in ecmwf:
            for i, t in enumerate(ecmwf["times"]):
                arr[idx[t]] = ecmwf[var][i]
        if arome and var in arome:
            for i, t in enumerate(arome["times"]):
                row = arome[var][i]
                ok = ~np.isnan(row)
                arr[idx[t]][ok] = row[ok]
        data[var] = arr
    if arome and "precip" in arome:
        for i, t in enumerate(arome["times"]):
            if not np.all(np.isnan(arome["precip"][i])):
                source[idx[t]] = "AROME"

    m_ar = 9 * (2 if arome_lag else 1)
    m_ens = ens["precip_ens"].shape[2] if ens else 1
    pe = np.full((T, n_points, max(m_ar, m_ens)), np.nan)
    if ecmwf and "precip" in ecmwf:
        for i, t in enumerate(ecmwf["times"]):
            pe[idx[t], :, 0] = ecmwf["precip"][i]
    if ens:
        for i, t in enumerate(ens["times"]):
            if t in idx and source[idx[t]] != "AROME" and not np.all(np.isnan(ens["precip_ens"][i])):
                pe[idx[t], :, :m_ens] = ens["precip_ens"][i]
                source[idx[t]] = "ECMWF-ens"
    if arome and "precip_nb" in arome:
        lag = {t: i for i, t in enumerate(arome_lag["times"])} if arome_lag and "precip_nb" in arome_lag else {}
        for i, t in enumerate(arome["times"]):
            if source[idx[t]] != "AROME":
                continue
            row = np.full((n_points, pe.shape[2]), np.nan)
            row[:, :9] = arome["precip_nb"][i]
            if t in lag:
                row[:, 9:18] = arome_lag["precip_nb"][lag[t]]
            pe[idx[t]] = row
    data["precip_ens"] = pe
    return Merged(times, data, source)


def _max(m: Merged, var: str, ti: int, cols: list[int]) -> float:
    if var not in m.data:
        return float("nan")
    v = m.data[var][ti, cols]
    return float(np.nanmax(v)) if not np.all(np.isnan(v)) else float("nan")


def _nz(x: float) -> float:
    return 0.0 if math.isnan(x) else x


def rain_stats(m: Merged, ti: int, cols: list[int], pctl: float) -> tuple[float, float | None]:
    """(pluie retenue en mm/h, probabilité d'averse) : max sur les points, à partir des scénarios."""
    ens = m.data.get("precip_ens")
    if ens is None:
        return _nz(_max(m, "precip", ti, cols)), None
    rains, probs = [], []
    for c in cols:
        v = ens[ti, c]
        v = v[~np.isnan(v)]
        if len(v) >= 2:
            rains.append(float(np.percentile(v, pctl)))
            probs.append(float(np.mean(v >= RAIN_WET)))
        elif len(v) == 1:
            rains.append(float(v[0]))
    if not rains:
        return _nz(_max(m, "precip", ti, cols)), None
    return max(rains), (max(probs) if probs else None)


def rain_index(m: Merged, ti: int) -> int:
    """La pluie « de h à h+1 » est le cumul étiqueté h+1 (cumul sur l'heure écoulée, AROME comme Open-Meteo)."""
    return ti + 1 if ti + 1 < len(m.times) else ti


PEN_LABELS = {
    "p": "pluie", "o": "orage possible", "n": "nuage sur le parcours", "r": "rafales", "c": "chaleur",
    "v": "vent", "m": "état de la mer", "h": "taille de la houle", "t": "période de la houle",
    "d": "orientation de la houle", "k": "vent irrégulier", "a": "pluie en amont (24 h)",
    "w": "direction du vent", "g": "grains",
}


def hour_eval(spot: dict, m: Merged, ti: int) -> tuple[float | None, dict]:
    """Conditions pour l'heure qui commence à m.times[ti].

    Renvoie (score, infos) ; infos["pens"] détaille chaque pénalité (clé courte -> points retirés)."""
    obj = spot["_obj"]
    rain, prob = rain_stats(m, rain_index(m, ti), obj, RAIN_PCTL)
    gust, cape = _max(m, "gust", ti, obj), _max(m, "cape", ti, obj)
    storm = _nz(cape) >= CAPE_UNSTABLE and (rain >= RAIN_WET or (prob or 0) >= 0.3)
    if spot["type"] == "mer":
        from . import mer
        score, sea = mer.hour_eval(spot, m, ti, rain, prob, storm, gust)
        return score, {"rain": rain, "prob": prob, "in_cloud": False, "gust": gust, "storm": storm,
                       "cape": cape, "t2m": float("nan"), **sea}
    lcc, rh = _max(m, "lcc", ti, obj), _max(m, "rh", ti, obj)
    t2m = _max(m, "t2m", ti, obj)
    pens = {}
    if (p := _lookup(RAIN_PENALTY, rain)):
        pens["p"] = p
    in_cloud = False
    if spot["_high"]:
        sts = [m.summit_state.get((i, m.times[ti])) for i in spot.get("_obj_high", [])]
        sts = [x[0] for x in sts if x and x[0]]
        if sts:  # état déduit de la couche nuageuse et du profil vertical, à l'altitude réelle
            in_cloud = "nuage" in sts
            n = 25 if in_cloud else (10 if "incertain" in sts else 0)
        else:    # repli : champs de surface
            in_cloud = _nz(lcc) >= CLOUD_FULL or _nz(rh) >= RH_FOG
            n = 25 if in_cloud else (10 if _nz(lcc) >= CLOUD_PARTIAL else 0)
        if n:
            pens["n"] = n
        if (g := _lookup(GUST_SUMMIT, _nz(gust))):
            pens["r"] = g
    elif (g := _lookup(GUST_OTHER, _nz(gust))):
        pens["r"] = g
    if storm:
        pens["o"] = 15
    if spot["type"] == "littoral" or spot.get("expose"):
        c = 20 if _nz(t2m) >= HOT + 1 else (10 if _nz(t2m) >= HOT - 1 else 0)
        if c:
            pens["c"] = c
    score = max(0.0, 100.0 - sum(pens.values()))
    ws = _max(m, "ws10", ti, obj)
    return score, {"rain": rain, "prob": prob, "in_cloud": in_cloud, "gust": gust, "storm": storm,
                   "cape": cape, "t2m": t2m, "lcc": lcc, "ws": ws, "pens": pens}


_BASIN: dict = {}


def basin(m: Merged, spot: dict) -> np.ndarray:
    """Pluie horaire moyenne sur le bassin (points objectif + amont), scénario par scénario : (T, M).

    Même indexation que la pluie (cumul de l'heure écoulée). Un scénario = une maille voisine d'un run AROME
    (même décalage pour tous les points) ou un membre de l'ensemble ECMWF."""
    cols = spot["_all"]
    pe = m.data.get("precip_ens")
    if len(cols) == 1 and pe is not None:
        return pe[:, cols[0], :]          # une seule case : pas de moyenne, pas de copie
    key = (id(m), spot["id"])
    if key not in _BASIN:
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            if pe is None:
                b = np.nanmean(m.data["precip"][:, cols], axis=1)[:, None]
            else:
                b = np.nanmean(pe[:, cols, :], axis=1)
        _BASIN[key] = b
    return _BASIN[key]


def _scen(row: np.ndarray) -> np.ndarray:
    return row[~np.isnan(row)]


def basin_totals(b: np.ndarray, idxs: list[int]) -> np.ndarray:
    """Cumul sur plusieurs heures, scénario par scénario (puis on prend un percentile des cumuls).

    Quand la période mêle AROME (18 scénarios) et l'ensemble ECMWF (51), les scénarios sont appariés
    dans l'ordre, en bouclant sur le plus petit jeu."""
    rows = [_scen(b[i]) for i in idxs if 0 <= i < len(b)]
    rows = [r for r in rows if len(r)]
    if not rows:
        return np.zeros(1)
    k = max(len(r) for r in rows)
    tot = np.zeros(k)
    for r in rows:
        tot += r[np.arange(k) % len(r)]
    return tot


def basin_hour(b: np.ndarray, i: int, q: float = RIVER_PCTL) -> float:
    v = _scen(b[i]) if 0 <= i < len(b) else np.array([])
    return float(np.percentile(v, q)) if len(v) else 0.0


def river_signals(spot: dict, m: Merged, t0: datetime, dur: int) -> dict | None:
    """Les deux dangers d'une sortie en rivière, sur la pluie moyenne du bassin :
    - crue éclair : pluie intense de RIVER_FLASH_BEFORE h avant le départ jusqu'à la fin (90e percentile) ;
    - eaux hautes : cumul des 24 h avant le départ (scénario médian)."""
    b = basin(m, spot)
    hours = [t0 + timedelta(hours=k) for k in range(-RIVER_FLASH_BEFORE, dur)]
    rid = [(h, rain_index(m, m.index[h])) for h in hours if h in m.index]
    if not rid:
        return None
    h1 = [(basin_hour(b, i), h) for h, i in rid]
    h1max, h1t = max(h1, key=lambda x: x[0])
    h3max, h3t = 0.0, rid[0][0]
    for j in range(max(1, len(rid) - 2)):
        part = rid[j:j + 3]
        v = float(np.percentile(basin_totals(b, [i for _, i in part]), RIVER_PCTL))
        if v > h3max:
            h3max, h3t = v, part[0][0]
    before = [m.index.get(t0 - timedelta(hours=k)) for k in range(0, 24)]   # pluie de t0−24 h à t0
    p24 = float(np.percentile(basin_totals(b, [i for i in before if i is not None]), RIVER_STATE_PCTL))
    win = [i for h, i in rid if h >= t0]
    return {"h1": h1max, "h1_t": h1t, "h3": h3max, "h3_t": h3t, "p24": p24,
            "win": [basin_hour(b, i) for i in win],
            "sortie": float(np.percentile(basin_totals(b, win), RIVER_PCTL)) if win else 0.0}


def cell_river(m: Merged, i: int, t: datetime) -> dict:
    """Même règle que les sorties en rivière, pour une case de la carte et un départ à l'heure t (sortie d'1 h)."""
    rs = river_signals({"id": None, "_all": [i]}, m, t, 1) or {"h1": 0.0, "h3": 0.0, "p24": 0.0, "win": [0.0]}
    rs["flash"] = rs["h1"] >= RIVER_FLASH_1H or rs["h3"] >= RIVER_FLASH_3H
    return rs


def _hloc(t: datetime) -> str:
    return f"{t.astimezone(TZ).hour}h"


def _brut(spot: dict, m: Merged, e: dict, ti: int, amont: float | None) -> dict:
    """Données de l'heure, adaptées au type d'activité (arrondies)."""
    r_ = lambda x, n=0: None if x is None or (isinstance(x, float) and math.isnan(x)) else round(x, n)  # noqa: E731
    out = {"pluie": r_(e["rain"], 1), "proba": None if e.get("prob") is None else round(100 * e["prob"]),
           "rafales": r_(e.get("gust")), "vent": r_(e.get("ws")), "src": m.source[ti]}
    if spot["type"] == "mer":
        out.update({"creux": r_(e.get("hs"), 1), "houle": r_(e.get("sw"), 1), "periode": r_(e.get("per")),
                    "dir": r_(e.get("dir")), "dirv": r_(e.get("wd")), "rel": e.get("rel"),
                    "proba_grain": None if e.get("prob") is None else round(100 * e["prob"])})
    else:
        out.update({"t2m": r_(e.get("t2m")), "nuages_bas": r_(e.get("lcc")), "cape": r_(e.get("cape")),
                    "orage": bool(e.get("storm"))})
        if spot.get("_high"):
            names = spot.get("_names", {})
            out["points_hauts"] = [{"nom": names.get(i, "sommet"),
                                    "etat": (m.summit_state.get((i, m.times[ti])) or (None,))[0]}
                                   for i in spot.get("_obj_high", [])]
        if amont is not None:
            out["amont"] = r_(amont, 1)
    return out


def _day_hours(spot: dict, m: Merged, day: date) -> list[dict]:
    """Toutes les heures de jour (FIRST_START → LAST_END), note et chiffres, pour la bande de la fiche."""
    river = spot["type"] == "riviere" or spot.get("riviere_partielle")
    out = []
    for h in range(FIRST_START, LAST_END):
        t = datetime(day.year, day.month, day.day, h, tzinfo=TZ).astimezone(timezone.utc)
        ti = m.index.get(t)
        if ti is None:
            continue
        sc, e = hour_eval(spot, m, ti)
        if sc is None:
            continue
        amont = basin_hour(basin(m, spot), rain_index(m, ti)) if river else None
        b = {k: v for k, v in _brut(spot, m, e, ti, amont).items() if v not in (None, False, 0)}  # allège le fichier
        out.append({"h": h, "score": round(sc), "pens": e.get("pens", {}), "brut": b})
    return out


def evaluate_day(spot: dict, m: Merged, day: date, not_before: datetime | None = None) -> dict:
    dur = max(2, min(9, math.ceil(spot["duree_h"])))
    best, departs = None, []
    for start in range(FIRST_START, LAST_END - dur + 1):
        t0 = datetime(day.year, day.month, day.day, start, tzinfo=TZ).astimezone(timezone.utc)
        if not_before is not None and t0 < not_before:
            continue
        tis = [m.index.get(t0 + timedelta(hours=k)) for k in range(dur)]
        if any(t is None for t in tis):
            continue
        evals = [hour_eval(spot, m, ti) for ti in tis]
        if any(e[0] is None for e in evals):
            continue
        scores = [e[0] for e in evals]
        mean_s, min_s = float(np.mean(scores)), min(scores)
        score = 0.6 * mean_s + 0.4 * min_s
        base_score = score
        nogo, reasons, ajust = False, [], []
        p24 = up_sum = up_win = None

        rain_win = sum(e[1]["rain"] for e in evals)
        if spot["type"] == "riviere" or spot.get("riviere_partielle"):
            rs = river_signals(spot, m, t0, dur)
        else:
            rs = None
        if rs is not None:
            p24, up_win, up_sum = rs["p24"], rs["win"], rs["sortie"]
            flash = rs["h1"] >= RIVER_FLASH_1H or rs["h3"] >= RIVER_FLASH_3H
            if rs["h1"] >= RIVER_FLASH_1H:
                flash_txt = f"jusqu'à {rs['h1']:.0f} mm en 1 h sur le bassin vers {_hloc(rs['h1_t'])}"
            else:
                flash_txt = f"jusqu'à {rs['h3']:.0f} mm en 3 h sur le bassin à partir de {_hloc(rs['h3_t'])}"
            if spot["type"] == "riviere":
                if flash:
                    nogo = True
                    reasons.append(f"Crue éclair possible : {flash_txt}")
                    ajust.append((f"crue éclair possible (≥ {RIVER_FLASH_1H} mm en 1 h ou {RIVER_FLASH_3H} mm en 3 h "
                                  f"sur le bassin, de {RIVER_FLASH_BEFORE} h avant à la fin)", None))
                elif p24 >= RIVER_NOGO_24H:
                    nogo = True
                    reasons.append(f"Rivière en crue probable : {p24:.0f} mm sur le bassin en 24 h")
                    ajust.append((f"≥ {RIVER_NOGO_24H} mm sur le bassin en 24 h : sortie déconseillée", None))
                else:
                    pen = 0
                    for lim, v in RIVER_HIGH_24H:
                        if p24 >= lim:
                            pen = v
                    if pen:
                        score -= pen
                        ajust.append((f"eaux hautes : {p24:.0f} mm sur le bassin en 24 h (≥ "
                                      f"{max(l for l, v in RIVER_HIGH_24H if v == pen)} mm)", -pen))
                    if up_win and max(up_win) >= RIVER_SHOWER_1H:
                        score -= 25
                        ajust.append((f"averse sur le bassin pendant la sortie (≥ {RIVER_SHOWER_1H} mm en 1 h)", -25))
                    reasons.append(f"Bassin : {p24:.0f} mm sur les 24 h avant")
                if any(e[1]["storm"] for e in evals):
                    score -= 25
                    ajust.append(("orage possible en rivière", -25))
            else:
                if flash:
                    score -= 30
                    ajust.append(("rivières à traverser : crue éclair possible", -30))
                    reasons.append(f"Rivières à traverser : crue éclair possible ({flash_txt})")
                elif p24 >= RIVER_HIGH_24H[-1][0]:
                    score -= 20
                    ajust.append((f"rivières à traverser : {p24:.0f} mm sur le bassin en 24 h", -20))
                    reasons.append(f"Rivières à traverser probablement grosses ({p24:.0f} mm en 24 h)")

        span = f"de {start}h à {start + dur}h"
        if rain_win < 0.3:
            reasons.insert(0, "Sec")
        elif rain_win < 2:
            reasons.insert(0, f"{rain_win:.1f} mm en tout {span} (petites averses)".replace(".", ","))
        elif rain_win < 6:
            reasons.insert(0, f"{rain_win:.0f} mm en tout {span} (averses)")
        else:
            reasons.insert(0, f"{rain_win:.0f} mm en tout {span} (pluie)")
        if spot.get("_high"):
            reasons += cloud_reasons(spot, m, tis, dur)
        probs = [e[1]["prob"] for e in evals if e[1]["prob"] is not None]
        if probs and max(probs) >= 0.15 and rain_win < 6:
            reasons.append(f"risque d'averse ~{round(max(probs) * 10) * 10} %")
        if any(e[1]["storm"] for e in evals):
            reasons.append("Air très instable : orage possible")
        gmax = max(_nz(e[1]["gust"]) for e in evals)
        if gmax >= 50:
            reasons.append(f"Rafales jusqu'à {gmax:.0f} km/h")
        if (spot["type"] == "littoral" or spot.get("expose")) and max(_nz(e[1]["t2m"]) for e in evals) >= HOT - 1:
            reasons.append(f"Chaud ({max(_nz(e[1]['t2m']) for e in evals):.0f} °C) : partir tôt, beaucoup d'eau")
        if spot["type"] == "mer":
            from . import mer
            reasons += mer.reasons(spot, [e[1] for e in evals])
            if spot.get("mer") == "kite" and any((e[1].get("pens") or {}).get("w", 0) >= 100 for e in evals):
                nogo = True
                reasons.insert(0, "Vent de terre : il pousse vers le large")
                ajust.append(("vent de terre pendant la sortie : il éloigne du bord (kite, wing)", None))

        score = 0.0 if nogo else max(0.0, min(100.0, score))
        k_worst = int(np.argmin(scores))
        pens_mean = {}
        for e in evals:
            for k, v in (e[1].get("pens") or {}).items():
                pens_mean[k] = pens_mean.get(k, 0) + v / dur
        detail = {
            "moyenne": round(mean_s), "pire_h": start + k_worst, "pire": round(min_s),
            "pens_moy": {PEN_LABELS[k]: round(v, 1) for k, v in sorted(pens_mean.items(), key=lambda x: -x[1])},
            "pens_pire": {PEN_LABELS[k]: v for k, v in (evals[k_worst][1].get("pens") or {}).items()},
            "creneau": round(base_score),
            "ajustements": [{"raison": r, "points": v} for r, v in ajust],
            "final": round(score),
        }
        e1 = [e[1] for e in evals]
        mx = lambda k: max((_nz(x.get(k, float("nan"))) for x in e1), default=0.0)  # noqa: E731
        mean = lambda k: float(np.nanmean([x.get(k, float("nan")) for x in e1])) if any(  # noqa: E731
            not math.isnan(x.get(k, float("nan"))) for x in e1) else float("nan")
        probs_all = [x["prob"] for x in e1 if x.get("prob") is not None]
        mesures = {
            "pluie_creneau": round(rain_win, 1), "pluie_max_h": round(mx("rain"), 1),
            "proba_max": None if not probs_all else round(max(probs_all) * 100),
            "rafales_max": round(mx("gust")), "vent_moy": None if math.isnan(mean("ws")) else round(mean("ws")),
            "temp_max": None if math.isnan(mean("t2m")) else round(mx("t2m")),
            "cape_max": round(mx("cape")),
            "pluie_amont_24h": None if p24 is None else round(p24, 1),
            "pluie_amont_sortie": None if up_sum is None else round(up_sum, 1),
            "bassin_1h": None if rs is None else round(rs["h1"], 1),
            "bassin_3h": None if rs is None else round(rs["h3"], 1),
        }
        if spot["type"] == "mer":
            for k, nk in (("hs", "vagues"), ("sw", "houle"), ("per", "periode"), ("dir", "dir_houle")):
                v = mean(k)
                mesures[nk] = None if math.isnan(v) else round(v, 1)
            from . import mer
            rels = [x.get("rel") for x in e1 if x.get("rel")]
            wds = [x["wd"] for x in e1 if x.get("wd") is not None and not math.isnan(x["wd"])]
            mesures["dir_vent"] = round(mer.circ_mean(wds)) if wds else None
            mesures["vent_spot"] = max(set(rels), key=rels.count) if rels else None
            gfs = [x["gf"] for x in e1 if x.get("gf") is not None and not math.isnan(x["gf"])]
            mesures["rafales_rapport"] = round(max(gfs), 2) if gfs else None
        arome_share = sum(m.source[ti] == "AROME" for ti in tis) / dur
        ens_share = sum(m.source[ti] == "ECMWF-ens" for ti in tis) / dur
        cand = {
            "score": round(score),
            "nogo": nogo,
            "start": f"{start}h",
            "end": f"{start + dur}h",
            "reasons": reasons,
            "source": "AROME" if arome_share >= 0.9 else ("mixte" if arome_share > 0 else
                                                          ("ECMWF-ens" if ens_share >= 0.5 else "ECMWF")),
            "hourly": [round(s) for s in scores],
            "detail": detail,
            "mesures": mesures,
        }
        departs.append({"h": start, "s": cand["score"], "r": reasons[:2], **({"nogo": True} if nogo else {})})
        if best is None or cand["score"] > best["score"]:
            best = cand
    if best is None:
        return {"score": None, "nogo": False, "reasons": ["Pas de données"], "source": "—"}
    best["label"] = label(best)
    best["departs"] = departs   # « si je pars à… » : chaque heure de départ possible, note du créneau entier
    best["dur"] = dur
    best["detail"]["jour"] = _day_hours(spot, m, day)
    return best


def cloud_reasons(spot: dict, m: Merged, tis: list[int], dur: int) -> list[str]:
    """Nuage point par point (sommet, col…), avec le nom du point."""
    names = spot.get("_names", {})
    out = []
    for i in spot.get("_obj_high", []):
        sts = [(m.summit_state.get((i, m.times[ti])) or (None,))[0] for ti in tis]
        known = [x for x in sts if x]
        if not known:
            continue
        n_in = sum(x == "nuage" for x in known)
        n_clear = sum(x in ("degage", "mer") for x in known)
        nom = names.get(i, "sommet")
        if n_in:
            out.append(f"{nom} dans le nuage {n_in} h sur {dur}")
        elif n_clear == len(known):
            n_mer = sum(x == "mer" for x in known)
            out.append(f"{nom} au-dessus des nuages" if n_mer == len(known) else
                       f"{nom} dégagé" if n_mer == 0 else f"{nom} dégagé ou au-dessus des nuages")
        else:
            out.append(f"{nom} : nuages partiels ({len(known) - n_clear} h incertaines)")
    return out


def label(r: dict) -> str:
    if r.get("nogo"):
        return "Non"
    s = r["score"]
    return "Top" if s >= 75 else "Bien" if s >= 55 else "Moyen" if s >= 35 else "À éviter"


def _cat(spot: dict) -> str:
    if spot["type"] == "mer":
        return spot.get("mer", "calme")
    return "riviere" if spot["type"] == "riviere" else ("sommet" if spot.get("_high") else "rando")


def top3(results: list[tuple[dict, dict]]) -> list[tuple[dict, dict]]:
    """results = [(spot, eval)] d'un jour. Meilleurs scores, varié : un seul par secteur et par type d'activité."""
    ok = [(s, r) for s, r in results if r.get("score") is not None and not r["nogo"]]
    ok.sort(key=lambda sr: -(sr[1]["score"] + NIVEAU_BONUS.get(sr[0]["niveau"], 0)))
    picked, sectors, cats = [], set(), set()
    for s, r in ok:
        if s["secteur"] in sectors or _cat(s) in cats:
            continue
        picked.append((s, r))
        sectors.add(s["secteur"])
        cats.add(_cat(s))
        if len(picked) == 3:
            break
    return picked


def add_series(m: Merged, series: dict, keys) -> None:
    """Ajoute des séries horaires (T', P) d'une autre source, alignées sur l'axe de temps de m."""
    idx = {t: i for i, t in enumerate(series["times"])}
    for k in keys:
        if k not in series:
            continue
        arr = np.full((len(m.times), series[k].shape[1]), np.nan)
        for i, t in enumerate(m.times):
            if t in idx:
                arr[i] = series[k][idx[t]]
        m.data[k] = arr
