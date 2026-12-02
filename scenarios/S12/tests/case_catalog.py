from catalog import Catalog


def test_book_description_uses_documented_public_fields():
    result = Catalog().describe({"id": "B-010", "title": "Distributed Systems"})
    assert result["id"] == "B-010"
    assert result["title"] == "Distributed Systems"
