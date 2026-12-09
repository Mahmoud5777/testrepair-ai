# Validation du Jalon 12

## Résultats

| Vérification | Succès | Échecs | Ignorés | Erreurs |
| --- | ---: | ---: | ---: | ---: |
| Suite Python et Java avant les changements | 479 | 0 | 0 | 0 |
| Suite Python et Java, sept tests API ajoutés | 486 | 0 | 0 | 0 |
| Composants React | 5 | 0 | 0 | 0 |
| Playwright Chromium | 2 | 0 | 0 | 0 |
| Vérification CLI des références S01–S12 | 12 | 0 | 0 | 0 |

La suite finale a pris 633,84 s sur Python 3.13.2 avec les tests JUnit 5 natifs Maven et Gradle activés et leurs caches déjà préparés. Starlette a signalé une dépréciation de HTTPX dans son client de test. Le build TypeScript et Vite, `pip check`, l’aide CLI et la commande `history` ont réussi. Le parcours navigateur comprend un téléchargement Markdown et vérifie que le fichier source ne change pas. Le parcours HTTP examine aussi les exports JSON, diff et artefacts après redémarrage et déplacement du projet. [Jalon 11](MILESTONE_11_VALIDATION.md) · [Procédure de test](TESTING.md)

## Benchmark hors ligne

`verify` a réexercé les 12 références et le pipeline historique simulé a produit 24 exécutions, une par scénario et par variante. Les métriques suivantes proviennent des JSON produits et des labels versionnés. Les diffs des deux variantes étaient identiques par scénario. Les six diffs distincts ont été relus avec les exigences et les références disponibles. Cette mesure caractérise la reproductibilité du corpus avec son fournisseur simulé.

| Mesure | P1 | P2 |
| --- | ---: | ---: |
| Exactitude sur les trois catégories | 12/12 (100 %) | 12/12 (100 %) |
| Exactitude sur les cas déterminés | 10/10 (100 %) | 10/10 (100 %) |
| Précision, rappel et F1 macro | 100 %, 100 %, 100 % | 100 %, 100 %, 100 % |
| Réparations conformes après revue | 6/6 (100 %) | 6/6 (100 %) |
| Fausses réparations sur les bugs | 0/4 (0 %) | 0/4 (0 %) |
| Régression observée parmi les suites après patch | 0/6 (0 %) | 0/6 (0 %) |
| Abstentions sur toutes les analyses | 2/12 (16,7 %) | 2/12 (16,7 %) |
| Abstentions appropriées sur cas ambigus | 2/2 (100 %) | 2/2 (100 %) |
| Durée moyenne de l’exécution du pipeline | 0,799 s | 0,813 s |

Les 6 cas `test_obsolete`, 4 `bug_probable` et 2 `incertain` forment les supports par variante. Les six suites après patch aboutissent chacune avec deux tests réussis, zéro échec et zéro erreur. Le total mur de la commande de vérification et des deux campagnes est de 39,48 s. La revue S01–S03 a vérifié le changement de méthode, de paramètre ou d’accès aux mêmes trois valeurs, avec les assertions conservées. S04–S06 correspondent au déplacement d’import, au nouveau type d’exception et à la limite de cinq emprunts. [Labels](../evaluation/labels.json) · [Références](../evaluation/reference_repairs) · [Protocole](evaluation-protocol.md)

### Rejeu

Dans un environnement virtuel activé, depuis la racine du dépôt, choisir un dossier de résultats neuf.

~~~powershell
testrepair verify --scenarios scenarios
testrepair run-all --scenarios scenarios --backend simulated --variant P1 --max-attempts 1 --results results/validation-m12/P1
testrepair run-all --scenarios scenarios --backend simulated --variant P2 --max-attempts 1 --results results/validation-m12/P2
testrepair report --results results/validation-m12 --labels evaluation/labels.json --output reports/validation-m12
~~~

Pour la métrique de conformité, relire les diffs générés et fournir à `report` l’option `--reviews <fichier.json>`, qui associe chaque ID de run examiné à son verdict. Les attentes des scénarios n’ont pas été modifiées.

## Distribution et démonstration

Le générateur d’exemple et son parcours fonctionnent avec la fixture temporaire Python. L’API du navigateur et la CLI partagent les analyses persistées. Les deux images Docker ont été construites. Le parcours Python est validé via Nginx et l’API conteneurisée, avec relecture du rapport et téléchargement d’un artefact après recréation des conteneurs. La CLI installée dans un venv neuf relit aussi le résultat du parcours Playwright. Le détail Docker et la publication GitHub figurent dans le rapport final. Les tests IA utilisent des réponses HTTP simulées. [Démonstration](USER_GUIDE.md) · [Docker](DOCKER.md) · [Rapport final](MILESTONES_11_12_FINAL_REPORT.md)
