# Déploiement local avec Docker

Docker Engine ou Docker Desktop en mode conteneurs Linux et Docker Compose 2.24 ou supérieur sont nécessaires. Le build récupère les images Python, Node et Nginx, des paquets Debian, des dépendances Python et npm et la distribution Gradle vérifiée par SHA-256. L’application est publiée sur l’interface loopback uniquement.

## Démarrer une démonstration

Depuis la racine du dépôt, générer un projet dans le dossier monté. Exemple PowerShell.

~~~powershell
python examples/dashboard_demo.py .local-projects/demo
docker compose config --quiet
docker compose up --build --wait
Invoke-RestMethod 'http://127.0.0.1:8080/healthz'
~~~

Ouvrir le dashboard sur `http://127.0.0.1:8080` et détecter `/projects/demo`. Les chemins saisis dans le navigateur sont ceux du serveur Linux. `TESTREPAIR_DOCKER_PROJECTS` sélectionne un autre dossier hôte existant. `TESTREPAIR_DOCKER_PORT` change le port local. [Démonstration guidée](USER_GUIDE.md)

Nginx sert React et relaie `/api`, la santé et la documentation OpenAPI. L’API reste sur le réseau Compose. Le montage `/projects` est en lecture seule et l’API s’exécute avec un utilisateur non privilégié. Les volumes `data` et `configuration` persistent lors de `docker compose down`. Le premier contient SQLite, les artefacts et les copies. Le second contient les réglages et les éventuelles clés configurées localement. `docker compose down -v` supprime ces volumes.

## Dépendances des projets

L’image de l’API fournit Python et pytest, Git, un JDK 17, Maven et Gradle 8.10.2. Les bibliothèques Python du projet et les caches de build Java dépendent du projet. Pour les projets avec des dépendances supplémentaires, préparer une image dérivée ou des caches compatibles à partir d’un environnement de confiance. L’adaptateur Java utilise les caches hors ligne. Un venv Windows monté dans un conteneur Linux n’est pas réutilisable.

Configurer Groq depuis **Paramètres** ou, pour un déploiement piloté par l’environnement, renseigner le bloc Groq dans le fichier local optionnel `.env.docker`. Définir `GROQ_API_KEY` et confirmer le plan gratuit dans `TESTREPAIR_GROQ_FREE_TIER_CONFIRMED`. Les variables du conteneur ont priorité sur les réglages locaux. Les chemins de stockage et de configuration du conteneur sont définis par Compose. [Configuration Groq](LLM_PROVIDERS.md) · [Variables d’exemple](../.env.example)

## Recréer les conteneurs

Avec le même nom de projet Compose, vérifier la santé avant et après la recréation. Rechercher un identifiant d’analyse existant dans **Historique**, puis télécharger un artefact enregistré.

~~~powershell
docker compose ps
docker compose stop --timeout 30
docker compose up --force-recreate --wait
Invoke-RestMethod 'http://127.0.0.1:8080/healthz'
docker compose exec -T api testrepair history --json
~~~

Utiliser `TESTREPAIR_DOCKER_PORT` dans l’URL lorsque le port diffère de 8080. Pour conserver la configuration et les analyses lors d’un arrêt, utiliser `docker compose down`. [Résultat de recréation v1.0.0](MILESTONE_13_VALIDATION_REPORT.md)

## Périmètre de sécurité

Ce Compose déploie l’application pour une utilisation locale. Il ne monte pas le socket Docker et ne lance pas de conteneur distinct pour chaque analyse. Un projet approuvé s’exécute dans le processus utilisateur du service ou ses enfants et peut accéder avec ces droits aux fichiers et au réseau du conteneur, y compris au stockage du service. Utiliser des projets de confiance. [Limites et permissions](SECURITY.md)

Pour diagnostiquer un démarrage, contrôler `docker compose ps` et `docker compose logs api frontend`. S’assurer que le dossier hôte monté existe et que ses fichiers sont lisibles par l’UID 10001 dans le conteneur. Pour éviter un conflit de port local, choisir un autre port dans `TESTREPAIR_DOCKER_PORT`.
