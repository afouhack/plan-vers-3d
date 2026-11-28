# Versions d'un projet, sauvegarde et reprise

Fiche du skill plan-vers-3d. À lire quand le client veut plusieurs versions, à chaque sauvegarde, et pour « reprends le projet … ».

## Plusieurs versions d'un même projet

Le client veut souvent comparer des versions : briques ou châssis différents, toit plat ou à versants, une baie en plus. On ne duplique pas le projet. On garde une seule `config.json` et on décrit chaque version par ses **seules différences** :
```json
"variants": {
  "B": {"materials": {"Menuiseries": {"ral": "9016"}, "Brique": {"texture_file": "brique_grise.png", "texture_size": [0.215, 0.065]}}},
  "C": {"style": "crepi_contemporain", "roofs": [{"name": "annexe", "type": "flat", "parapet": 0.6}]}
}
```
- Fusion : clé par clé ; les listes d'objets nommés (`roofs`, `zones`, `sheets` avec `name` ou `id`) sont fusionnées élément par élément, les autres valeurs sont remplacées.
- `build config.json --phase toit --variant B` produit `sortie/version_B/` (même vérifications, mêmes élévations et comparaisons avec le DXF).
- Visionneuse : `viewer --glb sortie/_phase_toit.glb --variant B=sortie/version_B/_phase_toit.glb --variant C=…` (la version de base s'appelle A ; `--base-name` pour la renommer). Les boutons « Versions du projet » apparaissent dans le menu Vues. Chaque version se charge à la demande, et la vue, la coupe et les plans restent en place quand on change, pour comparer au même endroit. Chaque commentaire porte `[version B]`.
- Une correction de la base (un mur, une baie) profite à toutes les versions : ne recopie jamais une correction dans une version.
- Livraison : un FBX par version, nommé avec sa lettre ; les rendus Krea se font aux mêmes caméras pour chaque version.

## Sauvegarder et reprendre un projet

Les fichiers de travail (`/home/claude/...`) ne survivent pas à la conversation : chaque étape validée se sauvegarde sur claude.ai. Rien ne va sur GitHub sans validation de l'utilisateur.

**La page « Mes projets 3D »** (artifact, base de données, collection `projets`) a une fiche par projet : nom, phase, validée ou non, prochaine étape, lien vers la maquette, vignette du dernier rendu. Le champ `etat` contient `config.json`, `questions.json` et les caméras de rendu, en entier. Cherche-la avec `list_artifacts` (« Mes projets 3D ») ; crée-la une seule fois si elle n'existe pas (règle `projets` : lecture view, écriture owner).

**Sauvegarder** (à la fin de chaque phase, et dès que l'utilisateur le demande) :
1. `plan3d.py pack config.json --out sauvegarde` : zip des fichiers sources (plans, config, textures, photos, questions, caméras), découpé en morceaux base64 de 3 Mo.
2. `upload_asset` des morceaux et de `sauvegarde.json` sur l'artifact de la maquette (capacités `assets` et `downloads`). Dans la maquette, menu Vues → « Télécharger le dossier du projet » rend un vrai .zip ; passe `--backup /_blob/<id>` et `--hub <url>` à `viewer`.
3. `db_write` (merge) de `projets/<id>` sur la page des projets : phase, date, prochaine étape, `etat`, identifiants des morceaux, vignette (asset de la page).

**Reprendre** (« reprends le projet Marchisello ») :
1. `db_get projets/<id>` → réécris `config.json`, `questions.json` et `cameras_rendu.json` depuis `etat`.
2. Les gros fichiers (le DXF) ne passent pas par le chat (read_asset s'arrête à 4 Mo et remplirait la conversation). Demande à l'utilisateur de rejoindre le dossier téléchargé depuis la maquette (zip, puis `unzip`), ou le DXF d'origine.
3. Reconstruis la phase en cours, puis republie la même maquette (même slug) pour garder commentaires et caméras.
