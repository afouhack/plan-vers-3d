# Phases, planches, visionneuse, questions et commentaires

Fiche du skill plan-vers-3d. À lire avant la première phase, et pour traiter les commentaires de la visionneuse.

## 6. Construire par phases, avec vérification et validation à chaque étape

**Avant toute 3D, fais valider la lecture du plan.** `build --phase plan` produit `analyse_plans.png` avec :
- les murs extérieurs (brun) et intérieurs ou doublages (gris, rendus en blanc) ;
- les baies extérieures (bleu) et intérieures (vert), chacune avec sa clé de position `@x,y` ;
- les baies écartées (croix orange).

Envoie-la et demande « c'est bien ça ? » avant de monter les murs : une erreur de calque coûte bien plus cher une fois le toit posé.

Lecture du DXF mise en cache (`~/.cache/plan3d`) : une reconstruction passe d'environ 30 s à environ 15 s, l'essentiel restant le calcul des élévations.

Ne jamais enchaîner jusqu'aux rendus d'un coup. Chaque phase se lance avec `--phase`, prend quelques secondes, ne fait ni export ni rendu, et produit :
- des **contrôles automatiques** (lignes `[OK]`, `[ATTENTION]`, `[ERREUR]`) ;
- `analyse_plans.png` (plan analysé, baies numérotées) ;
- `facades_<phase>.png` : les 4 façades en vue orthogonale, à comparer avec les PDF de façades.

```bash
python3 plan3d.py build config.json --phase plan     # 1. lecture du plan : emprise, murs, baies numérotées
python3 plan3d.py build config.json --phase murs     # 2. murs + châssis + seuils + linteaux, sans toit
python3 plan3d.py build config.json --phase toit     # 3. toiture complète : rives, bandeaux, gouttières, descentes
python3 plan3d.py build config.json --phase abords   # 4. abords et voisins
python3 plan3d.py build config.json                  # 5. final : exports FBX/DAE/GLB/OBJ + rendus
```

À chaque phase :
0. **Auto-revue avant de montrer quoi que ce soit** : compare toi-même `facades_<phase>.png` aux PDF de façades (rends-les en image avec PyMuPDF), baie par baie. Vérifie le nombre de baies par façade, leur largeur et leur position, les hauteurs d'allège et de linteau, le type de chaque baie (fenêtre, porte pleine, porte vitrée, ensemble avec vitrages latéraux, arc), les fenêtres de pignon, les niveaux d'égout et de faîte. Corrige ce qui ne colle pas (`overrides`, `layout`, `extra_openings`) et relance la phase. Pièges vus en vrai : deux fenêtres proches fusionnées en une, une porte et une petite fenêtre voisine fusionnées, un ensemble vitré pris pour une porte pleine, des fenêtres battantes (arcs dessinés) prises pour des portes, des fenêtres de pignon oubliées.
1. Lis les contrôles. Corrige toute `[ERREUR]` avant de montrer quoi que ce soit, et explique ou corrige chaque `[ATTENTION]`.
2. Regarde toi-même `analyse_plans.png` et `facades_<phase>.png`, en les comparant aux façades et aux photos.
3. Montre-les à l'utilisateur (SendUserFile) avec la liste courte de ce qui a été reconnu et des hypothèses. Exemple : « 10 baies extérieures ; B13 = porte d'entrée 2,55 m ; allèges 0,90 m supposées ».
4. **Attends sa validation** avant de passer à la phase suivante. Ses corrections vont dans `config.json` ; relance la même phase jusqu'à validation.

**Planches du DXF** (plans, façades, coupes — existant et projet) : repère leurs zones à l'inspection et déclare-les dans `config.json`, avec la façade de la maquette correspondante :
```json
"sheets": [{"name": "Façade avant — projet", "clip": [x0, y0, x1, y1], "view": "avant"},
           {"name": "Façade arrière — existant", "clip": [...], "view": "arriere"},
           {"name": "Plan du rez — projet", "clip": [...], "level": "RDC"}]
```
Les planches sont le tracé exact du DXF (traits et textes), sans marge : un point de l'image correspond à un point du dessin. `level` (plans uniquement) ajoute le calque « Ma lecture » : ce que le script a reconnu (murs en orange, baies en bleu avec leur numéro), superposé au plan. `view` : `avant` (vue depuis y min), `arriere` (depuis y max), `gauche` (depuis x min), `droite` (depuis x max). À chaque phase, le script écrit `planches/` et `comparaison_<vue>_*.png` : la façade du DXF au-dessus de la même façade de la maquette, à la même échelle. C'est le support de l'auto-revue. Quand le projet ne redessine pas une façade, la façade « existant » fait foi pour les parties conservées.

**Visionneuse 3D pour la validation de l'utilisateur** (à chaque phase à partir de « murs ») :
```bash
python3 plan3d.py viewer --glb sortie/_phase_toit.glb --sheets sortie/planches/planches.json --questions questions.json \
  --config config.json --photos photos.json --cameras cameras_rendu.json --renders renders.json --title "Projet — phase toiture" --out visionneuse
```
Publie tous les fichiers de `visionneuse/` (`index.html`, `model.js`, `sheets.js`, `questions.js`, `variants.js`, `extras.js`) avec publish_files : la première fois sans slug, puis declare_capabilities `{"comments": {"customAnchors": true}}` ; aux phases suivantes, republie le même artifact (slug + base_version) pour garder ses commentaires. L'utilisateur tourne, zoome et se déplace, change de vue (avant, arrière, gauche, droite, dessus), masque la toiture, les abords ou les vitrages. Le bouton « Plans » ouvre les planches du DXF à côté de la 3D (zoom, déplacement), et la planche suit la vue choisie. Il épingle un commentaire sur un point de la maquette (bouton « Commenter », ou mode commentaire de claude.ai).

