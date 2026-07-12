# Couleurs — piste « Tablée »

Charte couleur retenue pour Popote. Ton : **convivial, appétit, chaleur du foyer**.
Terre cuite du plat qui sort du four + accent olive.

> Les hex sont aussi disponibles, prêts à l'emploi, dans [`tokens.css`](./tokens.css)
> et [`tokens.json`](./tokens.json).

## Marque

| Rôle | Token | Clair | Sombre | Usage |
|---|---|---|---|---|
| Marque | `--brand` | `#BE5539` | `#E5876B` | Aplats & UI (boutons, onglet actif, accents). Texte **blanc** dessus : OK. |
| Marque · encre | `--brand-ink` | `#973F27` | `#F0A98F` | La marque **en texte** sur fond clair. |
| Marque · voile | `--brand-soft` | `#F6E1D8` | `#3A241B` | Fond des chips/callouts de marque. |

## Accent

| Rôle | Token | Clair | Sombre | Usage |
|---|---|---|---|---|
| Accent | `--accent` | `#7C7A3E` | `#C8C56E` | Olive. Touches secondaires, jamais en concurrence avec la marque. |
| Accent · voile | `--accent-soft` | `#ECEBD5` | `#2E2C18` | Fonds discrets. |

## Fond & encre

| Rôle | Token | Clair | Sombre |
|---|---|---|---|
| Fond | `--bg` | `#F2ECE1` | `#1A1512` |
| Surface | `--surface` | `#FDFBF6` | `#241C17` |
| Surface 2 | `--surface-2` | `#F1E9DC` | `#2E241D` |
| Encre | `--ink` | `#2B2622` | `#F0E7DF` |
| Encre douce | `--ink-soft` | `#625A52` | `#C0B2A6` |
| Encre estompée | `--ink-faint` | `#948B80` | `#8B7E72` |
| Filet | `--line` | `#E7DFD2` | `#322820` |
| Filet fort | `--line-strong` | `#DBD1C1` | `#40332A` |

## Sémantique — **indépendante de l'accent**

Réservée aux états (sûr / à adapter / interdit). Ne jamais l'utiliser comme couleur décorative.

| Rôle | Token | Clair | Voile | Sombre |
|---|---|---|---|---|
| Sûr / OK | `--ok` | `#3E8452` | `#E5F0E6` | `#6DB783` |
| À adapter | `--warn` | `#A9781E` | `#F6ECD3` | `#DBAB4E` |
| Interdit | `--bad` | `#9A2E1E` | `#F4E0DA` | `#E0765C` |

> ⚠️ **Décision de design.** La marque étant terracotta (un rouge chaud), le rouge
> « interdit » est poussé plus **sombre et plus froid** (brique `#9A2E1E`) pour rester
> lisible comme *signal d'alerte* et ne pas se confondre avec la marque. Ne pas les rapprocher.

## Profils — constants sur toutes les pistes

Ce sont des identités de **personnes**, pas la marque : ils ne changent pas si l'on change de charte.

| Profil membre | Token | Clair | Fill (texte blanc) |
|---|---|---|---|
| Profil A (accent rose) | `--member-a` | `#C25E86` | `--member-a-fill` `#B44D74` |
| Profil B (accent bleu) | `--member-b` | `#3B7290` | `--member-b-fill` `#376C89` |

## Nutri-score

Palette universelle A→E, ne dépend pas de la piste : `#1C8B52 · #79B23A · #E4BC2C · #E5892A · #D64A39`.

## Contraste (WCAG 2.1, valeurs mesurées)

| Paire | Ratio | Verdict |
|---|---|---|
| Blanc sur `--brand` (bouton, onglet actif) | **4.62:1** | ✅ AA texte normal |
| Blanc sur `--brand-ink` | 6.87:1 | ✅ AA |
| `--ink` sur `--bg` (texte courant) | 12.73:1 | ✅ AAA |
| `--ink-soft` sur `--bg` | 5.75:1 | ✅ AA |
| `--brand-ink` sur `--brand-soft` (chip) | 5.46:1 | ✅ AA |
| `--bad` sur `--bad-soft` (chip) | 5.94:1 | ✅ AA |
| Blanc sur `--bad` (fill) | 7.54:1 | ✅ AAA |
| `--brand` **en texte** sur `--bg` | 3.93:1 | ⚠️ Gros titres / UI uniquement (≥ 24 px ou 19 px gras). Pour du texte courant, utiliser `--brand-ink`. |
