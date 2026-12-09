# Inventaire des captures TestRepair AI

Les PNG sont classés par partie de la présentation. Le numéro de diapositive renvoie au guide. Les captures de l’interface ont été prises dans Microsoft Edge. Les sorties textuelles portent la mention « extrait » lorsque seuls les champs ou lignes utiles à la présentation sont affichés. Les chemins privés visibles ont été masqués. [Guide de présentation](PRESENTATION_GUIDE.md)

| Fichier PNG | Page ou interface | Fonction démontrée | Diapo | État | Données réelles |
| --- | --- | --- | ---: | --- | --- |
| [01-vue-ensemble.png](01-overview/01-vue-ensemble.png) | Vue d’ensemble | Activité récente, diagnostics, appels Groq et état des validations | 4 | Capturée | Historique réel |
| [02-projets.png](02-project-management/02-projets.png) | Projets | Projets détectés, framework, dernier commit et accès aux analyses | 5 | Capturée | Historique réel |
| [03-details-projet.png](02-project-management/03-details-projet.png) | Nouvelle analyse · Détection | Métadonnées Python, pytest et Git renvoyées après détection | 5 | Capturée | Projet de démonstration inspecté |
| [04-parametres-execution.png](02-project-management/04-parametres-execution.png) | Nouvelle analyse · Paramètres d’exécution | Sélection du diagnostic, des tests et autorisation d’exécution | 5 | Capturée | Formulaire du projet détecté |
| [05-execution-pytest.png](03-testing/05-execution-pytest.png) | Exécution | Résultats individuels et durées de la passe pytest initiale | 6 | Capturée | Analyse Groq du Jalon 13 |
| [06-detail-echec.png](03-testing/06-detail-echec.png) | Exécution · Test déplié | Assertion en échec et trace pytest | 6 | Capturée | Analyse Groq du Jalon 13 |
| [07-diagnostic-groq.png](04-ai-diagnosis/07-diagnostic-groq.png) | Diagnostic | Conclusion Bug probable, confiance et explication | 7 | Capturée | Analyse Groq du Jalon 13 |
| [08-appel-groq-enregistre.png](04-ai-diagnosis/08-appel-groq-enregistre.png) | Rapport JSON · Extrait | Statut accepted, HTTP 200, modèle demandé et servi, durée et jetons | 7 | Capturée | Appel Groq réel et persisté |
| [09-preuves-techniques.png](04-ai-diagnosis/09-preuves-techniques.png) | Diagnostic · Preuves | Observations, références de fichiers et pièces utilisées | 7 | Capturée | Analyse Groq du Jalon 13 |
| [10-proposition-correctif.png](05-patch-repair/10-proposition-correctif.png) | Correctifs | Proposition générée et état À revoir | 8 | Capturée | Analyse CLI réelle de la fixture de présentation |
| [11-diff-garde-fous.png](05-patch-repair/11-diff-garde-fous.png) | Correctifs · Diff | Lignes modifiées, portée et contrôles du correctif proposé | 8 | Capturée | Analyse CLI réelle de la fixture de présentation |
| [12-approbation-explicite.png](05-patch-repair/12-approbation-explicite.png) | Correctifs · Dialogue | Confirmation et note de revue avant décision | 9 | Capturée | Proposition réelle en attente |
| [13-application-copie.png](05-patch-repair/13-application-copie.png) | Correctifs · État appliqué | Approbation enregistrée et application à la copie | 9 | Capturée | Analyse Groq du Jalon 13 |
| [14-validation-regression.png](06-validation/14-validation-regression.png) | Correctifs · Validation | Test ciblé et suite complète après application | 10 | Capturée | Validation du Jalon 13 |
| [15-rapport-artefacts.png](07-reports/15-rapport-artefacts.png) | Rapport et artefacts | Résumé du diagnostic, du correctif et de la validation, liens de téléchargement | 11 | Capturée | Analyse Groq du Jalon 13 |
| [16-export-markdown.png](07-reports/16-export-markdown.png) | Export Markdown · Extrait | Exécutions contenues dans le Markdown téléchargé | 11 | Capturée | Fichier produit par l’API |
| [17-export-json.png](07-reports/17-export-json.png) | Export JSON · Extrait | Validation, phases et liste de régressions exportées | 11 | Capturée | Fichier produit par l’API |
| [18-historique.png](07-reports/18-historique.png) | Historique | Recherche, filtres et analyses enregistrées | 11 | Capturée | Historique réel |
| [19-analyse-reouverte.png](07-reports/19-analyse-reouverte.png) | Exécution · Depuis Historique | Analyse persistée rouverte par clic dans l’historique | 11 | Capturée | Analyse Groq du Jalon 13 |
| [20-cli-execution.png](08-cli-api/20-cli-execution.png) | CLI · Sortie JSON | Exécution réelle de la CLI, nombre de tests et code de sortie | 6 | Capturée | Sortie de testrepair analyze |
| [21-cli-rapport.png](08-cli-api/21-cli-rapport.png) | CLI · Sortie Markdown | Rapport de validation produit depuis le même stockage SQLite | 12 | Capturée | Sortie de testrepair report |
| [22-swagger-fastapi.png](08-cli-api/22-swagger-fastapi.png) | Swagger /docs | Contrat FastAPI exposé par le serveur local | 12 | Capturée | Schéma OpenAPI servi |
| [23-reponse-api.png](08-cli-api/23-reponse-api.png) | GET /api/analyses/{id}/diagnosis | HTTP 200, catégorie du diagnostic et métadonnées Groq | 12 | Capturée | Réponse réelle de FastAPI |
| [24-navigation-laterale.png](09-dashboard-design/24-navigation-laterale.png) | Barre latérale | Liens principaux, vue active et commande de thème | 4 | Capturée | Navigation de l’application en cours |
| [25-parametres-groq-clair.png](09-dashboard-design/25-parametres-groq-clair.png) | Paramètres · Thème clair | Groq configuré, délai, reprises et stockage masqué | 12 | Capturée | État de la configuration réelle |
| [26-vue-ensemble-claire.png](09-dashboard-design/26-vue-ensemble-claire.png) | Vue d’ensemble · Thème clair | Même activité présentée avec le thème clair | 4 | Capturée | Historique réel |
| [27-historique-tablette.png](09-dashboard-design/27-historique-tablette.png) | Historique · Tablette | Disposition des filtres et de la liste à 768 px | 11 | Capturée | Historique réel |
| [28-vue-ensemble-mobile.png](09-dashboard-design/28-vue-ensemble-mobile.png) | Vue d’ensemble · Mobile | Navigation et indicateurs à 390 px | 4 | Capturée | Historique réel |
| [29-parametres-mobile.png](09-dashboard-design/29-parametres-mobile.png) | Paramètres · Mobile | Configuration Groq à 390 px, thème clair | 12 | Capturée | État de la configuration réelle |

