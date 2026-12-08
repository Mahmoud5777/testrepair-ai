# Exigences cibles — panier (version 2)

- **PAN-01** La méthode d'ajout de lignes du panier est **renommée `add_line`** (ancien nom `add_item`). Son comportement ne change pas : mêmes paramètres, mêmes calculs.
- **PAN-02** Une quantité inférieure ou égale à zéro est refusée par une `ValueError`, et le panier reste inchangé.
- **PAN-03** `subtotal()` retourne la somme prix × quantité et `count()` le nombre total d'articles.
