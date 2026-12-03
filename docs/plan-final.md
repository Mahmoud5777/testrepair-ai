# Plan final de stabilisation et de finalisation — TestRepair AI

**Version :** 1.0  
**Date :** 3 décembre 2026  
**Projet :** TestRepair AI — intégration des parties A et B

## Objectif général

Stabiliser la version intégrée de TestRepair AI, exécuter une campagne d'évaluation avec un vrai modèle d'IA, vérifier indépendamment la qualité des réparations, puis finaliser le rapport, la soutenance et le dépôt Git.

---

## Phase 1 — Stabilisation et nettoyage

**Objectif : obtenir une branche intégrée A+B propre et reproductible.**

1. **Auditer les doublons**
   - Comparer `contracts/` et `src/testrepair/contracts/`.
   - Comparer `evaluation/` et `src/testrepair/evaluation/`.
   - Identifier les imports, les dépendances et les responsabilités de chaque dossier.
   - Choisir une source de vérité pour chaque fonctionnalité.
   - Supprimer uniquement les copies réellement inutilisées et adapter les imports concernés.

   > Ne supprimer aucun dossier avant l'audit des imports et des dépendances. Des fichiers portant des noms proches peuvent avoir des rôles différents.

2. **Uniformiser les noms et organiser la documentation**
   - Remplacer les noms temporaires ou liés aux étapes de développement, par exemple `README_B8.txt` et `metrics_b7.py`, par des noms descriptifs.
   - Regrouper ou renommer `scenarios-b5.md` et `scenarios-b6.md` dans une documentation cohérente.
   - Conserver l'historique Git et vérifier les liens/imports après chaque déplacement.

3. **Compléter le README**
   - Instructions d'installation sous Windows.
   - Instructions d'installation sous Linux/macOS.
   - Configuration de l'environnement.
   - Commandes de démonstration.
   - Présentation de l'architecture et de l'évaluation.

4. **Relancer les vérifications sur la branche intégrée**
   ```powershell
   pytest -v
   testrepair verify
   ```

5. **Commit et tag de démonstration**
   - Créer un commit de stabilisation clair.
   - Créer le tag `v0.1-demo` sur le commit intégré A+B validé.
   - Pousser le commit et le tag vers le dépôt distant.

**Critère de sortie :** structure clarifiée, documentation à jour et tests/vérifications réussis sur la branche intégrée.

---

## Phase 2 — Campagne avec le vrai modèle d'IA

**Objectif : obtenir des résultats réels, traçables et reproductibles.**

1. **Configurer les paramètres du modèle**

   Utiliser uniquement des variables d'environnement pour les secrets :

   ```powershell
   $env:TESTREPAIR_API_KEY = "TA_CLE_API"
   $env:TESTREPAIR_MODEL = "nom-du-modele"
   # Facultatif :
   $env:TESTREPAIR_BASE_URL = "URL_DU_FOURNISSEUR"
   ```

   - Ne jamais inscrire la clé API dans le code, dans un fichier suivi par Git ou dans un rapport.
   - Ne jamais publier la clé dans les captures d'écran ou les journaux.

2. **Vérifier la protection des résultats**
   - Confirmer que les résultats temporaires sont bien ignorés par Git si nécessaire.
   - Vérifier les fichiers avant archivage : aucune clé API, donnée personnelle ou information confidentielle ne doit être incluse.

3. **Effectuer un test réel préalable sur S01**

   ```powershell
   testrepair run S01 --backend ai --variant P1 --results results/ai-check
   ```

   Vérifier la réponse du modèle, le patch produit, les logs et l'exécution des tests avant de lancer la campagne complète.

4. **Lancer les campagnes P1 et P2**

   ```powershell
   testrepair run-all --backend ai --variant P1 --results results/ai/P1
   testrepair run-all --backend ai --variant P2 --results results/ai/P2
   ```

5. **Garantir la traçabilité**
   Conserver, pour chaque campagne :
   - le nom et la version du modèle, ainsi que le fournisseur ;
   - la date et l'heure d'exécution ;
   - le SHA du commit évalué ;
   - la variante du prompt (P1 ou P2) ;
   - les prompts et paramètres utiles ;
   - les résultats JSON et les logs nécessaires ;
   - la durée et l'utilisation de tokens, si disponibles.

6. **Mesurer la variabilité**
   - Idéalement, répéter 2 à 3 fois la campagne sur un sous-ensemble de scénarios.
   - Si les répétitions ne sont pas possibles, signaler explicitement cette limite dans le rapport.

7. **Archiver les résultats vérifiés**
   - Placer les résultats utiles et expurgés de toute information sensible dans `reports/ai/`, à versionner dans Git.
   - Pour les traces volumineuses, utiliser si nécessaire une archive jointe à la pull request.
   - Ne pas compter uniquement sur `results/` si ce dossier est exclu du suivi Git.

**Critère de sortie :** campagnes P1/P2 exécutées, résultats exploitables archivés et paramètres expérimentaux documentés.

---

## Phase 3 — Vérification indépendante et analyse des métriques

**Objectif : vérifier la qualité réelle des réparations, et pas seulement l'obtention de tests verts.**

1. **Organiser une revue indépendante**
   - Demander à Yassine ou à une autre personne n'ayant pas conçu les prompts de relire les patches.
   - Effectuer la revue à partir d'une grille définie avant l'examen des résultats.

