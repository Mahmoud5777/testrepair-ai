"""Exercise the Java diagnosis, reviewed repair, and build stages with isolated fixtures."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.analysis.java_source import JavaDocument, JUNIT_ANNOTATIONS, JUNIT_ASSERTIONS, walk
from testrepair.persistence import AnalysisStore
from testrepair.pipeline import external_runner
from testrepair.pipeline.external_process import ChildResult
from testrepair.pipeline.git_diff import git_environment
from testrepair.pipeline.patch_guard import canonical_diff
from testrepair.redaction import SecretRedactor
from testrepair.repair.generator import PatchTarget, read_editable_file
from testrepair.repair.guardrails import verify_patch
from testrepair.repair.reporting import render_markdown, repair_report
from testrepair.repair.service import RepairService

SOURCE = "src/main/java/lab/Rates.java"
TEST = "src/test/java/lab/RatesTest.java"
TEST_BODY = """package lab;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertEquals;
class RatesTest {
    @Test void checksRate() { assertEquals(%d, new Rates().rate()); }
    @Test void otherRate() { assertEquals(1, 1); }
}
"""


def write(root, relative, contents):
    destination = root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(contents, encoding="utf-8", newline="\n")
    return destination


def requirement(value):
    tick = chr(96)
    return f"# Requirements\n\n- {tick}lab.Rates.rate(){tick} must return {tick}{value}{tick}.\n"


def source(value):
    return f"package lab;\npublic class Rates {{\n    public int rate() {{ return {value}; }}\n}}\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    original = tmp_path / "Independent Java project"
    write(original, "pom.xml", "<project/>")
    write(original, SOURCE, source(1))
    write(original, TEST, TEST_BODY % 2)
    write(original, "README.md", requirement(2))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    wrapper = write(original, "mvnw.cmd" if os.name == "nt" else "mvnw", "fixture build entry")
    wrapper.chmod(0o755)
    jdk = tmp_path / "JDK fixture"
    for executable in ("java", "javac"):
        write(jdk, f"bin/{executable}" + (".exe" if os.name == "nt" else ""), "").chmod(0o755)
    write(jdk, "release", 'JAVA_VERSION="17.0.18"\n')
    return original, jdk, tmp_path / "saved results"


def run(project):
    original, jdk, storage = project
    return external_runner.ExternalTestRunner().run(
        original, workspace_mode="copy", java_home=jdk, storage_dir=storage, persist=True, timeout=15,
    )


def builder(monkeypatch, outcome="success", *, trace_prefix=""):
    def execute(command, *, cwd, env, timeout):
        compiled = command[-1] == "test-compile"
        actual = int(re.search(r"return (\d+);", (cwd / SOURCE).read_text())[1])
        expected = int(re.search(r"assertEquals\((\d+), new", (cwd / TEST).read_text())[1])
        if outcome == "dependency":
            return ChildResult(command, 1, "Could not resolve a fixture dependency", "", 0.2)
        if compiled:
            return ChildResult(command, int(outcome == "compilation"),
                               "[ERROR] Compilation failure" if outcome == "compilation" else "", "", 0.2)
        targeted = any(item.startswith("-Dtest=") for item in command)
        failure = actual != expected or outcome == "targeted" and targeted
        comparison = (
            f'<failure type="org.opentest4j.AssertionFailedError" message="expected: &lt;{expected}&gt; but was: &lt;{actual}&gt;">'
            'org.opentest4j.AssertionFailedError: unequal\n'
            f' at {trace_prefix}lab.RatesTest.checksRate(RatesTest.java:5)\n</failure>'
        ) if failure else ""
        extra = ""
        if not targeted:
            regression = '<failure type="java.lang.AssertionError">regression</failure>' if outcome == "regression" and actual == 2 else ""
            extra = f'<testcase classname="lab.RatesTest" name="otherRate">{regression}</testcase>'
        report = f'<testsuite><testcase classname="lab.RatesTest" name="checksRate">{comparison}</testcase>{extra}</testsuite>'
        write(cwd, "target/surefire-reports/TEST-lab.RatesTest.xml", report)
        return ChildResult(command, int("<failure" in report), "", "", 0.2)
    monkeypatch.setattr(external_runner, "run_child", execute)


@pytest.mark.parametrize("prefix", ["app//", "app/lab.module@1.0/"])
def test_java_diagnosis_resolves_loader_and_module_frames(project, monkeypatch, prefix):
    builder(monkeypatch, trace_prefix=prefix)
    result = run(project)
    with AnalysisStore(project[2]) as store:
        diagnostic, = DiagnosticService(store).diagnose(result["analysis_id"])["diagnostics"]
    assert diagnostic["test_location"] == {"file": TEST, "line": 5}
    assert diagnostic["contract"]["business_category"] == "bug_probable"


def test_tree_sitter_reads_members_locations_and_assertion_apis():
    annotations = "\n".join(f"@{annotation} void case{index}() {{}}"
                            for index, annotation in enumerate(sorted(JUNIT_ANNOTATIONS - {"Nested"})))
    calls = "\n".join(f"{name}();" for name in sorted(JUNIT_ASSERTIONS))
    document = JavaDocument(f"""package lab;
