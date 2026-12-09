# TestRepair AI — Rapport final des Jalons 11 et 12

## Jalon 11

React et FastAPI utilisent les services de la CLI pour détecter, exécuter, diagnostiquer et réparer les projets Python ou Java compatibles. SQLite contient l’historique et l’état des tâches. Les artefacts contrôlés contiennent les rapports, les journaux, les XML et les diffs. Le backend ajoute l’exécution en arrière-plan, le suivi de progression, l’annulation et la récupération après arrêt.

L’API expose projets, analyses, diagnostic, propositions de correctif, décision, application, validation, rapports, artefacts, statistiques et réglages. OpenAPI expose 21 chemins. La référence décrit les routes, les schémas et les statuts HTTP. [API](API_REFERENCE.md) · [Architecture](ARCHITECTURE.md)

Le dashboard comporte huit vues avec des données réelles, un thème sombre bleu nuit, un thème clair, des polices locales et des transitions qui respectent le mouvement réduit. La revue sépare l’approbation, l’application à la copie et la validation. Git sélectionne le diff par référence et l’analyse utilise les fichiers actuels. Une analyse de base enregistrée peut fournir le point de comparaison des tests. [Vues et preuves](MILESTONE_11_VALIDATION.md)

## Jalon 12

- **Régression.** 479 tests avant modification. **486 tests Python et Java réussis** après modification, dont sept nouveaux tests d’API. **Cinq tests React** et **deux tests Playwright** réussis. Aucun échec, test ignoré ou erreur dans ces exécutions finales. Les tests Java natifs incluent Maven et Gradle.
- **Benchmark.** Les 12 scénarios S01–S12 sont vérifiés. Sur P1 et P2 simulés, exactitude 12/12, précision, rappel et F1 macro à 100 %, correctifs relus 6/6, aucune régression observée parmi les six suites après patch, deux abstentions appropriées sur deux cas ambigus. La vérification et les deux campagnes ont pris 39,48 s. [Dénominateurs et procédure](MILESTONE_12_VALIDATION.md)
- **Installation.** Installation éditable neuve à partir de `requirements.lock` et d’un cache de roues, `pip check`, démarrage Uvicorn, migrations, aide CLI, lecture de l’historique, build Vite et tests du navigateur validés. Un projet généré par `examples/dashboard_demo.py` a servi à la démonstration. La CLI du venv neuf a relu la validation du navigateur et les références de ses 27 artefacts.
- **Sécurité vérifiée.** Confirmation de confiance pour l’exécution, décision enregistrée avant application, empreintes et confinement des chemins, contrôles de l’hôte et de l’origine, accès aux artefacts désignés, clés masquées et journaux structurés sans corps de requêtes. La comparaison avant et après la démonstration confirme que les fichiers du projet source restent identiques.
- **Docker.** Les deux images se construisent avec Docker Engine 29.7.2 et Compose 5.5.1. `docker compose config --quiet` et les deux contrôles de santé réussissent. Le parcours Python complet passe par Nginx, conserve le fichier d’origine et retrouve le rapport validé ainsi que `stdout.txt` après `down` et `up` avec les mêmes volumes. OpenJDK 17, Maven 3.8.7 et Gradle 8.10.2 répondent dans le conteneur API. [Déploiement Docker](DOCKER.md)
- **Documentation.** Les procédures locale et Docker, la référence HTTP, les guides utilisateur et développeur, les risques, les réglages des fournisseurs et le protocole de test sont versionnés. [Installation](INSTALLATION.md) · [Guide utilisateur](USER_GUIDE.md) · [Guide développeur](DEVELOPER_GUIDE.md) · [Feuille de route](ROADMAP.md)

## Limites

Le stockage est local et prévu pour une seule instance API par dossier. Une opération interrompue signale l’arrêt et doit être relancée si nécessaire. Les environnements d’exécution et dépendances du projet doivent être présents. L’exécution en copie conserve les permissions du compte TestRepair. L’application Docker n’ajoute pas de bac à sable par projet. Les fournisseurs restent facultatifs. Leurs connexions réelles et leur disponibilité gratuite n’ont pas été vérifiées pendant cette livraison. Il faut des clés utilisateur uniquement pour les fonctions de diagnostic IA hébergé et de vérification de connexion. [Sécurité](SECURITY.md) · [Fournisseurs](LLM_PROVIDERS.md)

## Livraison GitHub

- Branche `feat/milestones-11-12-api-ui-finalization`.
- Commit de départ `c47583739882405a01351ac46697af5bf386ab94`.
- Remote `origin` · [Mahmoud5777/testrepair-ai](https://github.com/Mahmoud5777/testrepair-ai).
- Les 188 fichiers de l’implémentation couvrent le moteur et ses tests en attente des jalons précédents, l’API et sa migration, le client React et ses tests, le déploiement Docker, la démonstration et les guides. Le contrôle de l’index a vérifié l’exclusion des clés, fichiers `.env` locaux, bases, caches et builds. Les deux occurrences détectées appartiennent à une fixture de masquage avec des valeurs de test.
- Commit final d’implémentation `e5f1b46ab8c361bd0d9a2ad8a7aab78ff69adbd9`. [Liste des changements](https://github.com/Mahmoud5777/testrepair-ai/commit/e5f1b46ab8c361bd0d9a2ad8a7aab78ff69adbd9)
- `git push -u origin feat/milestones-11-12-api-ui-finalization` a créé la branche distante. `git ls-remote` a confirmé le SHA du commit d’implémentation. La révision de ce rapport est enregistrée dans le commit de documentation suivant. [Branche publiée](https://github.com/Mahmoud5777/testrepair-ai/tree/feat/milestones-11-12-api-ui-finalization)

## Lancer sous PowerShell

Depuis `C:\Users\User\Documents\ChatGPT\testrepair-ai`, avec les dépendances Python installées.

~~~powershell
.\.venv\Scripts\python.exe -m testrepair.api
~~~

Dans un second terminal, depuis la racine.

~~~powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
~~~

Ouvrir `http://127.0.0.1:5173`. Les commandes Docker et les instructions de configuration figurent dans le guide. [Docker](DOCKER.md) · [Réglages](LLM_PROVIDERS.md)