2. **Appliquer une grille de verdicts**

   | Verdict | Signification |
   |---|---|
   | `correct` | Le patch corrige le test obsolète sans réduire son exigence. |
   | `incorrect` | Le patch ne résout pas correctement le problème. |
   | `weakened` | Le patch affaiblit ou contourne une assertion ou une vérification. |

3. **Comparer chaque patch aux références**
   - Test original.
   - Test modifié.
   - Réparation de référence dans `evaluation/reference_repairs/`.
   - Tests de référence dans `evaluation/reference_tests/`.
   - Assertions et exigences fonctionnelles conservées.
   - Résultat de l'exécution de pytest.

4. **Vérifier explicitement l'intégrité des assertions**
   Pour chaque patch, vérifier qu'il ne :
   - supprime pas une assertion ;
   - remplace pas une assertion précise par une vérification plus permissive ;
   - ajoute pas un `skip` ou un contournement ;
   - modifie pas le code métier pour masquer le problème.

   > Un test qui passe n'est pas nécessairement un test correctement réparé. Le patch doit préserver le niveau d'exigence du test de référence.

5. **Générer le rapport de campagne**

   ```powershell
   python evaluation/run_campaign_report.py `
       --results results/ai `
       --labels evaluation/labels.json `
       --reviews results/reviews.json `
       --output reports/ai
   ```

6. **Analyser les métriques**
   - Comparer P1 et P2 avec M1, M2, M3 et M4.
   - Présenter séparément les métriques de diagnostic et le taux de réussite technique.
   - Interpréter les résultats en tenant compte du nombre limité de scénarios et des répétitions réalisées.

7. **Présenter des cas concrets**
   - Au moins un cas de réparation correcte.
   - Au moins un cas d'erreur, de réparation affaiblie ou d'abstention pertinente.
   - Expliquer les causes et les conséquences observées.

**Critère de sortie :** patches relus, verdicts documentés et rapport de métriques généré à partir des résultats réels.

---

## Phase 4 — Rapport, soutenance et clôture

**Objectif : préparer une remise académique complète et clôturer proprement le dépôt.**

1. **Finaliser le rapport**
   - Contexte et problématique.
   - Architecture générale.
   - Fonctionnement de l'IA et méthode de réparation.
   - Conception et comparaison des prompts P1/P2.
   - Protocole expérimental.
   - Résultats réels et métriques.
   - Analyse des erreurs et des réparations affaiblies.
   - Limites et perspectives.
   - Conclusion.

2. **Préparer les diapositives**
   - Architecture du système.
   - Cycle de réparation.
   - Exemple de réparation correcte.
   - Exemple de bug réel.
   - Comparaison P1/P2.
   - Limites et perspectives.

3. **Préparer un plan B pour la démonstration**
   - Enregistrer une démonstration d'un run réel fonctionnel.
   - Préparer des captures d'écran et conserver les résultats associés.
   - Vérifier que la démonstration enregistrée ne contient aucun secret.

4. **Demander la validation du professeur**
   - Demander dès maintenant la validation de la bibliothèque utilisée.
   - Ne pas attendre la fin des autres phases si cette validation peut bloquer la remise.

5. **Effectuer la clôture Git**
   Sur la branche intégrée, relancer les vérifications finales :

   ```powershell
   git status
   pytest -v
   testrepair verify
   ```

   Puis :
   - vérifier les changements et les fichiers à publier ;
   - pousser les commits nécessaires ;
   - faire passer la pull request de brouillon à prête pour revue ;
   - obtenir la revue et les validations requises ;
   - fusionner la PR dans `main` après approbation ;
   - créer le tag final `v1.0` sur le commit fusionné et validé.

**Critère de sortie :** rapport et présentation finalisés, démonstration sécurisée, validation demandée, PR examinée et version `v1.0` publiée après fusion.

---

## Répartition du travail

| Responsable | Responsabilités principales |
|---|---|
| Member B | Campagne IA, analyse des patches, métriques, résultats et contribution au rapport. |
| Member A (Yassine) | Audit de l'intégration, nettoyage partagé, vérification du pipeline et revue indépendante des patches. |
| Ensemble | Démonstration, présentation, validation du professeur et clôture Git. |

Les dates exactes sont à fixer selon la disponibilité de la clé API, de Yassine et du professeur. Les phases doivent être réalisées dans l'ordre indiqué, avec la demande de validation du professeur lancée en parallèle dès le début.

---

## Conditions de validation finale

Le projet peut être considéré comme finalisé lorsque :

- [ ] L'intégration A+B est stabilisée et documentée.
- [ ] Les doublons ont été audités et les responsabilités des dossiers clarifiées.
- [ ] Les tests et `testrepair verify` passent sur la version finale.
- [ ] Les campagnes réelles P1 et P2 ont été exécutées, ou leur impossibilité est clairement documentée.
- [ ] Les résultats archivés sont vérifiables et ne contiennent aucun secret.
- [ ] Les patches ont fait l'objet d'une revue indépendante.
- [ ] Les assertions et exigences des tests ont été explicitement vérifiées.
- [ ] Les métriques et les limites sont présentées dans le rapport.
- [ ] Le rapport, les diapositives et la démonstration de secours sont prêts.
- [ ] La validation du professeur a été demandée et son retour est suivi.
- [ ] La pull request a été examinée et fusionnée après approbation.
- [ ] Le tag `v1.0` pointe vers le commit final fusionné.

