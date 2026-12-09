# Validation du Jalon 11

Le tableau de bord React utilise l’API FastAPI locale et les mêmes services applicatifs que la CLI. La migration `0005` ajoute le suivi des opérations à SQLite. Les rapports et fichiers restent dans le répertoire d’artefacts du stockage choisi. [Architecture](ARCHITECTURE.md) · [Contrat HTTP](API_REFERENCE.md)

## Écrans

- **Vue d’ensemble.** Les totaux, les états, les catégories, les correctifs, le taux de validation, les durées, les appels IA et les projets récents viennent de SQLite. L’état vide a été testé sans base préremplie.
- **Nouvelle analyse.** La détection affiche les métadonnées Python ou Java et l’état Git. Le formulaire accepte les références du diff, une exécution de référence persistée, une cible pytest ou JUnit et les options d’exécution. L’exécution exige une action explicite et utilise la copie contrôlée.
- **Exécution.** Le navigateur suit les étapes enregistrées. La vue montre les commandes, les cas de test, les erreurs, les informations du workspace et les comparatifs disponibles.
- **Diagnostic.** La vue présente catégories, confiance, explications, preuves, lignes de source, exigences et données manquantes. Une erreur d’environnement reste un état technique.
- **Correctifs.** Le diff, les fichiers, les garde-fous, les décisions et les résultats de validation sont visibles. Approbation, application à la copie et validation exigent des actions séparées. Rejet et export du diff sont disponibles.
- **Historique.** Recherche et filtres par projet, dates, langage, catégorie et états, pagination, export et suppression confirmée.
- **Projets.** Affichage du chemin, du langage, du framework et du dernier commit disponible. La dernière analyse et l’historique filtré sont accessibles.
- **Paramètres.** Configuration et ordre des fournisseurs, modèles autorisés, présence des clés, délais, reprises, repli, stockage, rétention et état de Docker. Le test de connexion exige une confirmation. Les thèmes clair et sombre sont disponibles dans la navigation.

## Preuves exécutées

- **Backend.** Les sept tests HTTP couvrent le stockage vide, les erreurs et origines, la génération du correctif, l’approbation et le rejet, l’application, les étapes de validation, les exports, les filtres, les statistiques, la persistance, la reprise, l’annulation, les réglages, le masquage et l’exécution Maven avec JUnit 5. [Tests d’intégration](../tests/integration/test_local_api.py)
- **Composants.** Cinq tests Vitest vérifient l’état vide, les valeurs de la réponse, l’erreur avec reprise, la pagination et l’état d’activité. [Tests React](../frontend/src/components.test.tsx)
- **Navigateur.** Deux tests Playwright passent sur Chromium. Le parcours desktop utilise une fixture Python avec un échec réel puis vérifie les décisions, la validation et le téléchargement. Le parcours de 390 px vérifie la navigation, les thèmes, le mouvement réduit et les réglages masqués. Les captures ont été examinées sur desktop et mobile. [Parcours E2E](../frontend/e2e/dashboard.spec.ts)

Le statut d’activité persiste après redémarrage. En cas d’arrêt inattendu, une opération restée en cours est marquée interrompue et les résultats déjà enregistrés restent lisibles. Une connexion réelle nécessite les identifiants de l’utilisateur et un envoi explicite. [Rapport final](MILESTONES_11_12_FINAL_REPORT.md)
