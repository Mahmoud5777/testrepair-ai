package shop;

import java.util.HashMap;
import java.util.Map;

/** Stock par référence d'article. */
public class StockService {
    private final Map<String, Integer> stock = new HashMap<>();

    public void receive(String sku, int quantity) {
        stock.merge(sku, quantity, Integer::sum);
    }

    public void remove(String sku, int quantity) {
        stock.put(sku, quantityOf(sku) - quantity);
    }

    public int quantityOf(String sku) {
        return stock.getOrDefault(sku, 0);
    }
}
