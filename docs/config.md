# Lire le plan et écrire config.json

Fiche du skill plan-vers-3d : référence complète des formats, de l'inspection et de toutes les clés de config.json. À lire avant d'écrire ou de corriger la config.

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
{"name": "Maison Dupont", "source": "plan.dxf", "units": "cm", "clip": [2931, -2140.5, 2948, -2127],
 "wall_material": "Brique_rouge",
 "levels": [{"name": "RDC", "height": 2.60, "slab": 0.20, "wall_layers": ["murs existants", "nouveau mur"],
   "openings": [{"layers": ["013*", "018"], "prefix": "B", "fill": "auto", "sill": 0.9, "head": 2.10, "door_head": 2.15}]}],
 "zones": [{"region": [11.80, -0.5, 15.5, 11.3], "wall_material": "Brique_creme", "wall_height": 3.20,
            "frame_material": "Chassis_RAL7039", "door_material": "Chassis_RAL7039"}],
 "roofs": [{"type": "gable", "region": [-0.5, -0.5, 11.80, 11.3], "eaves": [2.60, 3.78], "ridge_height": 7.07, "overhang": 0.0},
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

Sur un projet réel, la lecture retrouve d'elle-même les 6 baies de la façade avant, arc et allège de 1,55 m compris, soit tout ce qui avait été corrigé à la main.

### Détails types

`"style": "maison_brique_belge"` (linteaux en briques sur chant, pierre bleue, zinc, rive 18 cm, sans débord) ou `"crepi_contemporain"`. Ce réglage fixe d'un coup les valeurs par défaut ; tout ce qui est écrit dans `config.json` reste prioritaire.

### Rives, gouttières et angles : à mesurer, jamais à deviner

- **Rives et gouttières.** Sur la façade du DXF, zoome sur l'égout et lis les traits horizontaux : la gouttière (souvent une bande avec des petits traits verticaux, les crochets), la planche de rive et un éventuel bandeau hachuré (rang de briques sur chant). Reporte les hauteurs dans `fascia_height` et `thickness`, et prends une épaisseur de toit pas plus grande que la rive, sinon une bande noire apparaît dessous. Par défaut, la rive fait 18 cm.
- **Angles.** `close_gaps` (par niveau, 0,12 m par défaut) recolle les bouts de mur qui ne se touchent pas : mur creux en hachure, angle biais mal fermé. Les toits plats font de même avec `close` (0,08 m). Une encoche verticale à un angle de la maquette, c'est souvent ça : augmente un peu la valeur.

## Textures de l'utilisateur

Une photo de brique, de tuile ou d'enduit, ou une texture exportée d'une bibliothèque (Lumion, Poliigon, ambientCG…), se branche sur un matériau :
```json
"materials": {"Brique_rouge": {"texture_file": "textures/brique_rouge.jpg", "texture_size": [0.90, 0.60]},
              "Toiture": {"texture_file": "textures/tuiles.jpg", "texture_size": [1.0, 1.2]}}
```
`texture_size` = la taille réelle couverte par l'image, en m (largeur, hauteur). Demande-la si elle n'est pas évidente : une photo de 4 briques en largeur sur 8 rangs fait environ 0,90 × 0,60 m. L'image doit être prise de face et répétable sans raccord visible ; sinon, propose une texture générée. Les textures sont incluses dans le FBX et le GLB.

## Fiches matériaux

Pour chaque matériau du client, la fiche va dans son entrée de `materials` (à côté de `texture_file`, `color`…) :
```json
"materials": {
  "Brique_annexe": {"fabricant": "Vandersanden", "reference": "Praag Impression", "url": "https://www.vandersanden.com/fr-be/products-and-solutions/praag-impression",
                    "teinte": "dark aubergine-brown facing brick, fairly uniform, dark recessed joints", "role": "annex facade brick",
                    "echantillon": "textures/praag_fabricant.png", "texture_file": "textures/praag_fabricant.png", "texture_size": [0.90, 0.60]},
  "Menuiseries":   {"ral": "7039", "teinte": "smooth matt quartz grey aluminium frames", "role": "window and door frames"}
}
```
- `echantillon` : l'image du produit (capture du site du fabricant ou photo d'un échantillon), prise de face, sans bord. Sa couleur médiane sert de référence (`rgb` pour la fixer à la main) ; elle est jointe à Krea (3 au plus, `"krea_ref": false` pour l'exclure) et affichée dans l'Atelier, panneau Matériaux, avec le lien du fabricant.
- `teinte` : la couleur et l'aspect **décrits en anglais**, d'après l'échantillon. C'est ce que lit Krea, qui ne connaît pas les noms commerciaux.
- `ral` : pour les menuiseries ; la couleur de référence est celle du RAL.
- Demande à l'utilisateur l'image et la référence exacte de chaque matériau ; un lien seul ne suffit pas (les images du site ne se téléchargent pas toujours d'ici). Sites dont l'URL ne porte pas la référence : note la correspondance (Etex : `look_0112` = Natura N251, `look_1353912` = N475).
- Une version qui change de parement redonne la fiche dans `variants.<X>.materials.<nom>`.

