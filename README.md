# Où sortir — Guadeloupe et Dominique

Quatre fois par jour, dans l'heure qui suit chaque run AROME publié par Météo-France (vers 3h30, 9h30, 15h30 et
21h30, heure de Guadeloupe), ce dépôt publie une carte et une liste qui disent quelles
activités de la Guadeloupe et de ses îles (randos, sommets, rivières, mer calme, surf, kite/wing) sont les plus
praticables sur 3 jours, avec l'heure de départ
conseillée, l'état des sommets heure par heure, les fenêtres lever/coucher de soleil et une lecture de la situation
(force de l'alizé, couche nuageuse, air sec, poussières sahariennes). Le détail des méthodes et de leurs limites est
en bas de la page.

## Sources
- **AROME Outre-Mer Antilles** (Météo-France, open data, maille 2,5 km) : surface, profils verticaux, et le run
  précédent pour la pluie (ensemble décalé). Voisinage 3x3 mailles autour de chaque point.
- **ECMWF** via Open-Meteo : au-delà de l'échéance AROME, avec l'ensemble à 51 scénarios pour la pluie.
- **CAMS** (Copernicus) via Open-Meteo : poussières sahariennes.
- **Open-Meteo Marine** : vagues et houle (hauteur, période, direction) pour la mer calme, le surf et le kite/wing.
- **Windy Webcams** (clé dans le secret `WINDY_WEBCAMS_KEY`) : toutes les webcams de l'archipel.

## Fichiers
- `spots.json` : les activités, leurs points (objectif et amont pour les rivières), durée, type. Coordonnées approximatives : à corriger librement.
- `meteo/scoring.py` : tous les seuils en haut du fichier (pluie, nuage au sommet, rafales, crues).
- `run.py` : calcule tout et écrit le site : `index.html` (l'app : Le point, Carte, Activités, Comprendre), `data.json`, `grid.json`, `debug.json`, plus le manifeste et le service worker (app installable, dernier rapport gardé hors ligne).
- `meteo/hydro.py` : niveau mesuré des rivières (stations DEAL via Hub'Eau) ; `history/bassins/` archive la pluie prévue sur chaque bassin pour caler les seuils.
- `meteo/parc.py` : itinéraires officiels du Parc national (API Geotrek), fusionnés avec `spots.json` (les tiens gardent tes réglages, les autres sont ajoutés avec des points pris sur la trace) ; copie gardée dans `history/parc.json` si l'API ne répond pas.
- `meteo/relief.py` : corrige la pluie ECMWF au-delà d'AROME (jours « tendance ») avec le rapport AROME ÷ ECMWF appris sur les heures communes ; historique dans `history/calibration/relief.json`.
- `garde.py` : lancé chaque heure par GitHub ; ne déclenche le calcul que si un nouveau run AROME est en ligne (ou si le rapport a plus de 12 h). Lit `etat.json` sur le site publié.
- `meteo/cache_ec.py` : ECMWF et son ensemble ne sont rechargés que 2 fois par jour (quota gratuit Open-Meteo : 10 000 appels par jour, ~2 000 par rapport complet, ensemble demandé une fois par case de 25 km) ; entre-temps, copie gardée dans le cache de GitHub Actions.
- `meteo/app.py` : l'app (une seule page). `meteo/avis.py` : l'avis du jour. `meteo/apprendre.py` : le contenu de « Comprendre ». `static/` : icônes.
- `history/` : les scores de chaque rapport (compressés `.json.gz` depuis la v23), pour comparer avec ce qu'on a vécu sur le terrain ; `history/calibration/delais.json` : délai entre la publication d'AROME et le rapport.

## Lancer à la main
Onglet **Actions** → « Rapport météo rando » → **Run workflow** (ou `gh workflow run rapport.yml`) : un lancement
manuel calcule toujours le rapport ; ECMWF reste en copie sauf si tu choisis `frais`
(`gh workflow run rapport.yml -f ecmwf=frais`). Ou en local :

```
pip install -r requirements.txt
python run.py --out site
```
