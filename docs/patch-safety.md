# Validation des réponses et des patches

Le parseur accepte un objet JSON complet, éventuellement dans un bloc Markdown unique. Il valide les six champs et le diagnostic. Seul `test_obsolete` peut produire un patch, tandis que `incertain` exige une information manquante explicite.

Le pipeline applique `apply_test_patch` dans une copie de travail. Il exige des hunks numérotés dont les positions, les compteurs et le contexte correspondent au fichier. Il rejette les marqueurs non unifiés, les diffs sans modification réelle et les chemins hors manifeste.

Lors du premier essai d’un scénario en mode fournisseur P1, le rejet `Expected a numbered unified diff hunk` peut déclencher un seul appel de correction si le diff contient des lignes `@@` nues. Le fournisseur reçoit la proposition initiale et les lignes numérotées des tests concernés. Seuls les en-têtes nus peuvent changer. Le diagnostic, sa justification et le corps du diff sont comparés à l’original avant une validation complète en mode strict.

Cette requête fait partie de la première tentative, y compris avec `--max-attempts 1`. Elle exige un schéma JSON strict avec six propriétés à la racine et aucune propriété supplémentaire, même si la proposition initiale est passée par un autre format. Le prompt présente la proposition sous forme d’objet plat, séparément des lignes de référence. En cas d’erreur de la requête ou de rejet de la correction, le résultat conserve le rejet initial. Les traces de la correction figurent dans `attempt-1/format-correction/` et l’éventuel diff appliqué dans `attempt-1/applied.diff`.

Un rejeu manuel de traces archivées peut demander explicitement `recover_hunks=True`. Ce mode exige un ancrage exact et unique pour reconstruire un hunk. La reprise d’un remplacement sans tout son contexte exige des compteurs excédentaires identiques, des positions cohérentes et des hunks sans chevauchement. Les campagnes utilisent le mode strict par défaut.

Le garde-fou contrôle les fonctions, les assertions et la structure des tests avant toute écriture. Il refuse les changements de structure logique des assertions, les neutralisations évidentes, les imports hors périmètre et les nouveaux appels sans rapport avec le scénario. Le diff canonique passe par `git apply --check`. Après application, le contenu exact est vérifié et pytest est réexécuté. Le pipeline compare la collecte exploitable et le nombre de tests sautés. Chaque tentative repart de la version cible et des tests initiaux.

`proposal.diff` conserve la proposition. `applied.diff` et `applied_patch_path` désignent le diff effectivement appliqué. Le vérificateur historique `testrepair.ai.patch_validator.validate_patch` reste disponible pour analyser un diff seul. La revue indépendante établit l’équivalence métier à partir des exigences et des références. [Revue des patches](../02-revue-patches/README.md)
