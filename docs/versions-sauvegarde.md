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

## Sauvegarder et reprendre un projet : le Drive

Les fichiers de travail (`/home/claude/...`) ne survivent pas à la conversation, et chaque message envoyé depuis l'Atelier ouvre une **nouvelle fenêtre**. L'état de chaque projet vit donc dans le **Google Drive** de l'utilisateur (connecteur Google Drive), où toute fenêtre le retrouve seule, sans rien demander :

```
Atelier 3D/                      (dossier racine, id 1YgcOG4QPk4bFLIluVjfynbwjS7o_qg2c)
  <Nom du projet>/               ← lien dans l'Atelier (projets/<id>.drive)
    sauvegarde_AAAA-MM-JJ_HHhMM.zip   (une par sauvegarde, la plus récente fait foi)
    plans, photos, échantillons… déposés par l'utilisateur ou par toi
```

Dans l'Atelier, le document `projets/<id>` porte `drive: {dossier: "<id du dossier>", url: "https://drive.google.com/drive/folders/<id>", sauvegarde: "<id du dernier zip>", date}` ; l'Atelier affiche le lien « 📁 Dossier Drive du projet » (toucher le titre du projet).

**Reprendre** (tout message `[projet:<id> — …]` quand le dossier du projet n'est pas déjà dans ton espace de travail, ou « reprends le projet Dupont ») :
1. `db_get projets/<id>` sur l'Atelier → `drive.dossier`. Pas de champ `drive` : `search_files` (`title contains '<nom>'` sous le dossier racine), sinon crée le dossier (ci-dessous).
2. `search_files` : `parentId = '<dossier>' and title contains 'sauvegarde_'`, `orderBy: "modifiedTime desc"` → la plus récente ; `download_file_content` : le fichier est écrit sur le disque (chemin donné dans la réponse), son contenu ne passe pas dans la conversation.
3. `plan3d.py unpack <chemin du zip> --out /home/claude/<projet>` ; récupère de même les autres fichiers du dossier dont tu as besoin (plans ou photos que l'utilisateur y a ajoutés).
4. Reconstruis la phase en cours (`build …`) : la maquette se régénère depuis la config et les plans, elle n'est pas dans la sauvegarde.

**Sauvegarder** (à la fin de chaque phase validée, après une modification de la config, et quand l'utilisateur le demande) :
1. `plan3d.py pack config.json --zip --out /home/claude/sauvegarde` → chemin, nom et sha256 du zip.
2. `create_file` dans le dossier du projet : `title` = le nom donné, `parentId` = le dossier, `contentMimeType: application/zip`, `disableConversionToGoogleType: true`, et `base64Content` = **une référence au fichier** `sha256:<sha256>:<chemin absolu>` (jamais le base64 tapé). Le fichier doit être sous `/home/claude` (une référence vers `/tmp` est refusée).
3. `db_write` (merge) de `projets/<id>` : `drive.sauvegarde` = l'id rendu, `drive.date`.
4. Garde les 5 dernières sauvegardes ; mets les plus anciennes à la corbeille (`trash_file`).

**Limite** : environ **3 Mo par fichier envoyé** depuis l'espace de travail (la lecture n'a pas montré de limite à 3 Mo). La sauvegarde (config, plans, questions, caméras) tient d'ordinaire dans cette limite, la maquette n'y étant pas. Un gros plan ou des photos lourdes : l'utilisateur les dépose lui-même dans le dossier Drive du projet (sans limite), et la sauvegarde les omet s'ils y sont déjà. Si une sauvegarde dépasse 3 Mo, dis-le et demande comment faire plutôt que de la découper de toi-même.

**Nouveau projet** : crée `Atelier 3D/<Nom du projet>` (`create_file`, `contentMimeType: application/vnd.google-apps.folder`, `parentId` = dossier racine) dès qu'il arrive, écris `drive` dans `projets/<id>`, et dis à l'utilisateur qu'il peut y déposer plans et photos : c'est la voie la plus simple pour les plans, qui ne passent pas par l'Atelier.

Ancienne méthode (avant le Drive, encore lisible) : `pack` sans `--zip` découpe en morceaux base64 de 3 Mo déposés comme assets ; `unpack` accepte toujours ces morceaux.
