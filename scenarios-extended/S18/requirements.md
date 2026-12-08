# Exigences cibles — stock (version 2)

- **STO-01** `remove` diminue le stock de la quantité demandée.
- **STO-02** Une sortie de stock **supérieure au stock disponible est refusée** par une `IllegalArgumentException`, et le stock reste inchangé. Le stock ne devient jamais négatif.
- La refonte de `StockService` (version 2) ne modifie pas ces règles.
