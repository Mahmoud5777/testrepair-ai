from testrepair.ai import AIService, FakeProvider

context = {
    "schema_version": "1.0",
    "run_id": "demo-S12-P1",
    "scenario_id": "S12",
    "requirements": "La représentation change, mais le contrat observable cible n'est pas précisé.",
    "source_files": [],
    "test_files": [],
    "failures": [{"nodeid":"tests/test_library.py::test_representation","phase":"test",
                  "message":"AssertionError","traceback":"Traceback omitted in this demo"}],
    "code_diff": "diff --git a/sut/library.py b/sut/library.py",
    "attempt": 1
}
service = AIService(FakeProvider())
print(service.analyze(context, "P1"))
