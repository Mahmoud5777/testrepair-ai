# Configurer Groq Free

Le mode IA de TestRepair AI 1.0.0 utilise Groq pour les échecs Python éligibles. Le diagnostic déterministe, le générateur de correctifs et le parcours JUnit exploitent les preuves locales. La requête de diagnostic contient des catégories d’échec, des hypothèses locales et des identifiants temporaires de preuves.

## Dans le tableau de bord

1. Dans **Paramètres**, active Groq et conserve le modèle `openai/gpt-oss-20b` ou saisis un modèle autorisé.
2. Saisis une clé liée à une organisation sur le plan **Free**. Coche la confirmation de l’offre gratuite, puis **Enregistrer les paramètres**.
3. Une fois l’état **Configuré** affiché, clique sur **Tester Groq**, puis **Envoyer la requête de test**. Le serveur envoie un message de contrôle générique avec les paramètres enregistrés. La réponse ou la cause expurgée de l’échec s’affiche sur la page.
4. Dans **Nouvelle analyse**, après détection du projet Python, sélectionne **Diagnostic assisté par Groq** pour demander un avis pendant l’analyse.

Les paramètres affichent la présence et la source de la clé. Une clé fournie dans l’environnement a priorité sur la clé locale. Les paramètres imposés par l’environnement sont indiqués par leur nom. [API locale](API_REFERENCE.md)

## Configurer les offres gratuites

Le modèle par défaut est `openai/gpt-oss-20b`. La politique locale accepte également `openai/gpt-oss-120b` et `qwen/qwen3.8-27b`. Vérifie la disponibilité du modèle et le plan **Free** dans l’organisation Groq avant de confirmer. La confirmation de l’offre gratuite est locale. L’API de génération ne fournit pas le plan de facturation de la clé. [Facturation Groq](https://console.groq.com/docs/billing-faqs) · [Limites Groq](https://console.groq.com/docs/rate-limits)

## Configuration en ligne de commande

La CLI et l’API lisent le même fichier privé `~/.testrepair-ai/.env.providers`. `TESTREPAIR_CONFIG_DIR` permet de choisir son répertoire. Sous POSIX, le fichier doit appartenir à l’utilisateur et avoir le mode `600`. Sous Windows, utilise un dossier de profil dont les droits d’accès sont privés. Tu peux laisser le dashboard créer le fichier ou y ajouter seulement le bloc Groq de l’exemple. [Variables d’exemple](../.env.example)

Pour injecter la clé dans une session PowerShell sans afficher la saisie, exécute les commandes ci-dessous. Lance ensuite la CLI ou l’API depuis cette session.

```powershell
$groqInput = Read-Host 'Clé de ton organisation Groq Free' -AsSecureString
$env:GROQ_API_KEY = [System.Management.Automation.PSCredential]::new('groq', $groqInput).GetNetworkCredential().Password
$env:TESTREPAIR_GROQ_FREE_TIER_CONFIRMED = 'true'
$env:TESTREPAIR_GROQ_MODEL = 'openai/gpt-oss-20b'
$env:TESTREPAIR_PROVIDER_ORDER = 'groq'
testrepair doctor --json
```

Sur les autres systèmes, configure les mêmes variables via ton gestionnaire de secrets. Une clé injectée par l’environnement exige la confirmation dans cet environnement. Un ordre vide ou un ordre historique sans `groq` désactive les appels. Les autres noms figurant dans un ancien ordre sont ignorés par la CLI et l’API. `doctor` vérifie la configuration et indique `connectivity: not_checked`. La sonde du dashboard effectue la requête réelle. [Docker](DOCKER.md)

## Lancer et relire

```powershell
$analysisId = Read-Host 'Identifiant d’une analyse Python en échec'
testrepair diagnose $analysisId --backend ai --ai-timeout 20
testrepair show $analysisId
```

Ajouter le même `--storage-dir` à ces commandes si l’analyse se trouve dans un stockage personnalisé. `--model` sélectionne un modèle Groq autorisé. Dans les paramètres du dashboard, le délai et les reprises éventuelles s’appliquent au même fournisseur. Les erreurs d’authentification, de quota, de débit, de délai et de format sont consignées par des motifs prédéfinis. Une réponse absente ou inutilisable laisse la décision au diagnostic déterministe.

Chaque requête de diagnostic produit une ligne `llm_calls` avec le fournisseur, le modèle demandé, le rang, la durée, le statut et `details.fallback_reason`. `details.served_model` est renseigné si la réponse annonce un identifiant de modèle valide. Le rapport présente aussi `advisor.attempts` et `advisor.skipped_providers`. Les réponses brutes du fournisseur et les clés restent dans leur périmètre de traitement. Les appels de sonde figurent dans le journal API expurgé. [Validation Groq](MILESTONE_13_VALIDATION_REPORT.md)

La commande de campagne `run --backend ai` conserve le protocole Groq du benchmark. Utilise `--persist` pour inscrire ses appels dans SQLite, ou le mode simulé pour rejouer S01–S12 hors ligne. [Installation et benchmark](INSTALLATION.md#fournisseur-du-benchmark)
