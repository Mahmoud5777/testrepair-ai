TESTREPAIR AI — B8 RAPPORTS ET EXPERIMENTATION

Contenu
- evaluation/reporting.py : chargement des résultats, fusion des labels, génération JSON/CSV/Markdown.
- evaluation/run_campaign_report.py : commande CLI.
- evaluation/campaign_results.schema.json : schéma indicatif des résultats de campagne.
- docs/experimentation-b8.md : protocole et commande d'utilisation.
- docs/report-template-b8.md : trame d'analyse finale.

Installation
1. Extraire cette archive à la racine du dépôt testrepair-ai.
2. Fusionner les dossiers evaluation et docs.
3. Ne pas remplacer les fichiers existants.

Exécution
La génération des rapports nécessite un export réel des résultats du pipeline.
Exemple PowerShell :

python evaluation\run_campaign_report.py --results results\campaign_results.json --labels evaluation\labels_b5.json evaluation\labels_b6.json --output reports\campaign

La commande produit :
- reports/campaign/campaign_report.json
- reports/campaign/campaign_metrics.csv
- reports/campaign/campaign_report.md

Important
Cette sous-partie ne lance pas de campagne IA elle-même : elle exploite les RunResult
sauvegardés par le pipeline de l'équipe. Aucun résultat d'exemple n'est présenté comme
une mesure réelle. Le générateur n'effectue aucun appel au modèle.
