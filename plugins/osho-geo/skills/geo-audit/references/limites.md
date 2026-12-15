# Méthode et limites

Ce que l'audit mesure, juge et ne mesure pas. La section « Méthode et limites » du rapport reprend la méthode d'elle-même ; ce fichier donne les lignes à mettre dans `limits` d'`editorial.json`. Celles que les fichiers ne montreront pas s'écrivent dans `$A/limites.txt` au moment où elles se constatent (`references/regles.md`).

## Mesuré par script

- Balises et titres, JSON-LD, balises robots de la page (`onpage`, `schema` dans `page.json`).
- Texte avant le premier H2, FAQPage, tableaux (`answer_first`).
- Citabilité des passages (`citability`) : indicateur heuristique, à part de la note.
- Accès des robots IA dans robots.txt, présence de llms.txt, présence dans Wikidata (`domain.json`).

## Jugé par Claude

- Les 80 critères CORE-EEAT de chaque page de type accueil, service, article ou autre, avec une citation de la page comme preuve.
- Les constats d'autorité tirés de `domain.json` quand aucun connecteur n'est branché.

## Critères non conditionnels

Le catalogue ne rend conditionnels que certains critères. D'autres, pensés pour des articles (T09 avis authentiques, Ept05 méthode reproductible, E09 synthèse, R05 méthode documentée…), restent comptés sur des pages utilitaires (simulateur, formulaire, page de service) et tirent leur note vers le bas. Le catalogue reste tel quel : l'auditeur note `fail` avec la preuve de l'absence, pas `na`.

## Lignes de `limits`, selon le cas

Toujours :

- « Rendu du contenu : indice tiré du HTML servi, sans navigateur ; une page rendue dans le navigateur peut être mal classée. »
- « Les pages à propos et contact ne sont pas notées : elles servent de preuve aux critères de confiance. »

Selon l'audit :

- Échantillon : « Audit sur un échantillon de <n> pages sur <total> listées dans le plan du site. »
- Sans connecteur : « Autorité du domaine non notée : aucun connecteur Ahrefs ou Semrush. Les liens entrants et le trafic ne sont pas mesurés. »
- Avec connecteur : « Autorité du domaine : partie de l'audit non testée à ce jour avec un compte <outil>. »
- Page non jugée parce que rendue dans le navigateur : « <url> : contenu absent du HTML servi, page non notée. »
- Page utilitaire notée avec des critères pensés pour des articles en échec : « <url> : certains critères pensés pour des articles (T09, Ept05, E09, R05…) sont comptés sur cette page utilitaire et tirent sa note vers le bas. »
- Page dont la note est écartée par `score.py` (`score` à `null`, `thin_dimensions` non vide) : rien à ajouter, la section de la page dit pourquoi.
- Note refusée par `score.py` (code 1) : « <url> : note non calculée, <message d'erreur en français> ».
- Agent de page en échec deux fois : « <url> : page non jugée, le jugement n'a pas abouti. »
- Note d'autorité impossible (connecteur, critère bloquant non observé) : « Autorité du domaine non notée : T03, T05 ou T09 n'ont pas pu être observés. »
- Pages notées un autre jour que celui du rapport (dossier copié pour relancer les moteurs, page rejugée seule ; la date est `observed_at` dans leur `run.json`) : « Pages notées le <date>, avant la date de ce rapport. », ou « Pages notées entre le <date> et le <date>. » Une seule ligne, à remplacer quand des pages sont rejugées.
- Sans validation (l'utilisateur a demandé de tout faire sans l'interroger) : « Test de citation : questions et moteurs retenus sans validation de l'utilisateur. »
- Test de citation : les lignes de `references/test-citation.md`.
- Autres moteurs : les lignes de `references/moteurs.md` et, pour ChatGPT, de `references/chatgpt.md`.
