# Corrections et validation — TestRepair AI

> Note historique fournie avec la première intégration. Le relevé à jour figure dans le [rapport de validation 1.0](docs/validation-v1.md).

## Base analysée
- Archive fournie : `testrepair-ai.zip`
- Branche présente dans l'archive : `integration-parties-a-b`
- Référence locale de branche : `f53f5104896f9ea7eaf210afab48664ec4a144f7`

## Corrections appliquées
1. `src/testrepair/ai/real_provider.py`
   - Le mode JSON Schema strict est utilisé uniquement pour les modèles Groq documentés comme compatibles.
   - En cas de HTTP 400 Groq correspondant à une erreur de validation JSON/schema, une seule tentative de secours est faite en mode `json_object`.
   - La réponse de secours reste soumise au parseur contractuel local et au garde-fou des patchs.
   - Les erreurs HTTP exposent les détails `failed_generation` imbriqués ou à la racine, avec masquage des secrets.
   - Les erreurs 401/403/429 ne déclenchent pas de fallback.

2. `src/testrepair/ai/prompts/p1.txt` et `p2.txt`
   - Suppression de l'exemple concret `find_book` -> `get_book`, qui pouvait biaiser le modèle pour S03.
   - Remplacement par un exemple neutre et consigne explicite de ne jamais recopier le chemin ou les identifiants de l'exemple.

3. Tests
   - Ajout de tests pour le fallback Groq, le non-fallback sur 429, la protection des secrets, les modèles sans support strict documenté et l'absence d'exemple biaisant dans P1/P2.

## Validation effectuée
Les 100 tests collectés ont tous réussi en groupes :
- Tests IA, pipeline, évaluation, scénarios et SUT : 84 passed
- Intégration AI adapter + projet combiné : 5 passed
- Intégration des scénarios assignés : 6 passed
- Autres tests d'intégration pipeline : 4 passed
- Test de délai : 1 passed
- Compilation Python (`compileall`) : réussie

La suite complète en une seule invocation a dépassé la limite d'exécution de l'environnement de travail. Les groupes ont donc été exécutés séparément ; leur total couvre les 100 tests collectés.

## Validation réelle restant à effectuer sur le PC
Aucun appel API Groq réel n'a été effectué pendant cette correction. Il faut vérifier S03 avec la clé déjà présente dans l'environnement Windows avant de relancer une campagne complète.

Depuis la racine du dépôt :

```powershell
.\.venv\Scripts\python.exe -m py_compile src	estrepairieal_provider.py

.\.venv\Scripts\python.exe -m pytest testsi tests\pipeline tests\evaluation tests\scenarios -q

.\.venv\Scripts	estrepair.exe run S03 --backend ai --variant P1 --results .esultsi\groq-fallback-validation --max-attempts 1
```

Résultat attendu pour S03 : `tests_passed` avec le diagnostic `test_obsolete`. Si S03 retourne encore `provider_error`, conserver le nouveau `result.json` et le détail d'erreur affiché ; ne pas relancer immédiatement toute la campagne.

Les erreurs 429 restent des limites/quota du fournisseur et ne sont pas corrigées par le fallback JSON. Ne pas diminuer les garde-fous de patch pour augmenter artificiellement le taux de réussite.
