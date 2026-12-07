"""Rapport : quelles activités faire dans les 3 prochains jours, et quand voir les sommets dégagés
(lever, journée, coucher). Calculé après chaque run AROME publié (4 par jour, voir garde.py).

Usage : python run.py --out site [--history history] [--cache .cache/ecmwf] [--ecmwf auto|frais]
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from meteo import (app, arome, avis, cache_ec, ecmwf, everesting, grid, hydro, lecture, marine, parc, relief, render, scoring,
                   situation, sommets, webcams)

log = logging.getLogger("rapport")
ROOT = Path(__file__).parent


def clean(x):
    """JSON valide pour un navigateur : NaN et infinis deviennent null."""
    if isinstance(x, float):
        return None if (x != x or x in (float("inf"), float("-inf"))) else x
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, np.generic):
        return clean(x.item())
    return x


class Points:
    """Liste dédupliquée des points où on lit la météo."""

    def __init__(self):
        self.coords, self.alts, self._idx = [], [], {}

    def add(self, p: dict) -> int:
        key = (round(p["lat"], 4), round(p["lon"], 4))
        if key not in self._idx:
            self._idx[key] = len(self.coords)
            self.coords.append(key)
            self.alts.append(p.get("alt", 0))
        return self._idx[key]


# Deux zones : la Guadeloupe (et ses îles) et la Dominique, chacune avec ses points en mer
ZONES = {
    "gp": {"nom": "Guadeloupe", "est": "est", "ouest": "ouest", "au_vent": "au_vent", "mer_est": "mer_est",
           "relief": "Basse-Terre", "ref": ("la Soufrière", 1467)},
    "dm": {"nom": "Dominique", "est": "est_dm", "ouest": "ouest_dm", "au_vent": "au_vent_dm", "mer_est": "mer_est_dm",
           "relief": "Dominique", "ref": ("le Morne Diablotins", 1447)},
}
DM_LAT = 15.75   # au sud de cette latitude : Dominique


# Météo-France publie chaque run AROME Outre-Mer 7h30 après son heure de départ (doc. AROME-OM)
PUB_DELAY = timedelta(hours=7, minutes=30)
RUN_STEP = timedelta(hours=6)


def maj_info(now: datetime, run: datetime | None, ec_time: datetime | None, ec_frais: bool, used: float) -> dict:
    """Heures utiles pour juger de la fraîcheur du rapport (affichées dans l'app, archivées)."""
    pub = run + PUB_DELAY if run else None
    base = run or now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=now.hour % 6 + 12)
    nxt = base + PUB_DELAY
    while nxt <= now:
        nxt += RUN_STEP
    return {"genere_utc": now.isoformat(), "arome_run": run.isoformat() if run else None,
            "arome_publie": pub.isoformat() if pub else None,
            "ecart_min": round((now - pub).total_seconds() / 60) if pub else None,
            "prochaine_publication": nxt.isoformat(),
            "ecmwf_utc": ec_time.isoformat() if ec_time else None, "ecmwf_frais": ec_frais,
            "appels_open_meteo": round(used), "declencheur": os.environ.get("GITHUB_EVENT_NAME", "local")}


def zone_of(lat: float) -> str:
    return "dm" if lat < DM_LAT else "gp"


def load_config(treks: list[dict] | None = None):
    cfg = json.loads((ROOT / "spots.json").read_text(encoding="utf-8"))
    # Itinéraires officiels du Parc national : fusionnés avec la liste personnelle
    cfg["spots"], cfg["_parc"] = parc.merge(cfg["spots"], treks or [], hydro.STATIONS)
    pts = Points()
    for spot in cfg["spots"]:
        spot["_obj"], spot["_all"], spot["_obj_high"] = [], [], []
        spot["_high"] = spot["type"] == "sommet" or (
            spot["type"] == "itinerance" and max(p["alt"] for p in spot["points"]) >= 900)
        for p in spot["points"]:
            i = pts.add(p)
            spot["_all"].append(i)
            if p["role"] == "objectif":
                spot["_obj"].append(i)
                if spot["_high"] and p["alt"] >= 700:
                    spot["_obj_high"].append(i)
                    spot.setdefault("_names", {})[i] = f"{p['nom']} ({p['alt']} m)"
    for s in cfg.get("sommets", []):
        s["_i"] = pts.add(s)
    som = next((s for s in cfg.get("sommets", []) if s["nom"] == "La Soufrière"), None)
    cfg["_ever"] = ([pts.add(p) for p in everesting.POINTS] + [som["_i"]], som["_i"]) if som else None
    hz = cfg.get("horizons", {})
    idx_h = {k: pts.add(v) for k, v in hz.items() if isinstance(v, dict)}
    return cfg, pts, idx_h


