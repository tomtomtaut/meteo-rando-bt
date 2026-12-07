"""Garde-fou lancé chaque heure par GitHub : faut-il calculer un nouveau rapport ?

Oui si :
- lancement manuel (gh workflow run, bouton « Run workflow ») ;
- Météo-France a publié un run AROME plus récent que celui du rapport en ligne ;
- le rapport en ligne a plus de 12 h (AROME en panne : on rafraîchit quand même ECMWF et les vagues) ;
- le rapport en ligne est illisible.
Sinon on s'arrête là : aucun appel à Open-Meteo, aucun commit. Bibliothèque standard seulement
(pas d'installation), quelques secondes.

Écrit go=true|false dans $GITHUB_OUTPUT et la raison dans le résumé du run.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

# Même adresse que meteo/arome.py (vérifié par les tests)
BASE = "https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net/pnt"
PAQUETS = ("SP1", "SP2")
MAX_AGE = timedelta(hours=12)


def url(run: datetime, paquet: str, h: int) -> str:
    r = f"{run:%Y-%m-%dT%H}:00:00Z"
    return f"{BASE}/{r}/arome-om/ANTIL/0025/{paquet}/arome-om-ANTIL__0025__{paquet}__{h:03d}H__{r}.grib2"


def exists(u: str) -> bool:
    try:
        req = urllib.request.Request(u, method="HEAD")
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def latest_run(now: datetime) -> datetime | None:
    """Run AROME le plus récent publié jusqu'à +36 h au moins (même règle que arome.find_run)."""
    latest = now.replace(minute=0, second=0, microsecond=0)
    latest -= timedelta(hours=latest.hour % 3)
    for k in range(12):
        run = latest - timedelta(hours=3 * k)
        if all(exists(url(run, p, 36)) for p in PAQUETS):
            return run
    return None


def etat_url() -> str | None:
    if os.environ.get("ETAT_URL"):
        return os.environ["ETAT_URL"]
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" not in repo:
        return None
    owner, name = repo.split("/", 1)
    return f"https://{owner.lower()}.github.io/{name}/etat.json"


def online(u: str | None) -> dict | None:
    if not u:
        return None
    try:
        if u.startswith("http"):
            req = urllib.request.Request(u, headers={"Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        with open(u, encoding="utf-8") as f:
            return json.load(f)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def decide(event: str, now: datetime, etat: dict | None, find=latest_run) -> tuple[bool, str]:
    if event != "schedule":
        return True, f"lancement {event or 'manuel'}"
    if not etat or not etat.get("genere_utc"):
        return True, "rapport en ligne illisible"
    age = now - datetime.fromisoformat(etat["genere_utc"])
    if age > MAX_AGE:
        return True, f"rapport en ligne vieux de {age.total_seconds() / 3600:.0f} h"
    run = find(now)
    if run is None:
        return False, "aucun run AROME publié trouvé ; rapport en ligne de moins de 12 h"
    done = datetime.fromisoformat(etat["arome_run"]) if etat.get("arome_run") else None
    if done is None or run > done:
        return True, f"nouveau run AROME : {run:%d/%m %Hh} UTC (en ligne : {f'{done:%d/%m %Hh} UTC' if done else 'aucun'})"
    return False, f"rien de nouveau : le run AROME {run:%d/%m %Hh} UTC est déjà en ligne"


def main() -> int:
    now = datetime.now(timezone.utc)
    event = os.environ.get("GITHUB_EVENT_NAME", "manuel")
    go, why = decide(event, now, online(etat_url()))
    print(("→ calcul du rapport : " if go else "→ pas de rapport : ") + why)
    for var, text in (("GITHUB_OUTPUT", f"go={'true' if go else 'false'}\n"),
                      ("GITHUB_STEP_SUMMARY", f"{'Calcul du rapport' if go else 'Pas de rapport'} : {why}\n")):
        if os.environ.get(var):
            with open(os.environ[var], "a", encoding="utf-8") as f:
                f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