import static org.junit.jupiter.api.Assertions.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.verify;
class Checks {{
    Checks(int x) {{}}
    @Nested class Inner {{
        {annotations}
        @Test void all() {{
            {calls}
            assertThat(x);
            verify(x);
        }}
    }}
}}""".encode())
    members = list(document.members())
    constructor, = [item for item in members if item.kind == "constructor"]
    assert constructor.signature == "Checks(int x)" and constructor.line == 6 and constructor.owner == "lab.Checks"
    nested = {item.owner for item in members if "Nested" in item.annotations}
    assert nested == {"lab.Checks$Inner"}
    assert set().union(*(set(item.annotations) for item in members)) == JUNIT_ANNOTATIONS
    detected = {document.text(node.child_by_field_name("name")): api for node in walk(document.root)
                if (api := document.assertion_api(node))}
    assert {name for name, api in detected.items() if api == "junit5"} == JUNIT_ASSERTIONS
    assert detected["assertThat"] == "assertj" and detected["verify"] == "mockito"


@pytest.mark.parametrize(("outcome", "expected", "detail"), [
    ("success", "passed", "validated"),
    ("regression", "failed", "regression_detected"),
    ("compilation", "environment_error", "compilation_failed"),
    ("targeted", "failed", "test_failures"),
])
def test_java_source_patch_requires_review_and_checks_the_complete_suite(project, monkeypatch, outcome, expected, detail):
    builder(monkeypatch, outcome)
    original, _, storage = project
    before = (original / SOURCE).read_bytes()
    red = run(project)
    assert red["technical_status"] == "tests_failed"
    with AnalysisStore(storage) as store:
        diagnosis = DiagnosticService(store).diagnose(red["analysis_id"])
        assert diagnosis["business_categories"] == {"bug_probable": 1}
        item, = diagnosis["diagnostics"]
        assert item["test_location"] == {"file": TEST, "line": 5}
        assert item["source_location"] == {"file": SOURCE, "line": 3}
        assert item["contract"]["provider"] is None
        service = RepairService(store)
        patch = service.generate(red["analysis_id"])
        assert patch["patch_type"] == "source_patch" and patch["details"]["generation"]["method"] == "literal_java_ast"
        assert patch["review_status"] == "pending_review"
        with pytest.raises(ValueError, match="explicit approval"):
            service.apply(patch["id"])
        service.review(patch["id"], approve=True)
        applied = service.apply(patch["id"])
        assert (Path(applied["details"]["application"]["workspace_path"]) / SOURCE).read_text() == source(2)
        with pytest.raises(ValueError, match="--trust-project"):
            service.validate(patch["id"], trust_project=False)
    with AnalysisStore(storage) as store:
        validated = RepairService(store).validate(patch["id"], trust_project=True)
        assert validated["status"] == expected and validated["outcome"] == detail
        assert validated["original_integrity"] == "unchanged"
        report = repair_report(store, red["analysis_id"])
        assert report["validation"]["id"] == validated["id"]
        markdown = render_markdown(report)
        assert "Validation JUnit" in markdown and "Compilation" in markdown
    if outcome == "regression":
        assert validated["targeted"]["status"] == "passed" and validated["full"]["status"] == "failed"
        assert validated["comparison"]["regressions"] == ["[. surefire] lab.RatesTest::otherRate"]
    if outcome == "compilation":
        assert validated["compilation"]["error_kind"] == "compilation_error"
        assert validated["targeted"]["execution_id"] is None and not validated["full_suite_executed"]
    if outcome == "targeted":
        assert validated["targeted"]["status"] == "failed" and not validated["comparison"]["target_passed"]
    assert (original / SOURCE).read_bytes() == before and not (original / "target").exists()


def git(root, *arguments):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(root), "-c", "user.name=Fixture", "-c",
         "user.email=fixture@example.invalid", "-c", "core.autocrlf=false", *arguments],
        env=git_environment(root), text=True, timeout=15,
    ).strip()


def test_java_test_patch_changes_only_the_obsolete_expected_literal(project, monkeypatch):
    builder(monkeypatch)
    original, _, storage = project
    write(original, "README.md", requirement(1))
    write(original, TEST, TEST_BODY % 1)
    git(original, "init", "--quiet", "--template=")
    git(original, "add", "--all")
    git(original, "commit", "-qm", "Original rate")
    baseline = run(project)
    assert baseline["passed"] == 2
    write(original, SOURCE, source(2))
    write(original, "README.md", requirement(2))
    git(original, "add", "--all")
    git(original, "commit", "-qm", "Documented rate change")
    head = run(project)
    with AnalysisStore(storage) as store:
        diagnosis = DiagnosticService(store).diagnose(head["analysis_id"], base_analysis_id=baseline["analysis_id"])
        assert diagnosis["business_categories"] == {"test_obsolete": 1}
        assert diagnosis["comparison"]["status"] == "available"
        service = RepairService(store)
        patch = service.generate(head["analysis_id"])
        assert patch["patch_type"] == "test_patch" and patch["files"] == [TEST]
        target = PatchTarget.model_validate(patch["details"]["target"])
        original_file = read_editable_file(original, TEST, extension=".java")
        for changed in (
            "package lab; class RatesTest {}", TEST_BODY % 2 + "invalid syntax",
            (TEST_BODY % 2).replace("assertEquals(2, new Rates().rate());", "assertEquals(2, 2);"),
            (TEST_BODY % 2).replace("@Test void otherRate", "@org.junit.jupiter.api.Disabled @Test void otherRate"),
            (TEST_BODY % 2).replace("assertEquals(2, new Rates().rate());", "try {} catch (Exception ignored) {}"),
        ):
            diff = canonical_diff({TEST: (original_file.text, changed)})
            assert verify_patch(target, original_file, diff, SecretRedactor()).diff is None
        for invalid in (patch["diff"].replace(TEST, "../out.java"), patch["diff"].replace(TEST, "pom.xml"), "not a diff"):
            assert verify_patch(target, original_file, invalid, SecretRedactor()).diff is None
        service.review(patch["id"], approve=True)
        service.apply(patch["id"])
        assert service.validate(patch["id"], trust_project=True)["status"] == "passed"
    assert (original / TEST).read_text() == TEST_BODY % 1 and git(original, "status", "--porcelain") == ""


@pytest.mark.parametrize("technical", [False, True])
def test_java_abstains_without_requirement_or_on_dependency_failure(project, monkeypatch, technical):
    builder(monkeypatch, "dependency" if technical else "success")
    original, _, storage = project
    (original / "README.md").unlink()
    result = run(project)
    with AnalysisStore(storage) as store:
        report = DiagnosticService(store).diagnose(result["analysis_id"])
        contract = report["diagnostics"][0]["contract"]
        assert contract["business_category"] == (None if technical else "uncertain")
        assert contract["technical_status"] == ("environment_error" if technical else "failed")
        decision = RepairService(store).generate(result["analysis_id"])
        assert decision["status"] == "abstained"
        assert decision["reason_code"] == ("environment_error" if technical else "uncertain")


@pytest.mark.skipif(os.getenv("TESTREPAIR_JAVA_NATIVE") != "1", reason="explicit native toolchain and hydrated caches required")
@pytest.mark.parametrize(("tool", "launcher"), [("maven", "mvn"), ("gradle", "gradle")])
def test_real_junit_pass_and_failure_with_hydrated_tools(tmp_path, monkeypatch, tool, launcher):
    if not shutil.which(launcher) or not shutil.which("javac"):
        pytest.skip(f"{launcher} or JDK unavailable")
    project = tmp_path / "native external fixture"
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    if tool == "maven":
        write(project, "pom.xml", """<project>
          <modelVersion>4.0.0</modelVersion><groupId>lab</groupId><artifactId>native</artifactId><version>1</version>
          <properties><maven.compiler.release>17</maven.compiler.release></properties>
          <dependencies><dependency><groupId>org.junit.jupiter</groupId><artifactId>junit-jupiter</artifactId>
          <version>5.11.4</version><scope>test</scope></dependency></dependencies>
          <build><plugins><plugin><artifactId>maven-compiler-plugin</artifactId><version>3.13.0</version></plugin>
          <plugin><artifactId>maven-surefire-plugin</artifactId><version>3.5.2</version></plugin></plugins></build>
        </project>""")
    else:
        write(project, "build.gradle", """plugins { id 'java' }
        repositories { mavenCentral() }
        dependencies { testImplementation 'org.junit.jupiter:junit-jupiter:5.11.4'
          testRuntimeOnly 'org.junit.platform:junit-platform-launcher:1.11.4' }
        test { useJUnitPlatform() }
        """)
    write(project, SOURCE, source(1))
    write(project, TEST, TEST_BODY % 2)
    write(project, "README.md", requirement(2))
    storage = tmp_path / "native storage"
    original = (project / SOURCE).read_bytes()
    red = external_runner.ExternalTestRunner().run(
        project, workspace_mode="copy", persist=True, timeout=120, storage_dir=storage,
    )
    assert red["technical_status"] == "tests_failed" and red["failed"] == 1 and red["passed"] == 1, red
    with AnalysisStore(storage) as store:
        diagnostic = DiagnosticService(store).diagnose(red["analysis_id"])
        assert diagnostic["business_categories"] == {"bug_probable": 1}
        service = RepairService(store)
        patch = service.generate(red["analysis_id"])
        service.review(patch["id"], approve=True)
        service.apply(patch["id"])
        validated = service.validate(patch["id"], trust_project=True, timeout=160)
        assert validated["status"] == "passed" and validated["full_suite_executed"], validated
    assert original == (project / SOURCE).read_bytes()
