# Popote — Design System

Identité visuelle de **Popote** (livre de recettes du foyer supervisé par IA).
L'**UX / maquette est figée** — ce dossier ne concerne que l'**identité** : couleur, logo, icônes.

> ℹ️ `mockup/index.html` n'a **pas** été modifié. Ce dossier est autonome : c'est la
> source de vérité de la marque, à brancher sur la maquette quand vous le déciderez.

## Piste retenue — « Tablée » (terracotta)

Ton **convivial, appétit, chaleur du foyer**. La terre cuite du plat qui sort du four,
le bol fumant qu'on pose au centre de la table ; accent **olive** pour l'ancrage.

| | |
|---|---|
| Marque | `#BE5539` terracotta |
| Accent | `#7C7A3E` olive |
| Fond | `#F2ECE1` sable chaud |
| Symbole | bol fumant |

Détails : [`colors.md`](./colors.md) · [`typography.md`](./typography.md) · [`logo.md`](./logo.md).

## Structure

```
design_system/
├── README.md              ← vous êtes ici
├── colors.md              palette complète (clair + sombre) + contrastes WCAG
├── typography.md          piles serif / sans / mono + échelle
├── logo.md                usage du logo & du mot-logo, à-ne-pas-faire
├── tokens.css             variables CSS prêtes à importer (mêmes noms que la maquette)
├── tokens.json            mêmes tokens, format machine
├── manifest.webmanifest   manifeste PWA (couleurs + icônes)
└── assets/
    ├── logo/
    │   ├── popote-logo.png        ⭐ LOGO officiel — bol validé (ombre + volutes corail), 1024²
    │   ├── popote-logo-512.png
    │   └── popote-mark.png        bol détouré (fond transparent)
    └── icons/                     jeu d'icônes app / PWA — même bol ombré (voir plus bas)
```

## Appliquer la charte

`tokens.css` reprend **exactement** les noms de variables de `mockup/index.html`
(`--brand`, `--bg`, `--surface`, `--ok/--warn/--bad`, `--member-a`, `--member-b`…).
Passer à cette charte = **remplacer le bloc `:root`** de la maquette par le contenu de
`tokens.css` (ou l'importer avant le CSS existant). Aucun changement de structure requis.

Le modèle de thème est identique à la maquette : clair par défaut, surcharge
`@media (prefers-color-scheme: dark)`, puis surcharge explicite `:root[data-theme="…"]`
pour que le bouton de thème gagne toujours sur la préférence OS.

## Icônes PWA

Dans `assets/icons/` — **le même bol ombré** (validé), sur tuile crème pleine bord à bord, décliné en toutes tailles :

| Fichier | Taille | Rôle |
|---|---|---|
| `icon-192.png`, `icon-512.png` | 192 / 512 | Icônes PWA `purpose: any` |
| `icon-maskable-192.png`, `icon-maskable-512.png` | 192 / 512 | `purpose: maskable` — bol dans la zone de sûreté centrale, fond crème plein bord à bord |
| `apple-touch-icon-180.png` | 180 | iOS (fond crème opaque) |
| `favicon-16/32/48.png` + `favicon.ico` | 16–48 | Onglet navigateur |

À placer dans le `<head>` (adapter les chemins à l'emplacement réel des fichiers au déploiement) :

```html
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/icons/favicon-32.png">
<link rel="icon" type="image/png" sizes="16x16" href="/icons/favicon-16.png">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon-180.png">
<meta name="theme-color" content="#BE5539" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#1A1512" media="(prefers-color-scheme: dark)">
```

## Provenance & suite

- Le **logo** (`popote-logo.png`) est le bol **validé**, généré avec le modèle image
  **`gemini-3.1-flash-lite-image`** — un **raster** conservé tel quel pour garder son ombre
  douce et ses volutes corail.
- **Toutes les icônes (PWA, favicon, apple-touch) sont ce même bol ombré**, simplement
  redimensionné : le rendu est cohérent partout, l'ombre est conservée sur chaque version.
  (Pas de variante vectorielle à plat : un aplat SVG ne peut pas porter l'ombre douce.)
- Les deux autres pistes explorées (**A · Marmite** prune, **B · Potager** vert) restent
  visibles dans l'artefact de comparaison :
  <https://claude.ai/code/artifact/f1fb7afc-e69b-44b7-9ddc-59d84cdc76b9>
- Prochaine étape possible : brancher `tokens.css` sur la maquette et vérifier les 6 écrans.
