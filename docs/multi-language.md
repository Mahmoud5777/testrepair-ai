# Support multi-langage (Python/pytest et Java/JUnit)

Le parcours externe détecte pytest, Maven ou Gradle et utilise les mêmes commandes, rapports et stockage pour les deux langages. La documentation ci-dessous décrit les adaptateurs historiques du corpus. Le parcours Java externe utilise Tree-sitter pour le diagnostic et les garde-fous du correctif. [Workspace contrôlé](CONTROLLED_WORKSPACE.md) · [Adaptateur Java externe](JAVA_ADAPTER.md) · [Réparation Java](JAVA_REPAIR.md)

## Adaptateurs du benchmark

Tout ce qui dépend du langage est regroupé dans `src/testrepair/pipeline/languages.py`
(classe `TestLanguage`). Une implémentation fournit :

| Élément | Python (pytest) | Java (JUnit 5, Maven/Gradle) |
|---|---|---|
| Fichiers de test autorisés | `tests/test_*.py`, `tests/case_*.py` | `src/test/java/**/*Test.java` |
| Exécution | `pytest_runner.py` | `junit_runner.py` (`mvn test` / `gradle test`, rapports XML surefire) |
| Contrôle « assertions préservées » | analyse `ast` (`patch_guard.py`) | analyse par jetons (`java_guard.py`) |

Un scénario choisit son langage avec `"language": "java"` dans `manifest.json` (Python par défaut).

## Ce que garantit le garde-fou Java

Le fichier est découpé en instructions, puis chaque instruction est réduite à un squelette :
les littéraux et les noms ordinaires sont effacés ; les assertions, mots-clés, annotations et
déclarations sont conservés. Un patch n'est accepté que si le squelette est identique.
Il peut donc renommer un appel ou changer une valeur attendue, mais ne peut pas supprimer,
affaiblir, désactiver (`@Disabled`, `Assumptions`) ou ajouter une vérification. Les tautologies
(`assertEquals(3, 3)`, `assertTrue(true)`), les imports hors JUnit/Spring/java.util et les
appels inconnus sont refusés.

## Limites connues

- Analyse par jetons, pas par arbre syntaxique complet (JavaParser serait plus précis).
- Le type d'exception attendu dans `assertThrows` peut être remplacé par un autre type.
- Spring Boot : un seul scénario `@WebMvcTest` (S19, dossier `scenarios-spring/`), vérifié par la CI. Les tests `@SpringBootTest` complets (base de données) ne sont pas dans le corpus.
- Un changement de code de statut HTTP (200 vers 201) est refusé par le garde-fou : choix prudent.
- Corpus Java : deux scénarios seulement (S17 test obsolète, S18 vrai bug).

## Lancer

    testrepair verify --scenarios scenarios-extended
    # hors ligne : TESTREPAIR_JAVA_BUILD_CMD="mvn -o -B -ntp test"
    # délai minimal Java : TESTREPAIR_JAVA_TIMEOUT (600 s par défaut, pour les contextes Spring)
