# B4 — Validation des réponses et sécurité des patches

## Objectif
Cette sous-partie ajoute une validation locale des unified diffs générés par le modèle. Elle constitue une barrière avant toute application du patch.

## API
`testrepair.ai.patch_validator.validate_patch(patch, scenario_id=None)`

- Retourne `PatchValidation(valid=True, files=..., scenario_id=...)` si le diff respecte les règles.
- Lève `InvalidPatch` si le patch est vide, mal formé, hors périmètre ou neutralise manifestement un test.
- Lorsque `scenario_id` est fourni, seuls les chemins `scenarios/<scenario_id>/tests/...` sont autorisés.

## Contrôles appliqués
- Chemins relatifs uniquement ; refus des chemins absolus, lecteurs Windows, séparateurs inverses et traversées `..`.
- Refus des changements hors du dossier `tests/` du scénario.
- Refus des créations, suppressions et renommages de fichiers.
- Refus des marqueurs pytest `skip`, `skipif`, `xfail`, des appels `pytest.skip`, des assertions triviales (`assert True`) et de certaines neutralisations évidentes.
- Refus de la suppression d'une ligne d'assertion ou d'un contrôle `pytest.raises`.

## Limites et intégration
Ce validateur effectue une analyse statique du diff ; il ne l'applique pas et ne prouve pas la correction sémantique du test. Un patch accepté doit encore être appliqué sur une copie isolée, puis exécuté avec les tests et évalué contre les exigences métier et les références indépendantes.

L'appel doit être effectué par l'orchestrateur après `parse_proposal()` et avant toute application du patch. Pour les diagnostics `bug_probable` et `incertain`, le contrat impose déjà `patch=null` : aucun patch ne doit être appliqué.
