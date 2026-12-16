# Constats : format et règles de fond

Un constat est un objet de `findings.json` (une liste par page) ou de `authority.findings` dans `report.json` :

```json
{"id": "C02", "severity": "élevé", "title": "", "evidence": "", "evidence_type": "jugé", "fix": "", "fix_code": ""}
```

- `id` : l'identifiant du critère (`C02`, `O05`, `T04`…), ou un code court pour un constat hors grille (`SSR`, `ROBOTS`, `LLMS`).
- `severity` : `critique`, `élevé`, `moyen` ou `faible`, rien d'autre.
- `title` : une phrase courte en français, qui dit le défaut.
- `evidence` : la preuve. Pour un constat `jugé`, une citation exacte de la page entre « » ; pour un constat `mesuré`, la valeur relevée par le script (champ de `page.json` ou `domain.json`).
- `evidence_type` : `mesuré` (relevé par un script) ou `jugé` (lu par Claude sur la page), rien d'autre.
- `fix` : le correctif concret, à faire tel quel : la phrase réécrite, la section à ajouter, la balise à changer. Pas de conseil général (« améliorer la clarté »).
- `fix_code` : vide, ou un code prêt à coller : JSON-LD dans `<script type="application/ld+json">`, indenté sur plusieurs lignes ; ou un extrait HTML (balise, tableau, encadré).

## Gravité

| Gravité | Quand |
|---|---|
| `critique` | Un critère bloquant (T04, C01, R10) en échec ; le contenu absent du HTML servi ; la page inaccessible. |
| `élevé` | Un critère `fail` du top GEO (C02, C09, O03, O05, E01, O02) ou d'une dimension pondérée à 20 % ou plus dans le profil ; un robot de recherche IA bloqué. |
| `moyen` | Les autres critères `fail`, et les `partial` du top GEO. |
| `faible` | Les autres critères `partial`. |

L'auditeur peut baisser la gravité d'un cran quand le critère est marginal pour l'intention de la page (ex. critères d'expertise sur une page utilitaire), en l'écrivant dans le constat (« gravité baissée d'un cran : … »). Un critère bloquant (veto) en échec reste `critique`.

## Règles de fond

Ces règles corrigent les erreurs connues des dépôts sources ; elles priment sur ce qu'en disent les fichiers de `references/aaron/`.

1. **llms.txt** : son absence est une information, pas un défaut. Elle ne donne aucun constat de page ; le rapport la mentionne une fois, en dernier, sans gravité. Aucun effet établi sur les moteurs de réponse.
2. **Robots** (table de `references/ai-bots.md`) : bloquer un robot d'entraînement (GPTBot, ClaudeBot, Google-Extended, CCBot, Bytespider) est un choix du propriétaire : au plus une information, jamais un constat de gravité. Bloquer un robot de recherche ou de lecture (OAI-SearchBot, ChatGPT-User, Claude-SearchBot, PerplexityBot) retire le site des réponses de ce moteur : constat `élevé`.
3. **FAQPage** : le balisage aide les machines à lire les questions et réponses. Ne jamais promettre de résultat enrichi dans Google, ni de citation.
4. **Aucun chiffre d'étude, aucun gain chiffré** : pas de « +40 % de citations », pas de nom d'étude, pas de montant en euros ou en dollars, pas de bande de longueur attribuée à une recherche. Un correctif dit ce qu'il faut faire et pourquoi en une phrase, sans promettre de résultat.
5. **Rendu JS** : `ssr.hint` vaut `client` quand le contenu manque du HTML servi. C'est un indice : le dire ainsi dans la preuve.
6. **Citabilité** (`citability` de `page.json`) : un indicateur heuristique par passage, à part de la note. Il peut illustrer un constat, jamais en être la seule preuve.
7. **Search for Agents** (`agent_search` de `domain.json`, la recherche pour agents IA de Cloudflare) : comme llms.txt, une information, jamais un constat ni une action du plan. Le rapport la mentionne seulement si le site passe déjà par Cloudflare (`cloudflare`) ou si elle est active ; ne jamais conseiller de changer d'hébergeur pour l'avoir, ni promettre de citation : aucun effet mesuré, et les requêtes sont facturées au propriétaire du site.

## Modèles JSON-LD pour `fix_code`

Dans `references/schema/` (repris de geo-seo-claude) :

| Fichier | Pour |
|---|---|
| `organization.json` | l'organisation (accueil, à propos) |
| `local-business.json` | une entreprise locale avec adresse et horaires |
| `article-author.json` | un article avec son auteur |
| `product-ecommerce.json` | une fiche produit |
| `software-saas.json` | un logiciel ou service en ligne |
| `website-searchaction.json` | le site et son moteur de recherche interne |

Sans modèle pour le type voulu (`FAQPage`, `HowTo`, `BreadcrumbList`…) : écrire le JSON-LD minimal conforme à schema.org (`@context`, `@type`, les propriétés attendues pour ce type).

Remplir chaque champ avec un fait lu sur la page ou dans `page.json` ; retirer tout champ dont la valeur n'est pas connue (prix, note, date de création, `priceRange`…). Ne jamais inventer d'avis, de note ni de coordonnées. Pour une page de service, partir de `organization.json` et décrire le service avec `Service` (`name`, `description`, `provider`, `areaServed`).
