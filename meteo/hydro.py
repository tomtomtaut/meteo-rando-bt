"""Niveau mesuré des rivières : stations de la DEAL Guadeloupe, via l'API Hub'Eau (données ouvertes).

Hub'Eau garde environ un mois de mesures « temps réel » (pas de 5 min, hauteur d'eau H en mm). On compare la
dernière mesure à ce mois-là (percentiles) et on regarde si la rivière monte. Rien n'est inventé : si une station
ne transmet plus, on le dit.
"""

from __future__ import annotations

import bisect
import logging
import math
from datetime import datetime, timedelta, timezone

import numpy as np
import requests

log = logging.getLogger(__name__)

API = "https://hubeau.eaufrance.fr/api/v2/hydrometrie/observations_tr"
FICHE = "https://www.hydro.eaufrance.fr/stationhydro/{code}/fiche"

# code station → (nom court, rivière, lat, lon)
STATIONS = {
    "1011000101": ("Barbotteau (Petit-Bourg)", "Grande Rivière à Goyaves", 16.189402, -61.658990),
    "1015000101": ("Maison de la Forêt (Petit-Bourg)", "Rivière Bras-David", 16.175998, -61.693200),
    "1025000101": ("La Boucan (Sainte-Rose)", "Grande Rivière à Goyaves", 16.279712, -61.668130),
    "1040000101": ("Ravine Bleue (Sainte-Rose)", "Rivière Moustique (Sainte-Rose)", 16.293870, -61.717770),
    "1110000101": ("Prise d'eau Trianon (Petit-Bourg)", "Rivière Moustique (Petit-Bourg)", 16.157807, -61.627789),
    "1120000101": ("La Digue (Capesterre-Belle-Eau)", "Grande Rivière de Capesterre", 16.071665, -61.609381),
    "1131000101": ("Pont RD (Trois-Rivières)", "Rivière Grande Anse", 15.963212, -61.659512),
    "1212000101": ("Baillif", "Rivière des Pères", 16.010760, -61.739270),
    "1221000101": ("Prise d'eau Barthole (Vieux-Habitants)", "Grande Rivière de Vieux-Habitants", 16.086609, -61.725164),
    "1227000101": ("Pont RD (Bouillante)", "Rivière Lostau", 16.162252, -61.765615),
    "1232000102": ("Pointe-Noire", "Rivière de Petite-Plaine", 16.224317, -61.776039),
}

STALE_H = 3          # au-delà, la mesure est « ancienne » : on l'affiche mais on ne conclut pas
MIN_DAYS = 7         # historique minimal pour comparer à « l'habituel »
HIGH_PCTL = 90       # au-dessus de 90 % des mesures du dernier mois : rivière haute (seuil validé)
RISE_30MIN = 50      # mm : montée d'au moins 5 cm en 30 min (seuil validé)


def _get(code: str, size: int = 5000, max_pages: int = 4) -> list[tuple[datetime, float]]:
    """Tout l'historique disponible (environ un mois), page par page (Hub'Eau répond 206 tant qu'il en reste)."""
    url, params, out = API, {"code_entite": code, "grandeur_hydro": "H", "size": size, "sort": "desc",
                             "fields": "date_obs,resultat_obs"}, []
    for _ in range(max_pages):
        r = requests.get(url, params=params, timeout=60)
        r.raise_for_status()
        js = r.json()
        for d in js.get("data", []):
            v = d.get("resultat_obs")
            if v is None:
                continue
            out.append((datetime.fromisoformat(d["date_obs"].replace("Z", "+00:00")), float(v)))
        url, params = js.get("next"), None
        if not url:
            break
    return sorted(set(out))


def _at(series, t: datetime, tol_min: int = 12) -> float | None:
    """Mesure la plus proche de t (à tol_min minutes près). series est triée."""
    i = bisect.bisect_left(series, (t, -math.inf))
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(series):
            dt = abs((series[j][0] - t).total_seconds()) / 60
            if dt <= tol_min and (best is None or dt < best[0]):
                best = (dt, series[j][1])
    return None if best is None else best[1]