## Couverture de la demande

- **Application générale.** Vue d’ensemble (01), projets (02), détails détectés (03), paramètres d’exécution (04), résultats (05) et historique (18).
- **Diagnostic Groq.** Diagnostic (07), preuve de l’appel (08), détail d’échec (06), preuves (09) et rapport (15).
- **Réparation.** Proposition (10), revue (11), confirmation (12), état appliqué (13) et validation après correctif (14).
- **Rapports et historique.** Rapport détaillé (15), export Markdown (16), export JSON (17), liste (18) et analyse rouverte (19).
- **CLI et backend.** Exécution (20), rapport (21), Swagger (22) et réponse FastAPI (23).
- **Qualité du dashboard.** Neuf vues couvertes par 01, 02, 03, 05, 07, 10, 15, 18 et 25. Navigation (24), thème clair et sombre (01, 25, 26), tablette (27) et mobile (28, 29).

## Vérification

Les 29 PNG ont été décodés dans Edge. Les captures de bureau mesurent 2 400 × 1 350 px. Les formats tablette et mobile mesurent 1 536 × 2 048 et 780 × 1 688 px. La barre de navigation est recadrée à 336 × 1 350 px. Tous les liens de fichiers du guide et de l’inventaire ont été vérifiés.

Le contrôle des captures a vérifié les textes affichés et le masquage des chemins. Les empreintes du code applicatif, des projets et du stockage historique correspondent à celles relevées en début de session. La proposition de présentation est restée à l’état **À revoir** après la capture du dialogue. L’état appliqué et la validation proviennent du Jalon 13.
