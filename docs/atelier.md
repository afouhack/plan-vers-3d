# Atelier 3D : une seule appli pour tous les projets

Fiche du skill plan-vers-3d. À lire avant de publier ou de mettre à jour la maquette d'un projet.

Tous les projets vivent dans **un seul artifact, « Atelier 3D »**, qui s'ouvre sur une **page d'accueil** (cartes des projets avec vignette, phase, date, demandes en cours, et « ＋ Nouveau projet ») (slug `6e947eb3-64d1-4fc0-b489-4bb342b66edc`, https://claude.ai/artifact/Eez5Gb1bwwazcd9WpLMyvB). L'utilisateur l'ouvre toujours au même endroit ; le titre en haut (▾) change de projet. Ne crée plus une visionneuse par projet : ajoute ou mets à jour le projet dans l'Atelier. S'il est introuvable (`get_artifact` répond non trouvé), recrée-le comme ci-dessous et dis-le.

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

## Ce que l'appli permet, et ce que tu fais quand une demande arrive

Barre du bas : **Vues** (vues, calques, versions, cotes, vue orthographique, outils), **Plans**, **Rendus** (images, caméras, demandes suivies), **Notes** (commenter un endroit, tes questions, envoi). Le bouton bleu flottant « Envoyer » apparaît dès qu'une note attend.

**Suivi des demandes** : chaque demande envoyée depuis l'appli (rendu Krea, lot, version de matériaux, planche, annotation) crée un document dans `projets/<id>/demandes` avec `statut: "envoyee"`. Quand tu commences, passe-le à `"en_cours"` ; quand c'est livré, `"faite"` (ou `"probleme"` avec une `note`). `db_list projets/<id>/demandes` pour les retrouver ; `db_write` update avec `ifVersion`. L'onglet Rendus → Demandes et la pastille ⏳ suivent tout seuls.

Messages que tu peux recevoir (toujours précédés de `[projet:<id> — <nom>]`) :
- `K. [krea:cam:…] …; scene=arbre:x,y|voiture:x,y,rot|…` : rendu (voir `docs/rendus.md` §8). `scene` = repères de **mise en scène** posés dans la 3D (coordonnées maquette) : `plan3d.py krea` les ajoute en volumes simples au rendu Blender et le prompt demande à Krea de les remplacer par de vrais arbres, voitures, personnes. Les repères sont aussi dans `projets/<id>/scene/props`.
- `Nouvelle version X depuis l'essai de matériaux` + lignes `M. <Materiau> = #rrggbb (libellé)` : il a essayé des teintes en direct. Crée la version X dans `config.json` → `variants.X.materials.<Materiau>.color` = la couleur en [r, g, b] (ou `ral` si le libellé en donne un), base = la version indiquée ; construis, ajoute-la au projet de l'Atelier (`model_X.js` + `variants.js` + fiche) et réponds.
- `Planche PDF (A3|A4|A4P)` + lignes `P1. galerie=<id>; asset=<id>; …` : récupère chaque image (`read_asset` sur l'Atelier, ou tes fichiers locaux), puis `plan3d.py planche --images … --legendes … --titre "<projet>" --sous-titre "…" --format A3 --config config.json --out planche.pdf`. Téléverse le PDF et sa vignette (`*_vignette.jpg`), et ajoute à la galerie : `{"kind": "pdf", "asset": "<pdf>", "thumb": "<vignette>", "title": "Planche A3", "date": …}` (sans `cam`). Le cartouche lit `config.json` → `"cartouche": {"client", "auteur", "logo"}`.
- `Annotation d'un rendu (galerie=<id>; image=<asset>)` + `Image annotée : asset=<id>` + `Remarque : …` : il a dessiné sur un rendu. Regarde l'image annotée (`read_asset`), puis refais le rendu (Krea le plus souvent, en reprenant l'image d'origine et en traduisant ses traits et sa remarque dans le prompt), et ajoute le résultat à la galerie.

**Matériaux du client** : `config.json` → `"palette": [{"nom": "Brique Vandersanden Corbulo", "hex": "#9a6a52", "pour": "Brique"}, {"nom": "Châssis", "ral": "7016", "pour": ["Menuiseries", "Chassis"]}]` : ces teintes apparaissent en premier dans l'essai de matériaux.

**Mode présentation (client)** : Vues → Outils → « Lien de présentation » copie l'adresse de l'Atelier suivie de `#client-<id>` : une vue épurée (vues, versions, caméras, galerie et comparaison A/B, téléchargement), sans outils ni notes. Le client doit avoir accès à l'Atelier : l'utilisateur le partage depuis le menu Partager de claude.ai (le client lit les données une fois connecté à un compte Claude). Les règles de la base l'empêchent de rien modifier.

**Formats** : cadres 16:10, 16:9, 4:3, A4 portrait, A4 paysage, carré (champ `ar` des caméras ; `plan3d.py krea` rend à ce rapport). **Téléchargement** des images depuis la galerie et **image de la vue** (Vues → Outils) : capacité `downloads`.

Capacités de l'Atelier : `{"comments": {"customAnchors": true}, "db": {"rules": [{"path": "projets", "read": "view", "write": "admin"}]}, "user": {}, "assets": {}, "dictation": {}, "downloads": true}`.

## Nouveau projet créé depuis l'accueil

L'utilisateur remplit nom, client, adresse, situation (existant / terrain nu), remarque, et dépose ses photos (dossier ou fichiers). L'appli crée `projets/<id>` (`phase: "plans à recevoir"`, `scripts: []`, `client`, `adresse`, `situation`, `remarque`, `plans_annonces`), range les photos réduites dans `projets/<id>/galerie/photo-n` (`kind: "photo"`) et m'envoie : `[projet:<id> — <nom>] Nouveau projet créé depuis l'Atelier : … ; plans annoncés : …`.

**Les plans ne passent pas par l'appli** : mon espace de travail ne peut pas télécharger les fichiers de l'artifact, et `read_asset` met le contenu dans la conversation (inutilisable pour un DXF). L'appli lui demande donc de les joindre dans la conversation (📎). À réception :
1. Regarde les photos (`read_asset`, ≤ 1 Mo chacune) pour les matériaux et l'environnement ; pour un calage ou une incrustation, il faudra l'original en pièce jointe.
2. Démarre le projet normalement (`docs/demarrage.md`), avec l'**id existant** et l'adresse pour le vrai nord.
3. À la première maquette, complète `projets/<id>` (`update`, `ifVersion` : `scripts`, `fichiers`, `phase`, `titre`) : la carte quitte « en préparation » et le projet s'ouvre. Passe sa demande « Nouveau projet » à `faite`.
