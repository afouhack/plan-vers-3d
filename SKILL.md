---
name: plan-vers-3d
description: Modélise un bâtiment en 3D depuis ses plans 2D (DXF, DWG, PDF) : murs, châssis, toiture complète avec rives et gouttières, abords et voisins ; exporte pour Lumion (FBX, DAE) et en GLB/OBJ.
---

# Plans 2D → maquette 3D (Lumion / GLB / OBJ / Krea)

À utiliser dès qu'on parle de modéliser une maison ou un projet d'architecture en 3D depuis des plans, de passer un DWG/DXF/PDF en 3D, ou de préparer une maquette pour Lumion, Blender ou Krea.

Tout passe par un seul script, `plan3d.py` (dépôt GitHub privé `afouhack/plan-vers-3d`, voir §1). Il lit les plans, reconnaît les murs et les baies, monte la maquette, pose les textures et exporte. Le rôle de Claude : lire les plans comme un dessinateur (quels calques, quelles hauteurs, quel toit, quels matériaux), écrire `config.json`, contrôler visuellement le résultat et corriger jusqu'à ce que la maquette corresponde au projet. Toutes les corrections propres au projet vont dans `config.json`, jamais dans le script.

Ordre de modélisation voulu : **murs → châssis → toiture complète (planches de rive, bandeau derrière la gouttière, gouttières, descentes) → abords avec bâtiments voisins.**

## 0. Démarrer un projet : le plan d'abord, les photos ensuite

Le démarrage se fait en deux envois de l'utilisateur.

**1. Il envoie le plan** (DXF de préférence, DWG ou PDF vectoriel sinon). Tout de suite : `inspect` (§3), puis un message court qui dit ce que tu as compris : niveaux, emprise approximative, calques des murs et des baies, façades et coupes trouvées, échelle. Termine par la question photos : « Le bâtiment existe déjà, ou c'est un terrain nu ? Envoie-moi quelques photos. » Ne bloque pas : commence la config (§4–5) en les attendant.

**2. Il envoie des photos.** Trie-les toi-même. Ne lui demande pas de les classer.
- **Bâtiment existant** (rénovation, extension). Pour chaque photo, note quelle façade elle montre (avant/arrière/gauche/droite, d'après la porte d'entrée, la rue et le plan) et relève :
  - les matériaux et couleurs des murs, châssis, tuiles, rives et gouttières, pour remplir `materials` (§5) ;
  - les détails que le plan ne dit pas : linteaux en brique, seuils, appuis, bandeaux, nombre et position des descentes, type de gouttière, débords réels ;
  - les hauteurs, comptées en rangs de briques (environ 6,5 cm par rang) ou par rapport à une porte (environ 2,10 m), pour vérifier corniche et faîte.
  Écarts plan ↔ photo (une fenêtre absente, une porte déplacée) : c'est une question à poser (marqueur dans la visionneuse), jamais une correction silencieuse. Le plan « projet » peut légitimement différer de l'existant.
- **Terrain nu.** Relève tout ce qui sert aux abords (§0 bis, phase `abords`) :
  - pente et niveaux, limites, clôtures, haies, arbres à garder, accès et trottoir ;
  - voisins : gabarit, hauteur, toiture, matériaux, mitoyenneté ;
  - orientation, si on la voit (ombres, heure de la photo).
  Ces photos servent aussi, à la fin, de fond ou de point de vue pour les rendus Krea.
- **Textures tirées des photos.** Une zone de brique ou de tuile bien de face peut devenir une texture : recadre un carré net sans perspective, rends-le raccordable, puis `texture_file` + `texture_size` réels (§Textures).
- **Photos dans la visionneuse.** Écris `photos.json` (`[{"file", "name", "kind": "existant" | "terrain", "view": "avant" | …}]`) et passe `--photos photos.json` à `viewer`. Les photos rejoignent les plans dans le panneau « Plans ». L'utilisateur peut y épingler un commentaire, renvoyé comme `[plan:k:X,Y]`, où X est le pourcentage depuis la gauche et −Y le pourcentage depuis le haut de la photo. Mets `view` pour que la photo s'ouvre avec la façade correspondante.

Les photos peuvent arriver à tout moment, plus tard aussi. Chaque nouvelle photo est relue contre la maquette de la phase en cours.

### Fiche de départ (juste après la lecture du plan, avant de monter les murs)

