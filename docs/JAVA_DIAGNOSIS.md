# Diagnostiquer un échec JUnit 5

`testrepair analyze <projet> --build-tool maven --storage-dir <dossier>` exécute et enregistre le diagnostic dans le même stockage que pytest. `testrepair diagnose <id>` reprend une exécution enregistrée. Le diagnostic Java utilise l’analyse déterministe locale. `report --analysis-id <id>` lit le diagnostic, tandis que `report <id>` inclut l’exécution, la proposition et sa validation. [Adaptateur](JAVA_ADAPTER.md)

## Preuves exploitées

Tree-sitter Java identifie les déclarations de types, signatures, constructeurs, méthodes, imports, annotations et expressions. Le moteur relie la classe et la ligne d’une trace JUnit au fichier et à la méthode du test, quand le résultat et le fichier sont identifiables. Les marqueurs comprennent `@Test`, `@ParameterizedTest`, `@RepeatedTest`, `@Nested`, `@DisplayName` et les méthodes de préparation et de nettoyage JUnit 5.

Les preuves couvrent les appels JUnit `assertEquals`, `assertNotEquals`, `assertTrue`, `assertFalse`, `assertNull`, `assertNotNull`, `assertThrows`, `assertDoesNotThrow` et `assertAll`. Le moteur reconnaît aussi les entrées AssertJ et Mockito quand les imports et appels permettent de les identifier. Les extraits capturés, les résultats, les chemins et les lignes vérifiées sont consultables dans le rapport.

Pour établir le lien entre un résultat et un littéral réparable, le moteur exige une assertion JUnit 5 `assertEquals` à deux arguments, un appel direct sans argument vers un type résolu, une méthode identifiable et un retour littéral unique dont la valeur correspond au message observé. Les formes complexes restent dans le rapport avec les informations manquantes. La capture porte sur les sources Java UTF-8 des dispositions conventionnelles reconnues et est bornée en taille.

## Choisir la catégorie

Documente le comportement attendu comme un exemple ciblé dans `README.md`, `requirements.md` ou un document couvert par `--requirements-glob`.

```markdown
- `lab.Rates.rate()` must return `2`.
```

- `bug_probable` signifie que le test et l’exigence attendent la même valeur et que la méthode renvoie une valeur différente dans l’exécution observée.
- `test_obsolete` exige une base où le même test passait, un changement d’exigence correspondant au diff Git et un résultat cible conforme à la nouvelle exigence. Enregistre la base et la cible sur la même racine, puis passe `--base-analysis-id <id>` à `analyze` ou à `diagnose`. Le moteur compare les deux états Git propres capturés.
- `uncertain` conserve les preuves et l’information qui manque lorsque l’assertion, l’appel, le résultat ou l’exigence ne sont pas assez établis.
- `environment_error` est le statut technique des erreurs de build ou d’environnement. Les délais et les interruptions possèdent leurs statuts. Aucun de ces résultats n’est traité comme une régression métier.

Les diagnostics répondent au contrat partagé `DiagnosticContractV1`. La présence d’un fichier dans le diff Git aide à localiser un changement. L’attribution de la cause requiert les autres preuves observées. [Réparer un changement justifié](JAVA_REPAIR.md)
