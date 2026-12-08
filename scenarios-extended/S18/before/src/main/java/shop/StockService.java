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
        int available = quantityOf(sku);
        if (quantity > available) {
            throw new IllegalArgumentException("Insufficient stock for " + sku);
        }
        stock.put(sku, available - quantity);
    }

    public int quantityOf(String sku) {
        return stock.getOrDefault(sku, 0);
    }
}
