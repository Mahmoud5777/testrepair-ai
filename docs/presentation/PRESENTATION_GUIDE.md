# Guide pour la présentation de TestRepair AI

Les captures permettent de raconter le parcours de l’échec initial à la validation du correctif. Pour la projection, privilégie un visuel principal par diapositive. Garde les captures de preuves et de sortie technique en réserve pour les questions. [Inventaire complet](SCREENSHOT_INVENTORY.md)

## Provenance des captures

Le jeu principal reprend l’analyse Groq du Jalon 13, `d56f20c7f88f43cdb63e3d632fd7fb9f`, rouverte dans un stockage de consultation. Sur ce projet de démonstration, deux tests pytest ont réellement tourné. L’appel Groq a été accepté, la proposition relue et appliquée à une copie, puis la cible et la suite complète ont réussi.

Le projet **Contrat de facturation** fournit une deuxième exécution réelle, via la CLI, et une nouvelle proposition en attente. Ses captures illustrent la détection et la boîte de confirmation avant décision. Les deux projets ont été préparés pour la démonstration. Les fichiers de sortie et les réponses API restent des preuves d’exécution réelles. Les chemins locaux visibles ont été masqués pour le partage. Les sorties CLI, Markdown, JSON et API sont présentées en extraits dans le navigateur. [Validation du Jalon 13](../MILESTONE_13_VALIDATION_REPORT.md)

## Ordre des diapositives

### 1. Introduction et problème

Pars d’une assertion lisible. Le test attend `2` et le code renvoie `1`. Un échec établit l’écart, puis l’équipe doit décider si l’exigence, le test ou le programme a changé. [Détail de l’échec](03-testing/06-detail-echec.png)

### 2. Objectifs de TestRepair AI

Présente les trois objectifs métier. Reproduire l’échec dans une copie, relier le comportement à des preuves et proposer une correction ciblée lorsque le contrat le permet. Cite les conclusions **Bug probable**, **Test obsolète** et **Incertain**. [Exemple de diagnostic](04-ai-diagnosis/07-diagnostic-groq.png) · [Fonctionnement du diagnostic](../FAILURE_DIAGNOSIS.md)

### 3. Architecture du système

React passe par FastAPI. La CLI Python et l’API appellent les mêmes services applicatifs et lisent le même stockage. L’analyse utilise pytest ou JUnit 5 dans un espace de travail contrôlé. Pour le mode assisté Python, Groq reçoit un contexte borné et sa réponse est validée avant d’être conservée.

```mermaid
flowchart LR
    UI["Dashboard React"] -->|HTTP| API["API FastAPI"]
    API --> Services["Services TestRepair"]
    CLI["CLI TestRepair"] --> Services
    Services --> Runs["Exécutions en copie<br/>pytest / JUnit 5"]
    Services -->|Diagnostic assisté Python| Groq["Groq"]
    Services --> Store["SQLite et fichiers d’artefacts"]
```

[Architecture du dépôt](../ARCHITECTURE.md) · [Contrat API](../API_REFERENCE.md)

### 4. Vue d’ensemble du dashboard

Montre les analyses récentes, la distribution des diagnostics et les validations. Une analyse peut être **Terminée** avec des tests en échec. Le premier statut décrit l’achèvement du traitement, et le second décrit le résultat des tests. Ici, une seule des deux propositions a déjà été validée. Utilise le thème clair ou sombre selon le fond de la projection. [Vue sombre](01-overview/01-vue-ensemble.png) · [Vue claire](09-dashboard-design/26-vue-ensemble-claire.png) · [Navigation](09-dashboard-design/24-navigation-laterale.png)

### 5. Parcours d’analyse d’un projet

Montre le dossier détecté, le framework pytest et les références Git. Le formulaire suivant sépare le choix de la cible de test, le mode de diagnostic et l’autorisation d’exécuter le code de confiance. [Liste des projets](02-project-management/02-projets.png) · [Détection](02-project-management/03-details-projet.png) · [Paramètres d’exécution](02-project-management/04-parametres-execution.png)

### 6. Exécution automatisée des tests

Présente les deux tests de la passe initiale, leurs états et leurs durées. Déplie l’assertion pour montrer la valeur observée. La capture CLI correspond au second projet de démonstration. Elle montre une vraie exécution de `testrepair analyze` et le code de sortie `1` attendu pour un test rouge. [Résultats pytest](03-testing/05-execution-pytest.png) · [Assertion](03-testing/06-detail-echec.png) · [Exécution CLI](08-cli-api/20-cli-execution.png)

### 7. Diagnostic assisté par Groq

