class Catalog:
    def describe(self, book):
        return {
            "id": book["id"],
            "title": book["title"]
        }
