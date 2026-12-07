"""Correction du relief pour la pluie ECMWF au-delà d'AROME (J+2 après-midi, J+3).

ECMWF (9 km, et 25 km pour l'ensemble) aplatit la Basse-Terre et la Dominique : la pluie de relief disparaît,
et le dernier jour paraît plus sec qu'il ne sera. Sur les heures où AROME (2,5 km) et ECMWF se recouvrent,
on compare leurs cumuls point par point ; le rapport AROME ÷ ECMWF, moyenné sur les derniers rapports
(moyenne glissante, poids 0,95 à chaque rapport : 4 rapports par jour, soit environ 5 jours), multiplie ensuite la pluie ECMWF là où
AROME ne va plus. C'est le principe des corrections de biais des centres de prévision, avec AROME comme
référence locale à la place des pluviomètres.
"""

from __future__ import annotations

import json
import logging
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

ALPHA = 0.95         # poids de l'historique à chaque rapport (4 par jour → mémoire d'environ 5 jours)
C_MM = 5.0           # mm ajoutés en haut et en bas du rapport : évite les rapports absurdes par temps sec
F_MIN, F_MAX = 0.5, 4.0


def _key(c: tuple[float, float]) -> str:
    return f"{c[0]:.4f},{c[1]:.4f}"


def run_sums(ar: dict | None, ec: dict | None, ens: dict | None, n: int) -> np.ndarray:
    """Cumuls du rapport sur les heures communes : (n, 4) = [AROME, ECMWF] puis [AROME, moyenne ensemble]."""
    out = np.zeros((n, 4))
    if not ar or "precip" not in ar or not ec or "precip" not in ec:
        return out
    ie = {t: i for i, t in enumerate(ec["times"])}
    ien = {t: i for i, t in enumerate(ens["times"])} if ens else {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for k, t in enumerate(ar["times"]):
            a = ar["precip"][k]
            if np.all(np.isnan(a)) or t not in ie:
                continue
            e = ec["precip"][ie[t]]
            ok = ~np.isnan(a) & ~np.isnan(e)
            out[ok, 0] += a[ok]
            out[ok, 1] += e[ok]
            if t in ien:
                en = np.nanmean(ens["precip_ens"][ien[t]], axis=1)
                ok2 = ~np.isnan(a) & ~np.isnan(en)
                out[ok2, 2] += a[ok2]
                out[ok2, 3] += en[ok2]
    return out


def update(path: Path | None, coords: list[tuple[float, float]], sums: np.ndarray) -> tuple[np.ndarray, dict]:
    """Ajoute les cumuls du rapport à la moyenne glissante (fichier archivé) et renvoie les cumuls à jour."""
    store = {"points": {}, "n": 0}
    if path and path.exists():
        try:
            store = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as e:
            log.warning("Correction du relief : fichier illisible (%s), on repart de zéro", e)
    pts = store.get("points", {})
    acc = np.zeros_like(sums)
    if not np.any(sums):
        # pas d'heures communes (AROME ou ECMWF absent) : on garde l'historique tel quel, sans le faire vieillir
        for i, c in enumerate(coords):
            acc[i] = np.array(pts.get(_key(c), [0, 0, 0, 0]), dtype=float)
        log.info("Correction du relief : pas d'heures communes AROME/ECMWF ce rapport, historique inchangé")
        return acc, store
    for i, c in enumerate(coords):
        old = np.array(pts.get(_key(c), [0, 0, 0, 0]), dtype=float)
        acc[i] = ALPHA * old + sums[i]
        pts[_key(c)] = [round(float(x), 1) for x in acc[i]]
    store = {"maj": datetime.now(timezone.utc).isoformat(), "n": store.get("n", 0) + 1, "points": pts,
             "_info": "cumuls de pluie (mm) sur les heures communes : AROME, ECMWF, AROME, moyenne de l'ensemble ECMWF ; "
                      f"moyenne glissante (poids {ALPHA})"}
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    return acc, store


def factors(acc: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Facteurs multiplicatifs (HRES, ensemble) par point, bornés."""
    f_h = np.clip((acc[:, 0] + C_MM) / (acc[:, 1] + C_MM), F_MIN, F_MAX)
    has_en = acc[:, 3] > 0
    f_en = np.where(has_en, np.clip((acc[:, 2] + C_MM) / (acc[:, 3] + C_MM), F_MIN, F_MAX), f_h)
    return f_h, f_en


def apply(m, f_h: np.ndarray, f_en: np.ndarray) -> int:
    """Multiplie la pluie ECMWF (et ses scénarios) aux heures sans AROME. Renvoie le nombre d'heures corrigées."""
    n = 0
    pe = m.data.get("precip_ens")
    for ti, src in enumerate(m.source):
        if src == "AROME":
            continue
        n += 1
        m.data["precip"][ti] *= f_h
        if pe is None:
            continue
        if src == "ECMWF-ens":
            pe[ti] *= f_en[:, None]
        else:
            pe[ti, :, 0] *= f_h
    return n
