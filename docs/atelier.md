# Atelier 3D : une seule appli pour tous les projets

Fiche du skill plan-vers-3d. À lire avant de publier ou de mettre à jour la maquette d'un projet.

Tous les projets vivent dans **un seul artifact, « Atelier 3D »** (slug `6e947eb3-64d1-4fc0-b489-4bb342b66edc`, https://claude.ai/artifact/Eez5Gb1bwwazcd9WpLMyvB). L'utilisateur l'ouvre toujours au même endroit ; le titre en haut (▾) change de projet. Ne crée plus une visionneuse par projet : ajoute ou mets à jour le projet dans l'Atelier. S'il est introuvable (`get_artifact` répond non trouvé), recrée-le comme ci-dessous et dis-le.

La page ne charge que le projet ouvert (ses fichiers, environ 1 à 10 Mo) : la liste des autres ne pèse que quelques lignes, l'Atelier ne s'alourdit pas avec le nombre de projets. Allocation : 1 Go et 5 000 fichiers par artifact (`list_assets` → `usage`).

## Ajouter ou mettre à jour un projet

1. `python3 plan3d.py viewer --glb … [--variant B=…] --sheets … --questions … --config config.json --photos photos.json --title "Projet — phase" --out vis` (comme une visionneuse normale, sans `--atelier`).
2. `upload_asset` sur l'Atelier de `vis/sheets.js`, `questions.js`, `model.js`, chaque `model_X.js`, `extras.js` (pas `variants.js`). Écris `map.json` : `{"sheets.js": "<opaque_id>", …}`.
3. `python3 plan3d.py atelier --vis vis --map map.json` → `vis/variants_atelier.js` (les versions pointent vers leurs fichiers) : `upload_asset` sous le nom `variants.js`, ajoute son id dans `map.json` sous `"variants.js"`.
4. `python3 plan3d.py atelier --vis vis --map map.json --id <id-court> --nom "Marchisello" --titre "Marchisello — toiture" --phase toiture` → l'opération à passer telle quelle à `db_write` (`set projets/<id>`). Un projet existant : lis d'abord `projets/<id>` (`db_get`) pour son `ifVersion`.
5. Rien à republier : l'utilisateur rouvre l'Atelier (ou change de projet) et voit la nouvelle version.

Les anciens fichiers d'une version précédente restent stockés ; supprime-les seulement si l'allocation se remplit, et seulement sur sa demande.

## Données d'un projet

- `projets/<id>` : `nom, titre, phase, date, scripts` (ids des fichiers dans l'ordre de chargement), `fichiers`.
- `projets/<id>/cameras/<camId>` : les caméras (même forme que dans `docs/rendus.md` §10).
- `projets/<id>/galerie/<imgId>` : la galerie (même forme, les images téléversées sur l'Atelier).

Chaque message envoyé depuis l'Atelier commence par `[projet:<id> — <nom>]` : c'est ce qui dit de quel projet parlent les commentaires, caméras et demandes de rendu.

## Mettre à jour l'appli elle-même

Quand le script change la visionneuse : `python3 plan3d.py viewer --glb <n'importe quel glb> --title Atelier --atelier --out at_page`, puis republie seulement `index.html` sur l'Atelier (publish_files avec slug et base_version). Capacités déclarées : `{"comments": {"customAnchors": true}, "db": {"rules": [{"path": "projets", "read": "view", "write": "admin"}]}, "user": {}, "assets": {}, "dictation": {}}`.
