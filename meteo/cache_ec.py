"""Copie des données ECMWF (Open-Meteo) entre deux rapports, pour tenir dans le quota gratuit.

AROME change à chaque rapport (4 runs par jour). ECMWF ne sert qu'au-delà d'AROME (fin de J+1, J+2, J+3)
et un rapport complet coûte environ 2 000 « appels » Open-Meteo (quota gratuit : 10 000 par jour).
On ne recharge donc ECMWF et son ensemble que 2 fois par jour, avec les runs AROME de 6h et 18h UTC
(publiés vers 9h30 et 21h30 heure de Guadeloupe : les runs ECMWF de 0h et 12h UTC sont alors en ligne).
Les deux autres rapports reprennent la copie précédente (gardée dans le cache de GitHub Actions, pas dans le dépôt).
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

FILE = "ecmwf.npz"
MAX_AGE = timedelta(hours=13)
RUNS_FRAIS = (6, 18)   # heures UTC des runs AROME qui déclenchent un rechargement d'ECMWF


def signature(coords: list[tuple[float, float]], n_spots: int, variables) -> str:
    """Empreinte des points et variables demandés : la copie n'est reprise que s'ils sont identiques."""
    h = hashlib.sha1()
    h.update(f"{n_spots}|{','.join(sorted(variables))}|".encode())
    for la, lo in coords:
        h.update(f"{la:.4f},{lo:.4f};".encode())
    return h.hexdigest()[:16]


def _times(ts) -> np.ndarray:
    return np.array([t.isoformat() for t in ts])


def _untimes(a) -> list[datetime]:
    return [datetime.fromisoformat(str(x)) for x in a]


def save(folder: Path, sig: str, ec: dict | None, ens: dict | None, now: datetime,
         run: datetime | None = None) -> bool:
    """Écrit la copie (seulement si ECMWF a répondu en entier)."""
    if not ec or ec.get("n_missing"):
        return False
    folder.mkdir(parents=True, exist_ok=True)
    arrays = {"ec_times": _times(ec["times"])}
    keys = [k for k, v in ec.items() if isinstance(v, np.ndarray)]
    for k in keys:
        arrays[f"ec_{k}"] = ec[k].astype(np.float32)
    meta = {"sig": sig, "fetched": now.isoformat(), "arome_run": run.isoformat() if run else None,
            "ec_model": ec["model"], "ec_keys": keys, "ens": bool(ens)}
    if ens:
        arrays["ens_times"] = _times(ens["times"])
        arrays["ens_precip"] = ens["precip_ens"].astype(np.float32)
        meta.update({"ens_model": ens["model"], "ens_members": ens["n_members"]})
    arrays["meta"] = np.array(json.dumps(meta))
    tmp = folder / (FILE + ".tmp.npz")
    np.savez_compressed(tmp, **arrays)
    tmp.replace(folder / FILE)
    log.info("Copie ECMWF écrite (%.1f Mo)", (folder / FILE).stat().st_size / 1e6)
    return True


def load(folder: Path | None) -> tuple[dict | None, dict | None, dict | None]:
    """(ec, ens, meta) depuis la copie, ou (None, None, None)."""
    if not folder or not (folder / FILE).exists():
        return None, None, None
    try:
        with np.load(folder / FILE, allow_pickle=False) as z:
            meta = json.loads(str(z["meta"]))
            ec = {"times": _untimes(z["ec_times"]), "model": meta["ec_model"], "n_missing": 0}
            for k in meta["ec_keys"]:
                ec[k] = z[f"ec_{k}"].astype(float)
            ens = None
            if meta.get("ens"):
                ens = {"times": _untimes(z["ens_times"]), "model": meta["ens_model"],
                       "precip_ens": z["ens_precip"].astype(float), "n_members": meta["ens_members"]}
        return ec, ens, meta
    except (OSError, ValueError, KeyError) as e:
        log.warning("Copie ECMWF illisible (%s) : rechargement", e)
        return None, None, None


def decide(meta: dict | None, sig: str, run: datetime | None, now: datetime, force: bool = False) -> str | None:
    """Raison de recharger ECMWF, ou None pour reprendre la copie."""
    if force:
        return "rechargement demandé"
    if meta is None:
        return "pas de copie"
    if meta.get("sig") != sig:
        return "points ou variables changés"
    age = now - datetime.fromisoformat(meta["fetched"])
    if age > MAX_AGE:
        return f"copie de {age.total_seconds() / 3600:.0f} h"
    if run is None:
        return "AROME absent : ECMWF porte tout le rapport"
    if run.hour in RUNS_FRAIS and meta.get("arome_run") != run.isoformat():
        return f"run AROME de {run.hour}h UTC : rafraîchissement biquotidien"
    return None


def age_txt(meta: dict, now: datetime) -> str:
    h = (now - datetime.fromisoformat(meta["fetched"])).total_seconds() / 3600
    return f"{h:.0f} h"


def fetched_at(meta: dict | None) -> datetime | None:
    return datetime.fromisoformat(meta["fetched"]) if meta else None