Soleil et boussole (avec `--config` et `geo`, voir `docs/demarrage.md`) : menu Vues → Soleil, « Lumière neutre » (par défaut, pour valider) ou « Soleil réel » avec une date et un curseur d'heure. Les ombres suivent le vrai nord et la page dit d'où vient le soleil. La boussole en haut à droite montre le nord ; un toucher dit vers où regarde chaque façade. Sur une caméra, « Rendu Krea » envoie une demande de rendu (voir `docs/rendus.md` §8).

Outils du menu « Vues » :
- **coupe horizontale**, qui donne une vue en plan à la hauteur voulue, à comparer avec le plan ;
- **coupe verticale**, à comparer avec les coupes du DXF ;
- **mesure** entre deux points, avec distance et hauteur.

La visionneuse reçoit un GLB allégé, sans normales et avec des textures JPEG : environ 2,7 Mo au lieu de 6 sur une maison avec abords, donc rapide sur téléphone. Ajoute `--photos photos.json` pour y joindre les photos (§0).

**Tes questions, montrées sur la vue et sur le plan** : chaque doute (forme de toit incertaine, baie ambiguë, hauteur non cotée, débord inconnu) devient une entrée de `questions.json` :
```json
[{"id": "B8", "title": "Baie B8", "text": "Ouverture à créer ou mur plein ?", "at": [3.16, 6.37, 1.4], "view": "avant",
  "plan": {"sheet": 0, "x": 2935.23, "y": -2132.94}}]
```
`at` = point de la maquette (Z haut) ; `view` = vue à ouvrir (facultatif) ; `plan` = planche (index dans `sheets`) et point en coordonnées du dessin (coordonnées maquette + `origin_drawing_m` pour un plan). Passe-le à `viewer --questions questions.json`. La visionneuse montre des marqueurs « ?1 », « ?2 »… sur la 3D et sur la planche, un bouton « Questions (n) » pour passer de l'une à l'autre, et « Répondre ici » ouvre un commentaire ancré au même endroit. Pose tes questions là plutôt que dans la conversation, et rappelle-les en une ligne dans ton message. Retire une question une fois qu'elle a sa réponse (ou mets `"done": true` pour la garder en vert).

Interface (pensée pour le téléphone) : une barre d'outils en bas, au pouce, avec Vues (vues + calques), Plans, Questions, Commenter et Envoyer. L'utilisateur pose ses commentaires en brouillon (marqueurs bleus numérotés, gardés dans son navigateur, modifiables), puis « Envoyer » me les transmet **tous en un seul message** (découpé si plus de ~4 Ko). Avant l'envoi, la liste montre chaque note et caméra en attente avec un ✕ pour la retirer ; « Tout retirer » (deux appuis, sans boîte de dialogue) vide la liste. Si le projet a une `discussion`, l'écran suivant propose de l'ouvrir pour écrire « vas-y ». Ce message arrive comme un commentaire envoyé à Claude, une ligne par commentaire : `n. [pt:x,y,z|objet] lieu — texte`, ou `[plan:k:X,Y (nom de la planche)]`, ou `[réponse question n]`.

Traiter ses commentaires : read_comments sur l'artifact. Deux sortes d'ancres :
- `pt:x,y,z|Groupe_Matériau` : un point de la maquette, en coordonnées de la maquette (Z haut, mêmes coordonnées que `analyse_plans.png`), avec l'élément touché ;
- `plan:<n° de planche>:X,Y` : un point d'une planche, en coordonnées du **dessin** (m), comme `clip`. Pour un plan, coordonnées maquette = dessin − `origin_drawing_m` du rapport. Pour une façade, X se lit le long de la façade et Y en hauteur depuis le bas de la planche. Traite **tous les commentaires ensemble** : regroupe ceux qui touchent la même cause, corrige `config.json`, relance la phase une seule fois, refais l'auto-revue, republie la visionneuse. Puis réponds dans chaque fil (reply_comment) par une ligne : ce qui a été changé, ou la question qui reste.

Contrôles automatiques :
- **plan** : emprise plausible (25–600 m², sinon unités ou clip) ; baies extérieures présentes ; largeurs de baie plausibles ; murs + baies forment une enceinte fermée ; baies écartées (escaliers, débattements).
- **murs** : linteau au-dessus de l'allège, portes sans allège, allèges trop basses.
- **toit** : aucun mur ne dépasse le faîte ; le haut de tous les murs est couvert ; gouttières présentes ; descentes jusqu'au sol.
- **abords** : éléments créés, sols jointifs.

Corrections fréquentes :
- **mur manquant** : traits mal fermés → `snap` 0.01–0.02 ; calque oublié dans `wall_layers` ; sinon `wall_mode: "axis"`.
- **pièce prise pour un mur** : `max_wall_thickness` trop grand.
- **baie manquante ou deux baies fusionnées** : ajuster `opening_cluster` ; fausse baie : `ignore`.
- **mur qui dépasse le toit** : `height` du niveau supérieur à l'égout le plus bas.
- **trou ou bande noire** : une zone ou un toit qui empiète de quelques centimètres sur un mur voisin (aligne la limite sur le nu du mur).
- **débords** : `overhang` (égouts) et `gable_overhang` (pignons) se règlent séparément ; lis-les sur les façades, ne garde pas une valeur par défaut sans le dire.
- **descentes** : posées en retrait des angles, avec col de cygne et colliers, plaquées contre la façade ; `downspouts: false` pour un toit, si l'utilisateur les place autrement.

Les murs intérieurs peuvent rester approximatifs : seuls l'extérieur et les baies comptent pour les vues.