Envoie-la dans le chat, courte, en trois blocs. L'utilisateur ne connaît pas toujours les réponses : « je ne sais pas » est une réponse valable. Tu mets alors la valeur courante et tu la marques « à confirmer » (question dans la visionneuse). Rien dans la fiche ne bloque le travail.
- ✅ **Lu dans le DXF**, avec la source de chaque valeur : corniches, faîte, acrotères (cotes de niveau), gouttière et rive (façade), murs creux (hachure), allèges et linteaux (`lecture_facades` : « 11 baies sur 12 »).
- 🟡 **Valeur par défaut**, à corriger seulement s'il sait : débords, seuils et appuis, linteaux, descentes, et les baies que la lecture n'a pas trouvées.
- ❓ **Pas dans le DXF** : matériaux et couleurs (briques, châssis, tuiles, rives, zinc), abords. Rappelle qu'une photo ou la **liste de matériaux du client** y répond.

**Liste de matériaux du client.** Les clients donnent souvent une liste avec les couleurs et les tons (PDF, photo, texte, devis). Lis-la et remplis `materials` :
- RAL → `"ral": "7016"` (table intégrée au script ; si une teinte manque, `color` [r, g, b] trouvée sur le web) ;
- brique ou tuile de catalogue (« Vandersanden Corbulo », « Koramic Pottelberg 451 anthracite ») → cherche une photo du produit pour la teinte, et une texture si une vue bien de face existe ; sinon, la texture générée avec la couleur relevée ;
- les tons décrits par des mots (« gris anthracite », « brique rouge nuancée ») → valeur approchée, marquée « à confirmer ».
Récapitule ensuite dans la fiche, ligne par ligne : élément → produit ou teinte → ce que tu as mis.

## 0 bis. Relevé de l'environnement avec Street View (extension Claude in Chrome)

