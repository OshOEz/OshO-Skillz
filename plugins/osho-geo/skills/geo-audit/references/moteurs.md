# Les moteurs de réponse

`scripts/engines.py` pose les mêmes questions à plusieurs moteurs et écrit un fichier par moteur : `$A/chatgpt.json` et `$A/moteurs/<moteur>.json`. `assemble.py` les reprend tous seul. Claude, lui, est interrogé par `WebSearch` (`references/test-citation.md`).

| Moteur | Sans clé | Avec une clé |
|---|---|---|
| `chatgpt` (par défaut) | Chrome, sans compte | gardé dans Chrome ; API seulement avec `--api chatgpt` (`openai`, ou `openrouter`) |
| `google-apercu`, `google-ia` (par défaut) | Chrome : l'Aperçu IA des résultats, et le Mode IA | pas d'API |
| `perplexity` (sur demande) | Chrome : 2 ou 3 questions sans compte, puis il faut se connecter dans l'onglet. **Peu fiable** : le 16 décembre 2026, aucune réponse lue en quatre passages, même connecté ; le dire avant de le lancer | API (`perplexity`, ou `openrouter`) |
| `duckduckgo`, `meta` (sur demande) | Chrome, sans compte, conditions à accepter ; Meta demande un compte après une vingtaine de questions dans la journée | pas d'API |
| `gemini`, `grok` (sur demande) | impossible : compte obligatoire | API (`gemini`, `xai`, ou `openrouter`) |
| `mistral` (sur demande) | impossible : compte obligatoire | API (`mistral` seulement) |

Ordre des clés : celle du moteur, sinon celle d'OpenRouter. Une seule clé OpenRouter couvre donc ChatGPT, Gemini, Grok et Perplexity, avec la recherche propre à chaque moteur (« native »). Pas Mistral : OpenRouter n'offre pas sa recherche, la réponse viendrait d'Exa et non de Mistral. Le rapport écrit « Gemini (API) » ou « Gemini (OpenRouter) ».

Les API, OpenRouter compris, sont **non testées** à ce jour avec une vraie clé. Une réponse d'API vient du modèle nu : elle peut différer de celle de l'application. Par OpenRouter, seules les pages citées sont sûres : sa documentation ne promet ni les recherches lancées ni les pages lues.

Copilot et DeepSeek demandent un compte et ne sont pas pris en charge.

## Déroulé

1. `python3 "$G/scripts/engines.py" list` : dit, pour chaque moteur, s'il passe par le navigateur ou par une clé (laquelle), ou s'il lui manque une clé. N'affiche jamais de clé.
2. Avant chaque lancement, dans le message qui fait valider les questions (ou seul, si elles le sont déjà), proposer les moteurs par défaut, citer les autres, et prévenir : « Une fenêtre Chrome va s'ouvrir, avec un onglet par moteur. Au début, ceux qui ont besoin de toi passent devant, l'un après l'autre : contrôle humain de Google, conditions à accepter. C'est à toi de le faire, tu as 3 minutes à chaque fois. Ensuite ils travaillent seuls, tous en même temps ; si un contrôle revient, son onglet repasse devant et une notification s'affiche. Ne ferme pas la fenêtre. » Compter environ 1 minute par question, quel que soit le nombre de moteurs.
   - Clé enregistrée : dire aussi combien de requêtes payantes partiront : questions à poser × moteurs passant par une clé, et jusqu'à deux fois ce nombre, car une question sans source est reposée une fois.
   - Attendre son accord, avec ou sans clé.
3. Lancer en arrière-plan, avec un délai maximal de 2 heures : `uv run "$G/scripts/engines.py" ask "$A/questions.txt" --out "$A" --engines chatgpt,google-apercu,google-ia`.
4. Le script dit « <moteur> attend une action », et `$A/a-toi.json` existe tant que l'onglet attend (le tableau de bord l'affiche) : le répéter tout de suite à l'utilisateur. Ne jamais résoudre un contrôle, accepter des conditions ni se connecter à sa place, et ne pas relancer dans un nouveau profil pour échapper à la limite d'un site sans compte. Le script ne clique que sur le refus des cookies et sur le « Fermer » d'un panneau qui ne parle d'aucune condition.
5. Code 1 : la dernière ligne de chaque moteur dit pourquoi il s'est arrêté. Avec l'accord de l'utilisateur, relancer une fois la même commande avec `--resume`, qui garde les réponses déjà lues. Ne pas relancer en boucle. Un moteur relevé dans un mode (navigateur, API, OpenRouter) ne se complète pas dans un autre : le script le dit et laisse les réponses telles quelles.