Associe le diagnostic métier et l’appel enregistré pour le même identifiant. Groq a servi `openai/gpt-oss-20b` et la réponse a été acceptée. Pour la démonstration, relève le lien entre la conclusion **Bug probable**, la valeur attendue, la valeur observée et les preuves. L’extrait d’appel montre HTTP 200 et les métadonnées conservées. [Diagnostic](04-ai-diagnosis/07-diagnostic-groq.png) · [Appel Groq](04-ai-diagnosis/08-appel-groq-enregistre.png) · [Preuves](04-ai-diagnosis/09-preuves-techniques.png)

### 8. Proposition et revue du correctif

Explique que, pour ces cas, le générateur local utilise le diagnostic et l’exigence pour proposer le remplacement d’un littéral dans `billing/fees.py`. Ouvre le diff et présente les contrôles de portée, de syntaxe et de préservation des tests. [Proposition en attente](05-patch-repair/10-proposition-correctif.png) · [Diff et garde-fous](05-patch-repair/11-diff-garde-fous.png)

### 9. Approbation et application contrôlée

Montre la boîte de confirmation et la note de revue sur la proposition en attente. La capture suivante provient du parcours déjà validé au Jalon 13. Elle présente l’état **Approuvé** puis **Appliqué à la copie**. Le manifeste d’empreintes de ce parcours confirme l’intégrité du dépôt original. [Confirmation d’approbation](05-patch-repair/12-approbation-explicite.png) · [Application enregistrée](05-patch-repair/13-application-copie.png)

### 10. Tests de régression

Le test ciblé passe à **1/1** après l’application. La suite complète passe à **2/2**. La comparaison de cet essai retrouve une liste de régressions vide dans le rapport JSON. Explique l’intérêt de lancer la suite complète même lorsque la cible passe. [Validation affichée](06-validation/14-validation-regression.png) · [Comparaison exportée](07-reports/17-export-json.png)

### 11. Rapports, historique et exports

Montre les liens Markdown et JSON, les artefacts associés et la recherche dans l’historique. La réouverture retrouve le même identifiant d’analyse et ses traces. Les captures d’export montrent des extraits des fichiers réellement téléchargés depuis le dashboard. [Rapport et artefacts](07-reports/15-rapport-artefacts.png) · [Markdown](07-reports/16-export-markdown.png) · [JSON](07-reports/17-export-json.png) · [Historique](07-reports/18-historique.png) · [Analyse rouverte](07-reports/19-analyse-reouverte.png)

### 12. Technologies et interfaces

Cite Python et pytest, Java et JUnit 5, React et Vite, FastAPI et OpenAPI, SQLAlchemy, Alembic et SQLite. Montre le schéma Swagger, une réponse HTTP 200 et la lecture CLI du même historique. Docker est une option de déploiement vérifiée au Jalon 13. [Swagger](08-cli-api/22-swagger-fastapi.png) · [Réponse API](08-cli-api/23-reponse-api.png) · [Rapport CLI](08-cli-api/21-cli-rapport.png) · [Déploiement](../DOCKER.md)

### 13. Résultats de validation du Jalon 13

Indique **487 tests pytest**, dont les parcours JUnit natifs Maven et Gradle, **19 scénarios**, **5 Vitest** et **4 Playwright** réussis. Cite l’appel Groq réel, la réouverture des données SQLite et des artefacts après recréation des conteneurs et les 54 combinaisons vues, formats et thèmes testées. Appuie le résultat avec la comparaison après réparation. [Rapport de validation](../MILESTONE_13_VALIDATION_REPORT.md) · [Résultat après correctif](06-validation/14-validation-regression.png)

### 14. Conclusion et évolutions

Résume le parcours par quatre verbes. Reproduire, diagnostiquer, revoir, valider. Pour les évolutions, mentionne les mises en page Java à configuration dynamique, la preuve d’intégrité du projet Python dans le rapport et la couverture de navigateurs supplémentaires. [Limites et périmètre](../KNOWN_LIMITATIONS.md)

## Captures à privilégier

1. Vue d’ensemble pour situer le produit. [01](01-overview/01-vue-ensemble.png)
2. Résultats pytest et détail de l’assertion pour rendre le problème concret. [05](03-testing/05-execution-pytest.png) · [06](03-testing/06-detail-echec.png)
3. Diagnostic métier et appel enregistré pour établir la provenance de l’analyse. [07](04-ai-diagnosis/07-diagnostic-groq.png) · [08](04-ai-diagnosis/08-appel-groq-enregistre.png)
4. Diff et confirmation pour expliquer le contrôle humain. [11](05-patch-repair/11-diff-garde-fous.png) · [12](05-patch-repair/12-approbation-explicite.png)
5. Validation pour conclure sur les tests relancés. [14](06-validation/14-validation-regression.png)

Pour montrer le responsive, juxtapose l’historique tablette et la vue d’ensemble mobile. [Tablette](09-dashboard-design/27-historique-tablette.png) · [Mobile](09-dashboard-design/28-vue-ensemble-mobile.png) · [Paramètres mobiles](09-dashboard-design/29-parametres-mobile.png)
