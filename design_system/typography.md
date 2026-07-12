# Typographie

Popote garde son système typographique existant (déjà en place dans `mockup/index.html`) —
il est indépendant de la piste couleur. Aucune webfont : on s'appuie sur des piles
système pour rester rapide, hors-ligne et sans FOUT (important pour une PWA).

## Les trois rôles

| Rôle | Pile | Emploi |
|---|---|---|
| **Serif** (titres, mot-logo) | `'Iowan Old Style','Palatino Linotype', Georgia, 'Times New Roman', serif` | `h1`–`h4`, mot-logo « Popote », noms de jours. Poids 600, `letter-spacing:-.01em`, `text-wrap:balance`. |
| **Sans** (interface, texte) | `system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif` | Corps, boutons, chips, labels, navigation. |
| **Mono** (données) | `ui-monospace,'SF Mono','Cascadia Mono', Menlo, Consolas, monospace` | Codes, hex, valeurs techniques, sources CIQUAL. |

Tokens correspondants : `--serif`, `--sans`, `--mono` (voir [`tokens.css`](./tokens.css)).

## Échelle (reprise de la maquette)

- Titre d'écran : `clamp(26px, 4vw, 34px)` — serif 600
- Titre de section / carte : 15–19 px — serif 600
- Corps : 15 px, `line-height:1.5`
- Eyebrow / label : 11–11.5 px, `600–650`, `letter-spacing:.08–.11em`, `text-transform:uppercase`
- Mot-logo : ~20 px serif 600, `letter-spacing:-.02em`

## Mot-logo

« **Po**pote » : `Po` en `--ink`, `pote` en `--brand`, un seul mot, serif 600.
Toujours accompagné, si la place le permet, du tag `cuisine pour votre foyer`
(sans, 11 px, `uppercase`, `--ink-faint`).
