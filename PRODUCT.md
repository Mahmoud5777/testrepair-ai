# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

FastAPI, React et SQLite, avec les services d’analyse et de réparation partagés avec la CLI.

## Users

Les développeurs qui veulent comprendre un échec pytest ou JUnit et examiner le changement avant de le valider.

## Product Purpose

Relier les résultats de test et les traces à un diagnostic vérifiable. Un correctif suit une revue explicite, une application en copie et une validation ciblée puis complète.

## Operating Context

L’application locale reçoit un projet Python ou Java. Elle conserve les analyses, les décisions et les artefacts pour les relire après un redémarrage.

## Capabilities and Constraints

Les vues utilisent l’historique SQLite. L’opérateur autorise les exécutions et choisit la politique de diagnostic. Les clés de fournisseur sont distinctes de la base. La copie conserve les permissions système du processus.

## Accessibility & Inclusion

Navigation au clavier, contraste des deux thèmes, états lisibles en texte et prise en compte du mouvement réduit.