def high_points(cfg, pts) -> dict[int, float]:
    """Points d'altitude (≥ 700 m) dont on calcule l'état : sommets + objectifs des sorties en altitude."""
    out = {s["_i"]: s["alt"] for s in cfg.get("sommets", [])}
    for spot in cfg["spots"]:
        for p in spot["points"]:
            i = pts.add(p)
            if i in spot["_obj_high"]:
                out[i] = p["alt"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--history", default=None, help="dossier où archiver les scores du jour")
    ap.add_argument("--cache", default=None, help="dossier de la copie ECMWF entre deux rapports")
    ap.add_argument("--ecmwf", choices=("auto", "frais"), default="auto",
                    help="auto : ECMWF rechargé 2 fois par jour, sinon copie ; frais : toujours rechargé")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    now = datetime.now(timezone.utc)
    hist = Path(args.history) if args.history else None
    treks = parc.fetch(hist / "parc.json" if hist else None)
    cfg, pts, idx_h = load_config(treks)
    n_spots = len(pts.coords)
    grid_cells = grid.cells()
    grid_idx = [pts.add({**c, "alt": 0}) for c in grid_cells]
    n = len(pts.coords)
    log.info("%d points d'activités + %d mailles de grille", n_spots, len(grid_cells))
    warnings, debug = [], {"points": [{"lat": la, "lon": lo, "alt": a} for (la, lo), a in zip(pts.coords, pts.alts)]}

    # Run AROME le plus récent (il décide aussi si ECMWF doit être rechargé)
    found, arome_err = None, None
    try:
        found = arome.find_run(now)
    except Exception as e:  # noqa: BLE001
        log.exception("Recherche du run AROME en échec")
        arome_err = e

    # ECMWF : rechargé 2 fois par jour (quota Open-Meteo), sinon copie du rapport précédent
    cache_dir = Path(args.cache) if args.cache else None
    sig = cache_ec.signature(pts.coords, n_spots, ecmwf.VARS)
    c_ec, c_ens, c_meta = cache_ec.load(cache_dir)
    why = cache_ec.decide(c_meta, sig, found[0] if found else None, now, force=args.ecmwf == "frais")
    ec_frais, ec_saved, ec_time = why is not None, False, now
    if why:
        log.info("ECMWF rechargé (%s)", why)
        # Priorité : activités, puis grille Guadeloupe, puis grille Dominique (si Open-Meteo refuse
        # la fin des paquets, c'est le moins utile qui manque)
        order = sorted(range(n), key=lambda i: (i >= n_spots, zone_of(pts.coords[i][0]) == "dm"))
        ec = ecmwf.fetch(pts.coords, pts.alts, order=order)
        ens = ecmwf.fetch_ensemble(pts.coords[:n_spots],  # ensemble sur les activités seulement (volume)
                                   hist / "calibration" / "ens_cases.json" if hist else None)
        if cache_dir:
            ec_saved = cache_ec.save(cache_dir, sig, ec, ens, now, found[0] if found else None)
        if ec is None and c_ec is not None and c_meta.get("sig") == sig \
                and now - cache_ec.fetched_at(c_meta) < 2 * cache_ec.MAX_AGE:
            ec, ens, ec_frais, ec_time = c_ec, c_ens, False, cache_ec.fetched_at(c_meta)
            warnings.append(f"ECMWF (Open-Meteo) indisponible : copie de {cache_ec.age_txt(c_meta, now)} reprise.")
    else:
        ec, ens, ec_time = c_ec, c_ens, cache_ec.fetched_at(c_meta)
        log.info("ECMWF : copie de %s reprise (rechargée avec les runs AROME de 6h et 18h UTC)",
                 cache_ec.age_txt(c_meta, now))
    if ec is None:
        warnings.append("ECMWF (Open-Meteo) indisponible : les heures au-delà d'AROME ne sont pas calculées.")
    elif ec.get("n_missing"):
        warnings.append(f"ECMWF (Open-Meteo) partiel : {ec['n_missing']} points sur {n} sans données "
                        "au-delà d'AROME (limite de débit).")
    if ens is not None:
        full = np.full(ens["precip_ens"].shape[:1] + (n,) + ens["precip_ens"].shape[2:], np.nan)
        full[:, :n_spots] = ens["precip_ens"]
        ens = {**ens, "precip_ens": full}
    else:
        warnings.append("Ensemble ECMWF indisponible : au-delà d'AROME, pluie en un seul scénario (pas de probabilité).")
    som0 = cfg.get("sommets", [{}])[0]
    dust = ecmwf.fetch_dust(som0.get("lat", 16.04), som0.get("lon", -61.66))
    debug.update({"ensemble": ens and {"model": ens["model"], "membres": ens["n_members"]},
                  "poussieres": dust is not None,
                  "ecmwf_copie": {"recharge": why, "date": ec_time.isoformat() if ec else None}})

    ar, ar_lag, profiles, run_txt = None, None, {}, "AROME indisponible"
    try:
        if arome_err is not None:
            raise arome_err
        if found:
            run, hmax = found
            results, inventory, grid_info = arome.download(run, hmax, pts.coords)
            ar = arome.to_series(run, hmax, results, inventory, n)
            end_local = (run + timedelta(hours=hmax)).astimezone(scoring.TZ)
            run_txt = (f"AROME Antilles run {run:%d/%m %Hh} UTC (jusqu'à {render.fdate(end_local.date())} "
                       f"{end_local.hour}h)")
            debug.update({"run": run.isoformat(), "hmax": hmax, "keys": ar["keys"], "precip_mode": ar.get("precip_mode"),
                          "inventory": inventory, "grid": grid_info, "files_read": len(results)})
            missing = [k for k in ("precip", "lcc", "rh", "gust") if k not in ar]
            if missing:
                warnings.append(f"Champs AROME non trouvés : {', '.join(missing)} (remplacés par ECMWF).")

            # Run précédent (pluie seulement) : « ensemble décalé », 2 scénarios AROME au lieu d'un
            try:
                prev = arome.find_run(now, before=run, paquets=("SP1",))
                if prev:
                    run2, hmax2 = prev
                    res2, inv2, _ = arome.download(run2, hmax2, pts.coords, paquets=("SP1",))
                    ar_lag = arome.to_series(run2, hmax2, res2, inv2, n)
                    debug["run_precedent"] = run2.isoformat()
                    run_txt += f" + run précédent {run2:%d/%m %Hh} UTC pour la pluie"
            except Exception as e:  # noqa: BLE001
                log.exception("Run précédent en échec")
                warnings.append(f"Run AROME précédent non lu ({e.__class__.__name__}) : probabilités sur un seul run.")

            # Profils verticaux, seulement aux heures de jour (lever → coucher)
            hours = [h for h in range(0, hmax + 1)
                     if sommets.FIRST_H - 1 <= (run + timedelta(hours=h)).astimezone(scoring.TZ).hour <= sommets.LAST_H]
            try:
                res_p, inv_p, _ = arome.download(run, hmax, pts.coords, paquets=arome.PAQUETS_PROFIL, hours=hours)
                pr = arome.to_profiles(run, res_p, inv_p, hours, n)
                profiles = pr["profiles"]
                debug.update({"inventory_profil": inv_p, "profil_niveaux": pr["used"], "profil_heures": len(profiles)})
                if not profiles:
                    warnings.append("Profils verticaux AROME non lus : état des sommets estimé depuis la surface.")
            except Exception as e:  # noqa: BLE001
                log.exception("Profils AROME en échec")
                warnings.append(f"Profils verticaux AROME en échec ({e.__class__.__name__}).")
        else:
            warnings.append("Aucun run AROME récent publié : prévision ECMWF seule, moins précise sur le relief.")
    except Exception as e:  # noqa: BLE001 — le rapport doit sortir même sans AROME
        log.exception("AROME en échec")
        warnings.append(f"AROME en échec ({e.__class__.__name__}) : prévision ECMWF seule.")

    debug["runs_publies"] = arome.AVAILABILITY
    ec_age = "" if not ec or ec_frais else f", copie de {(now - ec_time).total_seconds() / 3600:.0f} h"
    sources = run_txt + (f" · au-delà : {ec['model']}{ec_age}" if ec else "") + (
        f" et ensemble {ens['model']} ({ens['n_members']} scénarios)" if ens else "") + " (Open-Meteo)"
    merged = scoring.merge(ar, ec, n, arome_lag=ar_lag, ens=ens)
    # Correction du relief pour la pluie ECMWF au-delà d'AROME (apprise sur les heures communes des derniers rapports)
    acc, rstore = relief.update(hist / "calibration" / "relief.json" if hist else None, pts.coords,
                                relief.run_sums(ar, ec, ens, n))
    f_rel_h, f_rel_en = relief.factors(acc)
    n_corr = relief.apply(merged, f_rel_h, f_rel_en)
    bt = [i for s in cfg["spots"] if s.get("ile") == "Basse-Terre" for i in s["_all"]]
    rel_bt = float(np.median(f_rel_en[bt])) if bt else 1.0
    log.info("Relief : pluie ECMWF corrigée sur %d heures, facteur médian Basse-Terre ×%.2f (%d rapports)",
             n_corr, rel_bt, rstore.get("n", 0))
    debug["relief"] = {"facteur_median_basse_terre": round(rel_bt, 2), "rapports": rstore.get("n", 0)}

    # Mer : vagues aux points en mer (activités, cases, références au large)
    sea_idx = sorted({i for s in cfg["spots"] if s["type"] == "mer" for i in s["_obj"]}
                     | {i for c, i in zip(grid_cells, grid_idx) if c["kind"] == "mer"}
                     | {idx_h[k] for k in ("mer_est", "mer_nord", "mer_est_dm") if k in idx_h})
    sea = marine.fetch([pts.coords[i] for i in sea_idx]) if sea_idx else None
    if sea:
        full = {"times": sea["times"]}
        for k in ("hs", "sw", "per", "dir"):
            arr = np.full((len(sea["times"]), n), np.nan)
            arr[:, sea_idx] = sea[k]
            full[k] = arr
        scoring.add_series(merged, full, ("hs", "sw", "per", "dir"))
        sources += " · vagues : Open-Meteo Marine"
    else:
        warnings.append("Modèle de vagues indisponible : activités en mer non notées.")
    debug["mer_points"] = len(sea_idx)
    # état « dans le nuage » : sommets + objectifs en altitude à leur altitude réelle,
    # mailles de la grille à l'altitude de leur relief (lissé) dans le modèle
    grid_alts = [grid.model_altitude(merged, i) for i in grid_idx]
    pts_alt = high_points(cfg, pts)
    for i, a in zip(grid_idx, grid_alts):
        pts_alt.setdefault(i, (0 if np.isnan(a) else a) + 20)
    # couche nuageuse lue en amont de chaque île : à l'est de la Guadeloupe, à l'est de la Dominique
    merged.summit_state = {}
    for z, Z in ZONES.items():
        sub = {i: a for i, a in pts_alt.items() if zone_of(pts.coords[i][0]) == z}
        merged.summit_state.update(sommets.compute_states(sub, profiles, merged, idx_h.get(Z["au_vent"]), idx_h.get(Z["est"])))

    local = now.astimezone(scoring.TZ)
    today = local.date()
    # Avant 15h, le rapport couvre aujourd'hui (heures restantes), demain, après-demain ;
    # le rapport du soir couvre les 3 jours suivants.
    first = 0 if local.hour < 15 else 1
    names = {0: "Aujourd'hui", 1: "Demain", 2: "Après-demain", 3: "Dans 3 jours"}
    days = []
    for k in range(first, first + 3):
        d = today + timedelta(days=k)
        # Aujourd'hui : on calcule aussi les heures déjà passées (affichées, marquées « passé »)
        all_ = [(s, scoring.evaluate_day(s, merged, d)) for s in cfg["spots"]]
        if k == 0:
            for _, r_ in all_:
                if r_.get("end") and int(r_["end"].rstrip("h")) <= local.hour:
                    r_["passe"] = True
        for s_, r_ in all_:
            if (s_.get("officiel") or {}).get("impraticable"):
                r_.update({"score": 0, "label": "Non", "nogo": True})
                r_["reasons"] = ["Fermé : itinéraire impraticable selon le Parc national"] + list(r_.get("reasons") or [])
                r_["departs"] = [{**x, "s": 0, "nogo": True} for x in r_.get("departs") or []]
            r_["lecture"] = lecture.lines(s_, r_)
        zones = {}
        for z, Z in ZONES.items():
            zones[z] = {
                "top": scoring.top3([(s_, r_) for s_, r_ in all_ if s_.get("zone", "gp") == z]),
                "situation": situation.day_situation(d, profiles, idx_h.get(Z["est"]), merged, idx_h.get(Z["est"]),
                                                     summit_alt=Z["ref"][1], dust=dust, summit_name=Z["ref"][0]),
            }
        som_days = []
        for s_ in cfg.get("sommets", []):
            Z = ZONES[s_.get("zone", "gp")]
            x = sommets.day_summary(s_, s_["_i"], merged.summit_state, merged, d, idx_h.get(Z["est"]), idx_h.get(Z["ouest"]))
            x["zone"] = s_.get("zone", "gp")
            som_days.append(x)
        days.append({
            "date": d.isoformat(),
            "title": f"{names[k]} · {render.fdate(d)}",
            "short": render.fdate(d).split(" ")[0][:3] + f". {d.day}",
            "all": all_,
            "zones": zones,
            "couverture": render.coverage(merged, d),
            "tendance": not any(merged.source[merged.index[t]] == "AROME"
                                for h in range(6, 19)
                                if (t := datetime(d.year, d.month, d.day, h, tzinfo=scoring.TZ).astimezone(timezone.utc))
                                in merged.index),
            "sommets": som_days,
        })
    nb_today = now if first == 0 else None
    grid_data = grid.compute(merged, grid_idx, grid_alts, [date.fromisoformat(d["date"]) for d in days], nb_today,
                             kinds=[c["kind"] for c in grid_cells])
    grid_data["cells"] = [{"lat": c["lat"], "lon": c["lon"], "kind": c["kind"], "ile": c["ile"], "size": c["size"],
                           "alt": None if (np.isnan(a) or c["kind"] == "mer") else round(a)}
                          for c, a in zip(grid_cells, grid_alts)]
    grid_data["step"] = grid.STEP
    grid_data["echelles"] = lecture.scales()
    grid_data["pen_labels"] = scoring.PEN_LABELS
    # Contrôles de cohérence des dates et heures (heure de Guadeloupe) : visibles dans debug.json
    controles = []
    for d in days:
        for x in d["sommets"]:
            for k in ("lever", "coucher"):
                if x[k].get("date") != d["date"]:
                    controles.append(f"{x['nom']} {k} daté du {x[k].get('date')} au lieu du {d['date']}")
            hh = {h["h"]: h["state"] for h in x["hours"]}
            for k in ("lever", "coucher"):
                hr, mn = (int(v) for v in x[k]["heure"].split("h"))
                near = hr + (1 if mn >= 30 else 0)
                if near in hh and hh[near] != x[k]["etat"]:
                    controles.append(f"{x['nom']} {k} {x[k]['heure']} : état {x[k]['etat']} ≠ barre à {near}h ({hh[near]})")
    debug["controles"] = controles or ["OK : levers, couchers et barres horaires cohérents, dates en heure de Guadeloupe"]
    if controles:
        warnings.append(f"{len(controles)} incohérence(s) d'heures détectée(s) : voir debug.json.")
    for d in days:
        dd = date.fromisoformat(d["date"])
        gp = d["zones"]["gp"]
        gp["situation"]["texte"] = gp["situation"].get("texte", []) + situation.islands_and_sea(
            dd, merged, gp["situation"].get("wind", float("nan")), idx_h.get("mer_est"), idx_h.get("mer_nord"))
        for z, Z in ZONES.items():
            zz = d["zones"][z]
            zz["avis"] = avis.day_avis(dd, now, merged, cfg["spots"], zz["top"], zz["situation"],
                                       [x for x in d["sommets"] if x["zone"] == z],
                                       {"ar": ar, "ar_lag": ar_lag, "ec": ec, "ens": ens}, idx_h,
                                       relief=Z["relief"], mer_key=Z["mer_est"], ref=Z["ref"])
    ever = everesting.compute(merged, now, *cfg["_ever"], ens) if cfg.get("_ever") else None
    report = {
        "generated": f"{render.fdate(local.date())} à {local.hour}h{local:%M}",
        "sources": sources, "warnings": warnings, "days": days, "spots": cfg["spots"],
        "exclus": cfg.get("exclus", []), "webcams": webcams.fetch(cfg.get("webcams", [])), "everesting": ever,
    }

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # Une seule page (l'app) ; les anciennes adresses renvoient vers elle
    (out / "index.html").write_text(app.page(), encoding="utf-8")
    (out / "manifest.webmanifest").write_text(app.MANIFEST, encoding="utf-8")
    (out / "sw.js").write_text(app.SW, encoding="utf-8")
    for f in (ROOT / "static").glob("*"):
        (out / f.name).write_bytes(f.read_bytes())
    for old, tab in (("liste.html", "activites"), ("apprendre.html", "comprendre")):
        (out / old).write_text(f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=index.html#{tab}">'
                               f'<a href="index.html#{tab}">Ouvrir l\'app</a>', encoding="utf-8")
    (out / "grid.json").write_text(json.dumps(clean(grid_data), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # Niveau mesuré des rivières (stations DEAL via Hub'Eau)
    codes = {c for s in cfg["spots"] for c in (s.get("station"), s.get("station2")) if c}
    stations = hydro.fetch(codes, now) if codes else {}

    def geo(spot):
        p = next(p for p in spot["points"] if p["role"] == "objectif")
        cat = render.cat_of(spot)
        return {"id": spot["id"], "nom": spot["nom"], "cat": cat, "type": spot["type"], "ile": spot.get("ile", ""),
                "lat": p["lat"],
                "lon": p["lon"], "secteur": spot["secteur"], "niveau": spot["niveau"],
                "acces": spot.get("acces", ""), "conseil": spot.get("conseil", ""), "houle": spot.get("houle"),
                "zone": spot.get("zone", "gp"), "station": hydro.pick(spot, stations),
                "liste": spot.get("liste", "moi"), "auto": spot.get("auto", False), "officiel": spot.get("officiel"),
                "relief": round(float(np.mean(f_rel_en[spot["_all"]])), 1)}

    maj = maj_info(now, found[0] if (found and ar is not None) else None, ec_time if ec else None, ec_frais,
                   ecmwf.USED[0])
    log.info("Open-Meteo : ~%d appels pondérés pour ce rapport (quota gratuit : 10 000 par jour)", maj["appels_open_meteo"])
    compact = {
        "generated_utc": now.isoformat(), "maj": maj, "generated": report["generated"], "sources": sources, "warnings": warnings,
        "spots": [geo(s) for s in cfg["spots"]],
        "webcams": report["webcams"],
        "stations": stations,
        "hydro": {"stale_h": hydro.STALE_H, "rise30": hydro.RISE_30MIN, "pctl": hydro.HIGH_PCTL},
        "relief": {"bt": round(rel_bt, 2), "rapports": rstore.get("n", 0)},
        "parc": cfg.get("_parc"),
        "pepites": render.pepites_list(report),
        "everesting": ever,
        "etats": {(k or "none"): list(v) for k, v in sommets.STATES.items()},
        "pen_labels": scoring.PEN_LABELS,
        "zones": {z: {"nom": Z["nom"], "ref": Z["ref"][0]} for z, Z in ZONES.items()},
        "days": [{
            "date": d["date"], "title": d["title"], "couverture": d["couverture"], "tendance": d["tendance"],
            "zones": {z: {"top": [s_["id"] for s_, _ in zz["top"]], "situation": zz["situation"], "avis": zz["avis"]}
                      for z, zz in d["zones"].items()},
            "scores": {s["id"]: {k: r.get(k) for k in ("score", "label", "start", "end", "source", "reasons", "passe",
                                                         "detail", "mesures", "lecture", "departs", "dur")}
                       for s, r in d["all"]},
            "sommets": {x["nom"]: {"alt": x["alt"], "zone": x["zone"], "etats": {h["h"]: h["state"] for h in x["hours"]},
                                   "details": {h["h"]: h["det"] for h in x["hours"]},
                                   "pourquoi": {h["h"]: h.get("why") for h in x["hours"]},
                                   "lever": x["lever"], "coucher": x["coucher"], "texte": x["texte"]}
                        for x in d["sommets"]},
        } for d in days],
    }
    (out / "data.json").write_text(json.dumps(clean(compact), ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    (out / "debug.json").write_text(json.dumps(clean(debug), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    # Petit fichier lu chaque heure par garde.py : quel run AROME est déjà en ligne
    (out / "etat.json").write_text(json.dumps(maj, ensure_ascii=False), encoding="utf-8")
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"ecmwf_frais={'true' if ec_saved else 'false'}\n")
    if args.history:
        h = Path(args.history)
        h.mkdir(parents=True, exist_ok=True)
        # Archives compressées : 4 rapports par jour, le dépôt grossirait sinon d'environ 10 Mo par jour
        with gzip.open(h / f"{local:%Y-%m-%d_%Hh}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(clean(compact), f, ensure_ascii=False, default=str)
        # Délai entre la publication d'AROME et le rapport : pour juger si les créneaux GitHub suffisent
        dl = h / "calibration" / "delais.json"
        try:
            rows = json.loads(dl.read_text(encoding="utf-8")) if dl.exists() else []
        except ValueError:
            rows = []
        rows = (rows + [{k: maj[k] for k in ("genere_utc", "arome_run", "arome_publie", "ecart_min", "ecmwf_frais",
                                             "appels_open_meteo", "declencheur")}])[-200:]
        dl.parent.mkdir(parents=True, exist_ok=True)
        dl.write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
        # Pour caler les seuils des rivières : pluie prévue sur chaque bassin, heure par heure (médiane et 90e
        # percentile des scénarios), à comparer ensuite aux niveaux mesurés archivés dans le rapport
        bass = {}
        for sp in cfg["spots"]:
            if sp["type"] != "riviere" and not sp.get("riviere_partielle"):
                continue
            b = scoring.basin(merged, sp)
            rows = []
            for i, t in enumerate(merged.times):
                if not (now - timedelta(hours=24) <= t <= now + timedelta(hours=48)):
                    continue
                v = b[i][~np.isnan(b[i])]
                if len(v):
                    rows.append([t.isoformat(), round(float(np.median(v)), 2), round(float(np.percentile(v, 90)), 2),
                                 merged.source[i]])
            bass[sp["id"]] = {"station": sp.get("station"), "pluie_h": rows}
        (h / "bassins").mkdir(exist_ok=True)
        with gzip.open(h / "bassins" / f"{local:%Y-%m-%d_%Hh}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(bass, f, ensure_ascii=False)
    for d in days:
        for z in ZONES:
            log.info("%s [%s] : %s", d["title"], z, ", ".join(f"{s['nom']} ({r['score']})" for s, r in d["zones"][z]["top"]) or "rien")
        sf = d["sommets"][0] if d["sommets"] else None
        if sf:
            log.info("  %s : lever %s, %s", sf["nom"], sf["lever"]["etat"], sf["texte"])


if __name__ == "__main__":
    main()