def state(series: list[tuple[datetime, float]], now: datetime) -> dict:
    """Résumé d'une série de hauteurs (mm) : dernière mesure, habituel du mois, tendance, état."""
    if not series:
        return {"ok": False}
    t_last, h = series[-1]
    age_h = (now - t_last).total_seconds() / 3600
    vals = np.array([v for _, v in series])
    span_d = (t_last - series[0][0]).total_seconds() / 86400
    out = {"ok": True, "t": t_last.isoformat(), "age_h": round(age_h, 1), "h": round(h),
           "jours": round(span_d, 1)}
    if span_d >= MIN_DAYS:
        for q in (50, 75, HIGH_PCTL):
            out[f"p{q}"] = round(float(np.percentile(vals, q)))
        out["max"] = round(float(vals.max()))
    h30, h60 = _at(series, t_last - timedelta(minutes=30)), _at(series, t_last - timedelta(minutes=60))
    out["d30"] = None if h30 is None else round(h - h30)
    out["d60"] = None if h60 is None else round(h - h60)
    out.update(classify(out))
    # Série horaire des 48 dernières heures, pour le mini-graphique
    serie = []
    t0 = t_last.replace(minute=0, second=0, microsecond=0) - timedelta(hours=47)
    for k in range(48):
        v = _at(series, t0 + timedelta(hours=k), tol_min=10)
        serie.append(None if v is None else round(v))
    out["serie48"] = serie
    out["serie48_t0"] = t0.isoformat()
    return out


def classify(st: dict) -> dict:
    """État lisible + alerte. Même règle que dans l'app (qui la réapplique sur la mesure en direct)."""
    if not st.get("ok"):
        return {"etat": "indisponible", "tendance": None, "alerte": False}
    p75, p90 = st.get("p75"), st.get(f"p{HIGH_PCTL}")
    h, d30, d60 = st["h"], st.get("d30"), st.get("d60")
    if p90 is None:
        etat = "historique trop court"
    elif h >= p90:
        etat = "haute"
    elif h >= p75:
        etat = "un peu haute"
    else:
        etat = "habituelle"
    if d30 is not None and d30 >= RISE_30MIN:
        tend = "monte vite"
    elif d60 is not None and d60 >= 20:
        tend = "monte"
    elif d60 is not None and d60 <= -20:
        tend = "baisse"
    else:
        tend = "stable"
    fresh = st["age_h"] <= STALE_H
    alerte = fresh and (etat == "haute" or tend == "monte vite")
    return {"etat": etat, "tendance": tend, "alerte": alerte, "fraiche": fresh}


def fetch(codes: set[str], now: datetime | None = None) -> dict[str, dict]:
    """État de chaque station demandée. Une station qui ne répond pas est marquée indisponible."""
    now = now or datetime.now(timezone.utc)
    out = {}
    for code in sorted(codes):
        meta = STATIONS.get(code)
        if not meta:
            continue
        try:
            st = state(_get(code), now)
        except (requests.RequestException, ValueError, KeyError) as e:
            log.warning("Hub'Eau %s indisponible : %s", code, e)
            st = {"ok": False, **classify({})}
        st.update({"code": code, "nom": meta[0], "riviere": meta[1], "fiche": FICHE.format(code=code)})
        out[code] = st
        log.info("Station %s (%s) : %s, %s, mesure il y a %s h", code, meta[1], st.get("etat"), st.get("tendance"),
                 st.get("age_h"))
    return out


def pick(spot: dict, stations: dict[str, dict]) -> dict | None:
    """Station à afficher pour une activité : la principale si elle transmet, sinon la station de secours."""
    s1, s2 = spot.get("station"), spot.get("station2")
    a, b = stations.get(s1 or ""), stations.get(s2 or "")
    if a and a.get("ok") and a.get("fraiche"):
        return {"code": s1, "lien": spot.get("station_lien", "rivière voisine")}
    if b and b.get("ok") and b.get("fraiche"):
        return {"code": s2, "lien": spot.get("station2_lien", "rivière voisine")}
    if a:
        return {"code": s1, "lien": spot.get("station_lien", "rivière voisine")}
    return None