`--no-keys` force le navigateur même quand une clé existe. `--api chatgpt` force l'API d'un moteur nommé.

## Clés API : jamais dans la conversation

Une clé ne doit passer ni par Claude, ni par un fichier du projet, ni par une commande qu'il lance.

- **Enregistrer** : donner à l'utilisateur cette commande, à coller lui-même dans une fenêtre **Terminal** (pas ici, même avec `!`) : `python3 "<G en toutes lettres>/scripts/keys.py" set gemini`. La saisie est masquée. Moteurs : `openai`, `gemini`, `xai`, `perplexity`, `mistral`, `openrouter`. Retirer : `remove`.
- **Où** : dans le trousseau macOS, en un seul élément que personne ne peut lire sans l'accord de l'utilisateur. À chaque audit avec clé, macOS affiche une fenêtre : mot de passe du Mac, puis « Autoriser » (pas « Toujours autoriser »).
- **Où va une clé** : chez son fournisseur seulement ; celle d'OpenRouter, à openrouter.ai seulement.
- **Ce que le modèle voit** : le nom des moteurs qui ont une clé, rien de plus. Ne jamais lancer `keys.py set`, ni lire le trousseau, ni demander la clé.
- **Si l'utilisateur colle une clé dans la conversation** : ne pas l'utiliser. Lui dire de la révoquer chez le fournisseur, d'en créer une autre, et de l'enregistrer par la commande ci-dessus.
- Hors macOS : variables d'environnement `OSHO_GEO_OPENAI_KEY`, etc. Moins sûr : toute commande lancée depuis le même shell peut les lire, celles de Claude comprises. Le dire à l'utilisateur. Les noms habituels (`OPENAI_API_KEY`, `OPENROUTER_API_KEY`…) sont ignorés exprès, pour ne pas dépenser sur une clé prévue pour autre chose.

## Conditions d'utilisation

OpenAI interdit d'extraire les réponses par programme ; Google interdit de contourner ses protections et encadre l'accès automatisé. Le script ne contourne rien, et aucun compte n'est exposé, mais le dire à l'utilisateur avant chaque lancement et le laisser s'en passer. Les API officielles n'ont pas ce problème.

## Lecture

- **Google** donne le titre et le site de ses sources, pas leur adresse. `assemble.py` reconnaît une page auditée à son titre, si une seule page auditée le porte ; sinon la source compte pour le site.
- « Pas de réponse IA » : Google n'a pas affiché d'Aperçu IA. Ce n'est ni un échec du relevé, ni « non cité » : la question sort du total.
- « Non relevé » : la réponse n'a pas pu être lue. Elle sort aussi du total.

## Si un site change

Comme pour ChatGPT (`references/chatgpt.md`, « Si le format change »), le lecteur reconnaît la bonne réponse à son contenu. Quand il n'en reconnaît aucune, `$A/moteurs/<moteur>-inconnu.txt` liste les chemins de clés qui mènent à une adresse web, sans rien d'autre. Adapter alors la fonction `read_<moteur>` d'`engines.py`, avec un cas dans `test_engines.py`.

## Limites à ajouter dans `limits`

- « Moteurs interrogés : une seule passe par question ; les réponses varient d'une fois à l'autre et selon le compte. »
- Avec Google : « Google : sources identifiées par leur titre et leur site, sans adresse exacte. »
- Avec une API : « <moteur> interrogé par son API : la réponse peut différer de celle de l'application. »
- Moteur arrêté en route : « <moteur> : <n> questions sur <total> relevées, <raison>. »
- Fichier resté sur « relevé non terminé » alors qu'`engines.py` s'est arrêté : « <moteur> : relevé interrompu, <n> questions sur <total> relevées. »
