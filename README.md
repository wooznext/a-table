# À table

App de recettes de la famille, alimentée par la base Notion « Recettes ».

- **Nounou** : recettes favorites, quantités recalculées, liste de courses par rayon (hors ligne).
- **Famille** : tri des recettes à la Tinder, favoris, toutes les recettes.

## Fonctionnement

- `scripts/build.py` lit Notion et produit `site/data/recettes.json` (non versionné).
- L'Action GitHub reconstruit et publie sur GitHub Pages à chaque push et chaque nuit (secret `NOTION_TOKEN`).
- Les favoris sont lus/écrits en direct via le workflow n8n « 🥘 Recettes - API favoris » (cases `favori` et `écarté` dans Notion).

## Local

```sh
NOTION_TOKEN=... python3 scripts/build.py
cd site && python3 -m http.server 8765
```
