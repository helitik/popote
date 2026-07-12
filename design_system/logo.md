# Logo & icône

## Le symbole

Un **bol fumant** en terre cuite : le plat qu'on pose au centre de la table.
Bol plein avec un léger **volume (petite ombre douce)**, rebord crème, et trois volutes de
vapeur en **corail** (plus clair que le bol). C'est le visuel **validé** — ne pas l'aplatir.

## Fichiers (`assets/`)

Tous les fichiers sont des **rasters dérivés du bol validé** — **avec l'ombre et les volutes corail**, partout.

| Fichier | Format | Usage |
|---|---|---|
| **`logo/popote-logo.png`** | raster, bol terracotta sur crème, 1024² | ⭐ **LOGO officiel** — le bol validé, avec son ombre et ses volutes corail. |
| `logo/popote-logo-512.png` | idem, 512² | Version allégée. |
| `logo/popote-mark.png` | symbole seul, **fond transparent**, 1024² | Le bol (ombré, deux-tons) détouré, pour placement sur fond coloré/photo. |
| `icons/…png` + `icons/favicon.ico` | jeu d'icônes app / PWA | Le **même bol ombré** (sur tuile crème), décliné en toutes tailles. Voir [README](./README.md#icônes-pwa). |

> **Tout est raster** (rendu du bol validé) : l'ombre douce et les volutes corail sont
> conservées sur **toutes** les versions, logo comme icônes. Pas de version vectorielle à plat
> (un aplat SVG ne peut pas porter l'ombre douce). Si un jour un format strictement plat est
> requis (ex. gravure, sérigraphie 1 couleur), on dérivera un pictogramme mono-couleur à ce
> moment-là — ce ne sera pas le logo.

## Mot-logo

« **Po**pote » en serif : `Po` = `--ink`, `pote` = `--brand`. Voir [typography.md](./typography.md).
Le symbole et le mot-logo peuvent s'utiliser ensemble (lockup horizontal : symbole 30–34 px + mot-logo)
ou séparément.

## Zone de protection & tailles

- **Clearspace** : garder autour du logo une marge ≥ la moitié de la hauteur du bol.
- **Taille mini** : 16 px (favicon) ; l'ombre ne se lit plus en dessous de ~24 px, c'est normal.
- Sur fond photo ou coloré, utiliser `popote-mark.png` (bol détouré, fond transparent).

## À ne pas faire

- ❌ Ne pas recolorer le logo en dehors de la palette (terracotta / crème / corail).
- ❌ Ne pas **aplatir** le logo ni lui retirer son ombre / ses volutes corail.
- ❌ Ne pas ajouter de contour, de dégradé marqué ou d'ombre portée supplémentaire.
- ❌ Ne pas étirer / déformer ni faire pivoter.
- ❌ Ne pas poser le bol terracotta sur un fond terracotta (contraste insuffisant) — garder la tuile crème.
