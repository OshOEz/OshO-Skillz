# Méthode et limites

Ce que l'audit mesure, juge et ne mesure pas. La section « Méthode et limites » du rapport reprend la méthode d'elle-même ; ce fichier donne les lignes à mettre dans `limits` d'`editorial.json`.

## Mesuré par script

- Balises et titres, JSON-LD, balises robots de la page (`onpage`, `schema` dans `page.json`).
- Texte avant le premier H2, FAQPage, tableaux (`answer_first`).
- Citabilité des passages (`citability`) : indicateur heuristique, à part de la note.
- Accès des robots IA dans robots.txt, présence de llms.txt, présence dans Wikidata (`domain.json`).

## Jugé par Claude

- Les 80 critères CORE-EEAT de chaque page de type accueil, service, article ou autre, avec une citation de la page comme preuve.
- Les constats d'autorité tirés de `domain.json` quand aucun connecteur n'est branché.

## Lignes de `limits`, selon le cas

Toujours :

- « Rendu du contenu : indice tiré du HTML servi, sans navigateur ; une page rendue dans le navigateur peut être mal classée. »
- « Les pages à propos et contact ne sont pas notées : elles servent de preuve aux critères de confiance. »

Selon l'audit :

- Échantillon : « Audit sur un échantillon de <n> pages sur <total> listées dans le plan du site. »
- Sans connecteur : « Autorité du domaine non notée : aucun connecteur Ahrefs ou Semrush. Les liens entrants et le trafic ne sont pas mesurés. »
- Avec connecteur : « Autorité du domaine : partie de l'audit non testée à ce jour avec un compte <outil>. »
- Page non jugée parce que rendue dans le navigateur : « <url> : contenu absent du HTML servi, page non notée. »
- Page dont la note est écartée par `score.py` (`score` à `null`, `thin_dimensions` non vide) : rien à ajouter, la section de la page dit pourquoi.
- Note refusée par `score.py` (code 1) : « <url> : note non calculée, <message d'erreur en français> ».
- Test de citation : les lignes de `references/test-citation.md`.