Pour les abords et les voisins, l'idéal est d'aller voir sur place virtuellement. Si les outils Claude in Chrome répondent (lis d'abord le skill chrome-browser) :
1. Ouvre Google Maps à l'adresse du projet, en vue satellite. Relève l'implantation : alignement de la rue, trottoir, entrées, haies, murets, arbres, voisins collés ou non, et leur emprise approximative mesurée avec l'outil « Mesurer une distance ».
2. Passe en Street View devant le bien, puis fais face à chaque voisin et à chaque abord : captures (`save_to_disk`) de face et de biais, de chaque côté de la rue.
3. Pour chaque voisin, note : nombre de niveaux, hauteur estimée (en comptant les rangs de briques, environ 6,5 cm par rang, ou en comparant avec la hauteur d'une porte, environ 2,10 m), type et pente du toit, matériaux, position des portes et fenêtres, mitoyenneté.
4. Garde la position et l'orientation de chaque vue Street View (`@lat,lng,…,<cap>h,<inclinaison>t` dans l'URL) : elles servent à placer des caméras de rendu au même point de vue pour Krea.
5. Résume le relevé à l'utilisateur et fais-le valider avant de modéliser les abords. Envoie-lui les captures avec SendUserFile.

Si l'extension ne répond pas (téléphone, Chrome fermé), demande des captures Street View et la vue satellite, ou propose de le faire quand il sera sur son ordinateur avec Chrome ouvert.

## 1. Préparer l'environnement

```bash
pip install --break-system-packages -q ezdxf trimesh shapely pymupdf pycollada mapbox-earcut manifold3d rtree matplotlib pillow
pip install --break-system-packages -q bpy   # Blender en module : FBX, .blend et rendus
```
**Récupère l'outil** : `plan3d.py` est dans le dépôt GitHub privé de l'utilisateur, `afouhack/plan-vers-3d`. Appelle `add_repo` (owner `afouhack`, repo `plan-vers-3d`, access `read`), puis clone-le comme l'indique sa réponse (par exemple `git clone https://github.com/afouhack/plan-vers-3d /home/claude/plan-vers-3d`) et utilise `python3 /home/claude/plan-vers-3d/plan3d.py …`. Ne réécris jamais le script de mémoire. Si le dépôt est inaccessible, dis-le et demande à l'utilisateur de reconnecter GitHub.
Une amélioration du script se pousse sur une branche du dépôt et n'arrive sur `main` qu'après validation de l'utilisateur (règle : rien sur GitHub sans validation). La carte du skill est mise à jour en même temps si la méthode change.
Travaille ensuite sur une **copie** des plans, dans un dossier par projet.
Si `bpy` ne s'installe pas (version de Python), le GLB, l'OBJ et le DAE marchent quand même ; seuls le FBX, le .blend et les rendus manquent : le dire.

## 2. Mettre le plan dans un format lisible

- **DXF** : direct.
- **DWG** : le script tente ODA File Converter ou LibreDWG ; s'ils manquent, demander un export DXF (AutoCAD/BricsCAD : Enregistrer sous → DXF 2013) ou le PDF vectoriel.
- **PDF** : `python3 plan3d.py pdf2dxf plan.pdf --scale 100 --page 1`. L'échelle se lit dans le cartouche. Les calques créés portent l'épaisseur et la couleur du trait (`W0.50mm_C000000`) : les murs sont souvent les traits les plus épais, ou des remplissages `FILL_…`. Vérifie l'échelle sur une cote connue. « AUCUN VECTEUR » = scan : il faut le DXF/DWG ou un PDF exporté depuis le logiciel de dessin.
- Les PDF de façades et de coupes servent surtout à lire les hauteurs (étape 4) : regarde-les directement (outil Read, ou `pdf2dxf` puis `inspect`).

## 3. Inspecter

```bash
python3 plan3d.py inspect plan.dxf --out inspection
```
Regarde `inspection/apercu_plan.png` (outil Read) et `inspection.json` :
- **unités** : une maison fait 8–25 m. Si les dimensions sont ×10 ou ×1000, corrige avec `"units": "mm"|"cm"|"m"`.
- **zones** (Z1, Z2…) : un DXF contient souvent rez, étage, façades et coupes côte à côte. Repère quelle zone est quel dessin ; zoome avec `--clip x0 y0 x1 y1` (en m) et `--layers MURS,FEN`.
- **calques et blocs** : murs (existants, nouveaux), fenêtres, portes (souvent un calque d'arcs d'ouverture), châssis ; les blocs (`FEN*`, `PORTE*`) peuvent servir à la place des calques.
- **textes** : cotes, niveaux (+2.70, +5.85), noms de pièces, échelle.

## 4. Lire les hauteurs et les matériaux

Sur les façades et les coupes, relève :
- hauteur d'égout de chaque versant (elles peuvent différer : `eaves`) ;
- niveau du faîte, pente, débords ;
- hauteurs d'allège et de linteau baie par baie ;
- baies cintrées (`arch`), impostes (`transom`), portes-fenêtres ;
- annexes à toit plat : hauteur des murs, acrotère, couvre-mur ;
- matériaux par partie : brique rouge, brique crème, crépi, couleur des châssis.

Ce qui manque : valeurs courantes en Belgique (allège 0,90 m, linteau 2,15 m, étage 2,70–2,90 m, dalle 0,25 m, pente 35–45°, débord 0,30–0,40 m). **Dis-le** dans le compte rendu.

## 5. Écrire `config.json`

```json
{
 "name": "Projet",
 "source": "plan.dxf", "units": "cm", "clip": [x0, y0, x1, y1],
 "wall_material": "Brique_rouge",
 "lintel": "soldiers",
 "levels": [
  {"name": "RDC", "elevation": 0.0, "height": 2.60, "slab": 0.20,
   "wall_layers": ["murs existants", "nouveau mur"], "wall_blocks": [],
   "max_wall_thickness": 0.6, "snap": 0.005, "wall_mode": "auto", "wall_thickness": 0.3, "opening_cluster": 0.2,
   "openings": [
    {"layers": ["013*"], "prefix": "F", "fill": "auto", "sill": 0.9, "head": 2.10},
    {"layers": ["018"], "prefix": "P", "fill": "door", "sill": 0.0, "head": 2.15}]}
 ],
 "zones": [
  {"polygon": [[4.1, 2.1], [6.4, 2.1], [7.1, 10.7], [4.1, 10.7]], "wall_material": "Brique_creme",
   "wall_height": 3.20, "frame_material": "Chassis_RAL7039", "door_material": "Chassis_RAL7039"}
 ],
 "overrides": {
  "RDC-F3": {"sill": 0.0, "head": 2.15},
  "RDC-P1": {"arch": true, "head": 2.0},
  "RDC-F5": {"transom": 0.5, "leaves": 3},
  "RDC-P2": {"glazed_door": true},
  "RDC-F7": {"fill": "frosted"},
  "RDC-F9": {"ignore": true}
 },
 "roofs": [
  {"type": "gable", "region": [-8, -1, 4.1, 12], "pitch": 35.85, "eaves": [2.60, 3.78], "overhang": 0.30},
  {"type": "flat", "polygon": [[4.1, 2.1], [6.4, 2.1], [7.1, 10.7], [4.1, 10.7]], "exact": true,
   "base": 2.95, "thickness": 0.25, "parapet": 0.40, "wall_material": "Brique_creme"}
 ],
 "site": {"source": "plan.dxf", "clip": [...], "features": [...], "ground": {"margin": 15}},
 "materials": {"Brique_rouge": {"color": [142, 64, 46], "texture": "brick", "mortar": [150, 146, 138]}},
 "cameras": [{"name": "rue", "pos": [-10.5, -13.5, 1.65], "target": [1.5, 2, 2.3], "lens": 22}],
 "outputs": ["glb", "obj", "dae", "fbx", "blend"], "out_dir": "sortie"
}
```

**Repères de coordonnées**
- `clip` (niveaux, site) : mètres dans les coordonnées **du dessin**, celles de l'aperçu d'inspection.
- `polygon`, `region`, `line`, `points`, positions des caméras : mètres dans les coordonnées **de la maquette**, celles de `analyse_plans.png`. L'origine est le coin bas-gauche des murs du premier niveau, Z vers le haut.
- `origin` force une autre origine ; `offset` (par niveau) aligne un plan d'étage dessiné ailleurs.

**Murs et niveaux**
- `height` d'un niveau = hauteur des murs = **égout le plus bas**. Au-dessus, le pignon et le côté haut d'un toit asymétrique sont remplis automatiquement dans le matériau du mur.
- `wall_mode` : `auto` reconstruit les murs depuis les doubles traits ; `axis` épaissit des traits simples.
- Murs intérieurs en blanc (`Enduit_interieur`), ainsi que la face intérieure des murs extérieurs, par défaut ; `"interior_white": false` par niveau pour les garder dans le matériau du mur.
- `zones` : parties du bâtiment avec un autre matériau de mur, une autre hauteur (annexe), d'autres châssis ou d'autres portes. Ajoute `"level": "RDC"` pour limiter une zone à un niveau.

**Baies**
- Identifiants `NIVEAU-PREFIXE<n>`, visibles dans `analyse_plans.png`.
- `fill` : `glass` ; `door` (porte pleine à lames + poignée barre) ; `auto` (porte si le groupe contient un arc d'ouverture, sinon fenêtre) ; `frosted` (verre dépoli) ; `none`.
- Vantaux : 1 si moins de 1,10 m, 2 si moins de 2,10 m, 3 au-delà (portes : 1 ou 2) ; `leaves` force le nombre.
- `layout` : composition de la menuiserie, de gauche à droite (vu de l'extérieur), largeurs relatives optionnelles. Lettres : `g` vitrage fixe, `f` dépoli, `p` porte pleine à lames, `d` porte vitrée. Exemples : `"g:0.35 p:0.9 g:0.35"` (porte d'entrée avec vitrages latéraux), `"d d"` (porte-fenêtre à deux vantaux), `"g:0.47 p:0.94 f:0.58 g:0.54"`.
- `wall_top` : hauteur réelle du mur au droit de la baie quand il monte sous le toit (un arc au-dessus du niveau est alors découpé dans le mur).
- Baies hors des plans de niveau (fenêtres de pignon, d'étage, de mur qui monte sous le toit) : `extra_openings` = liste de `{"id", "at": [x, y] point sur le mur en plan (coord. maquette), "width", "sill", "head", "fill", "layout"}`. Le mur est percé, la baie reçoit châssis, appui et linteau. Lis leurs positions et hauteurs sur les façades.
- Options : `transom` (imposte en m), `arch` (cintre plein avec voussoirs en briques, il faut `head + largeur/2 + 0,27 ≤ hauteur du mur`), `glazed_door`, `setback`, `frame` (largeur du profil), `sill_stone: false` (pas de seuil).
- `lintel` : `soldiers` (briques posées en soldat avec joint, par défaut sur les murs en brique), `concrete` ou `none`.
- Chaque baie extérieure reçoit un seuil (portes) ou un appui en pierre (fenêtres), côté extérieur, détecté automatiquement.

**Toitures**
- Par défaut (`fit: "footprint"`), le toit est posé sur l'emprise réelle : murs montés jusque sous le toit (pignons, façade plus haute d'un décrochement), débords qui suivent les décrochements, rives sur tous les rampants, bandeau et gouttière sur tous les égouts. `fit: "rect"` pose le toit sur le rectangle englobant (ancien mode, pour un simple rectangle).
- `eaves` se lit dans l'ordre [côté y min, côté y max] (ou [x min, x max] si le faîtage est selon y) ; `flip` inverse.
- Limite les toits voisins exactement au nu extérieur du mur commun (mesure-le sur `analyse_plans.png`) : le débord au-dessus d'une annexe est retiré automatiquement.
- `gable` : deux versants, pignons, planches de rive, bandeau et gouttière, descentes, faîtière. `eaves: [bas, haut]` donne des égouts de hauteurs différentes ; le faîtage se décale tout seul.
- `hip` : quatre versants, bandeau et gouttière tout autour.
- `shed` : appentis ; `flip` change le côté haut.
- `flat` : dalle + acrotère + couvre-mur. Mets `base = hauteur des murs − thickness` pour que l'acrotère parte du haut des murs.
- Pente : `pitch` (°) ou `ridge_height` (altitude du faîte, avec ou sans `eaves`).
- `region`/`polygon` limite un toit à une partie de l'emprise (maison en L, annexe) ; `exact: true` prend le polygone tel quel.

Limite actuelle : pas de lucarnes ni de fenêtres de toit. Si le projet en a, dis-le, et propose une retouche dans Blender.

**Abords** (`site.features`, chacun depuis des calques `layers`, ou à la main avec `polygon`/`line`/`points`)
- `voisin` / `batiment` : `height`, `roof: {type, pitch…}`, `wall_material`.
- Sols : `voirie`, `parking`, `allee`, `terrasse`, `pavage`, `gravier`, `pelouse`. Ils sont jointifs **sans recouvrement**, par priorité pavage > allée > terrasse > voirie > gravier > pelouse ; le reste du terrain est en pelouse, la maison et les voisins sont découpés. Sinon l'herbe 3D de Lumion perce les pavés.
- Clôtures et murets : `muret` (`height`, couvre-mur `cap`, barreaux `railing`), `pilier` (`points`, `size`, `height`), `portail` (`line`, `height`), `garde_corps`, `cloture`, `haie`.
- Végétation : `buisson`, `arbre`. Ce sont des repères à remplacer par la végétation de Lumion.

Sans plan des abords, place-les d'après les photos et ce que dit l'utilisateur. Dis que ce sont des estimations, puis corrige au fil de ses remarques (position des portes du voisin, longueur d'un muret, mur mitoyen…).

**Matériaux**
- `{color: [R,G,B] 0–255 sRGB, texture: "brick"|"tile"|"roughcast", mortar, rough, metal, alpha}`.
- Noms par défaut : `Brique_rouge`, `Brique_creme`, `Crepi_blanc`, `Joint_mortier`, `Toiture`, `Toit_plat`, `Couvre_mur`, `Seuils`, `Menuiseries`, `Chassis_RAL7039`, `Chassis_blanc`, `Chassis_anthracite`, `Portes`, `Poignees`, `Vitrage`, `Vitrage_depoli`, `Rives`, `Zinc`, `Pelouse`, `Voirie`, `Paves`, `Gravier`, `Haie`, `Cloture`, `Pierre_bleue`, `Voisins`, `VoisinsToit`.
- Les briques des linteaux et des arcs reçoivent des variantes de teinte (`Brique_rouge_var1…4`).
- Lumion remplace les matériaux par nom : garder des noms parlants permet de tout réaffecter vite.

**Exemple réel** (maison en L avec annexe à toit plat, DXF en cm, calques d'un dessinateur belge) : 15 lignes de config suffisent.
```json
{"name": "Marchisello", "source": "plan.dxf", "units": "cm", "clip": [2931, -2140.5, 2948, -2127],
 "wall_material": "Brique_rouge",
 "levels": [{"name": "RDC", "height": 2.60, "slab": 0.20, "wall_layers": ["murs existants", "nouveau mur"],
   "openings": [{"layers": ["013*", "018"], "prefix": "B", "fill": "auto", "sill": 0.9, "head": 2.10, "door_head": 2.15}]}],
 "zones": [{"region": [11.80, -0.5, 15.5, 11.3], "wall_material": "Brique_creme", "wall_height": 3.20,
            "frame_material": "Chassis_RAL7039", "door_material": "Chassis_RAL7039"}],
 "roofs": [{"type": "gable", "region": [-0.5, -0.5, 11.80, 11.3], "eaves": [2.60, 3.78], "ridge_height": 7.07, "overhang": 0.2},
           {"type": "flat", "region": [11.80, -0.5, 15.5, 11.3], "base": 2.95, "thickness": 0.25, "parapet": 0.40, "wall_material": "Brique_creme"}]}
```
Avec `fill: "auto"`, une baie dont le groupe contient un arc devient une porte (hauteurs `door_sill` / `door_head`), les autres des fenêtres. Les débattements de portes, escaliers et autres traits dans les pièces sont écartés automatiquement : une vraie baie relie deux bouts de mur alignés.

### Lecture automatique des façades

`build` lit seul les façades déclarées dans `sheets` (avec `view` et `clip`) :
- il recale chaque façade sur le plan (paires de montants symétriques autour de chaque baie extérieure) ;
- il prend le niveau 0,00 d'après les cotes de niveau (médiane de toutes les cotes, donc robuste à une cote mal posée) ;
- il mesure, pour chaque baie, l'allège, le linteau et un éventuel arc.

Ces valeurs passent avant celles du groupe de baies, mais après les `overrides`. Elles sont écrites dans `rapport_plan.json` → `lecture_facades`, avec le taux de recalage et les cotes de niveau lues. À la phase `toit`, la vérification signale toute cote de niveau des façades (corniche, faîte, acrotère) absente de la maquette.

Ce qu'il te reste à faire :
- regarder les baies « non trouvées » ;
- trancher quand la façade « existant » et le plan « projet » ne disent pas la même chose. Ajoute `"read": false` sur une planche à ne pas lire, et laisse lire en premier la façade projet, placée avant la façade existante dans `sheets` ;
- n'écrire des `overrides` que pour ce que la façade ne dit pas : composition des vantaux (`layout`), porte ou fenêtre (`fill`).

Sur Marchisello, la lecture retrouve d'elle-même les 6 baies de la façade avant, arc et allège de 1,55 m compris, soit tout ce qui avait été corrigé à la main.

### Détails types

`"style": "maison_brique_belge"` (linteaux en briques sur chant, pierre bleue, zinc, rive 18 cm, sans débord) ou `"crepi_contemporain"`. Ce réglage fixe d'un coup les valeurs par défaut ; tout ce qui est écrit dans `config.json` reste prioritaire.

### Rives, gouttières et angles : à mesurer, jamais à deviner

- **Rives et gouttières.** Sur la façade du DXF, zoome sur l'égout et lis les traits horizontaux : la gouttière (souvent une bande avec des petits traits verticaux, les crochets), la planche de rive et un éventuel bandeau hachuré (rang de briques sur chant). Reporte les hauteurs dans `fascia_height` et `thickness`, et prends une épaisseur de toit pas plus grande que la rive, sinon une bande noire apparaît dessous. Par défaut, la rive fait 18 cm.
- **Angles.** `close_gaps` (par niveau, 0,12 m par défaut) recolle les bouts de mur qui ne se touchent pas : mur creux en hachure, angle biais mal fermé. Les toits plats font de même avec `close` (0,08 m). Une encoche verticale à un angle de la maquette, c'est souvent ça : augmente un peu la valeur.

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
python3 plan3d.py viewer --glb sortie/_phase_toit.glb --sheets sortie/planches/planches.json --questions questions.json --title "Projet — phase toiture" --out visionneuse
```
Publie `visionneuse/index.html`, `model.js`, `sheets.js` et `questions.js` avec publish_files : la première fois sans slug, puis declare_capabilities `{"comments": {"customAnchors": true}}` ; aux phases suivantes, republie le même artifact (slug + base_version) pour garder ses commentaires. L'utilisateur tourne, zoome et se déplace, change de vue (avant, arrière, gauche, droite, dessus), masque la toiture, les abords ou les vitrages. Le bouton « Plans » ouvre les planches du DXF à côté de la 3D (zoom, déplacement), et la planche suit la vue choisie. Il épingle un commentaire sur un point de la maquette (bouton « Commenter », ou mode commentaire de claude.ai).

Outils du menu « Vues » :
- **coupe horizontale**, qui donne une vue en plan à la hauteur voulue, à comparer avec le plan ;
- **coupe verticale**, à comparer avec les coupes du DXF ;
- **mesure** entre deux points, avec distance et hauteur.

La visionneuse reçoit un GLB allégé, sans normales et avec des textures JPEG : environ 2,7 Mo au lieu de 6 sur Marchisello, donc rapide sur téléphone. Ajoute `--photos photos.json` pour y joindre les photos (§0).

**Tes questions, montrées sur la vue et sur le plan** : chaque doute (forme de toit incertaine, baie ambiguë, hauteur non cotée, débord inconnu) devient une entrée de `questions.json` :
```json
[{"id": "B8", "title": "Baie B8", "text": "Ouverture à créer ou mur plein ?", "at": [3.16, 6.37, 1.4], "view": "avant",
  "plan": {"sheet": 0, "x": 2935.23, "y": -2132.94}}]
```
`at` = point de la maquette (Z haut) ; `view` = vue à ouvrir (facultatif) ; `plan` = planche (index dans `sheets`) et point en coordonnées du dessin (coordonnées maquette + `origin_drawing_m` pour un plan). Passe-le à `viewer --questions questions.json`. La visionneuse montre des marqueurs « ?1 », « ?2 »… sur la 3D et sur la planche, un bouton « Questions (n) » pour passer de l'une à l'autre, et « Répondre ici » ouvre un commentaire ancré au même endroit. Pose tes questions là plutôt que dans la conversation, et rappelle-les en une ligne dans ton message. Retire une question une fois qu'elle a sa réponse (ou mets `"done": true` pour la garder en vert).

Interface (pensée pour le téléphone) : une barre d'outils en bas, au pouce, avec Vues (vues + calques), Plans, Questions, Commenter et Envoyer. L'utilisateur pose ses commentaires en brouillon (marqueurs bleus numérotés, gardés dans son navigateur, modifiables), puis « Envoyer » me les transmet **tous en un seul message** (découpé si plus de ~4 Ko). Ce message arrive comme un commentaire envoyé à Claude, une ligne par commentaire : `n. [pt:x,y,z|objet] lieu — texte`, ou `[plan:k:X,Y (nom de la planche)]`, ou `[réponse question n]`.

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

## Textures de l'utilisateur

Une photo de brique, de tuile ou d'enduit, ou une texture exportée d'une bibliothèque (Lumion, Poliigon, ambientCG…), se branche sur un matériau :
```json
"materials": {"Brique_rouge": {"texture_file": "textures/brique_rouge.jpg", "texture_size": [0.90, 0.60]},
              "Toiture": {"texture_file": "textures/tuiles.jpg", "texture_size": [1.0, 1.2]}}
```
`texture_size` = la taille réelle couverte par l'image, en m (largeur, hauteur). Demande-la si elle n'est pas évidente : une photo de 4 briques en largeur sur 8 rangs fait environ 0,90 × 0,60 m. L'image doit être prise de face et répétable sans raccord visible ; sinon, propose une texture générée. Les textures sont incluses dans le FBX et le GLB.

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

## 7. Livrer

Envoie avec SendUserFile :
- le **FBX**, format conseillé pour Lumion, avec textures incluses, Y haut, mètres ;
- le DAE, le GLB, l'OBJ zippé avec son .mtl et `textures/`, le .blend s'il a été produit ;
- les rendus.

Maillage : `blender` nettoie la topologie avant d'exporter le FBX et le .blend. Les triangles d'un même plan sont fusionnés en quads et en faces planes : un pan de mur devient une seule face autour de ses baies, et le maillage reste facile à retravailler dans Blender. Sur Marchisello, on passe de 26 700 triangles à 8 300 faces, dont 91 % de quads. Les UV, les matériaux et les arêtes vives sont conservés. Le GLB et la visionneuse restent triangulés, le format l'impose. `--tris` garde le maillage brut.

Compte rendu court : ce qui a été modélisé, les hypothèses de hauteurs, de matériaux et de voisins, ce qui reste approximatif. Ne publie ni n'exporte rien ailleurs (GitHub, etc.) sans que l'utilisateur ait validé la version.

Conseils Lumion, en une ou deux lignes : importer le FBX, réaffecter les matériaux par nom (les briques avec leurs textures), remplacer arbres, haies et pelouse par la végétation de Lumion.

## 7 bis. Rendu soigné gratuit (Blender Cycles)

**Les points de vue sont choisis par l'utilisateur, jamais par toi.** Dans la visionneuse, menu Vues → « Caméras de rendu » :
- La **vue affichée devient la caméra**. Il touche « ＋ » dans le bandeau du haut et cadre normalement (tourner, zoomer, déplacer) dans le rectangle 16:10. Il règle la focale (14–85 mm), et peut appuyer sur « Hauteur d'yeux » pour passer à 1,60 m en horizontale. Il nomme la vue et appuie sur « Enregistrer ».
- « ＋ » repart toujours de la vue affichée : même position, et même focale que la caméra en cours (depuis la vue libre, la focale de la dernière caméra, sinon 28 mm). Pour une variante d'une vue, il suffit d'ouvrir la caméra, de toucher « ＋ » et d'ajuster.
- Le **bandeau du haut** liste les caméras (« 📷 Rue », « 📷 Jardin »). Un toucher y ramène, avec la focale et le cadre ; « Mettre à jour » remplace par la vue actuelle, « Supprimer », « Vue libre ». Un point • marque les caméras pas encore envoyées.
- Les caméras sont gardées dans la page et partent avec le bouton Envoyer (lignes `C1. [cam:…]`), sans être effacées après l'envoi.

Les caméras partent avec les commentaires sous la forme `[cam:x,y,z>tx,ty,tz|28mm]`. `plan3d.py cams "<texte du commentaire>" --out cameras_rendu.json` les convertit, puis `--beauty cameras_rendu.json`. Sans caméra posée, propose une vue par défaut et montre-la avant de calculer en grand.

**Moteur.** Cycles par défaut : ici, sans carte graphique, il est plus rapide qu'Eevee (11 s contre 35 s en 800 × 500), qui doit tourner en OpenGL logiciel. Sur le PC de l'utilisateur, avec une carte graphique, Eevee (`--engine eevee`, ou dans le .blend) rend presque instantanément, avec un résultat proche pour ce type de scène.

`blender --glb … --beauty 1 --render rendu.jpg --samples 64 --size 1600x1000` donne :
- un ciel et un soleil physiques, avec un soleil rasant de 3/4 qui fait ressortir la brique ;
- une caméra à 1,60 m, horizontale et décentrée, donc des verticales droites ;
- un étalonnage AgX, des vitrages sombres et réfléchissants, une pelouse procédurale si la phase abords n'existe pas.

Ici (2 cœurs CPU), ça prend environ 1 min 30 par image. Pour changer le soleil (`sun_azimuth` compté depuis +y en sens horaire, `sun_elevation`), l'exposition ou les caméras (`cameras` : [{name, pos, target, lens}]), passe un fichier JSON à `--beauty`. Limite : pas de bibliothèque de végétation ni de personnages. Pour ça, Lumion chez l'utilisateur ou Krea, et Krea seulement avec son accord, car il consomme des crédits.

## 8. Rendus pour Krea (seulement après validation des phases)

Rendu haute qualité d'une caméra :
```bash
python3 plan3d.py blender --glb sortie/Projet.glb --render sortie/rendu.jpg --cams sortie/cameras.json --samples 128 --size 1600x900
```
Caméras utiles : vue de rue à hauteur d'œil (1,6–1,7 m, focale 22–30), façade de face, angle de l'annexe, arrière, vue aérienne, vue de dessus (focale 60 à 40 m).

Méthode Krea qui a marché :
- modèle **Nano Banana Pro** en mode édition, **« Style transfer » désactivé**, 16:9 ;
- l'image source est le rendu Blender ou une vue Lumion. Krea 1 avec Style transfer réinterprète et change le point de vue : à éviter ;
- le prompt verrouille la géométrie et les matériaux : « garder exactement la géométrie, le cadrage, toutes les fenêtres et portes ; annexe en brique crème (pas en pierre) ; châssis gris RAL 7039 ; toiture en tuiles gris foncé… ». Décris ce que montre la source (panneaux vitrés d'une porte de garage, etc.), sans rien inventer ;
- si le connecteur Krea ne peut pas téléverser l'image depuis l'espace de travail, l'utilisateur la dépose lui-même dans l'interface Krea : donne-lui le fichier et le prompt prêt à coller.
