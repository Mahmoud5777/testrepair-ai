"""Check the external adapter against descriptors, reports, and controlled subprocesses."""

import os
from pathlib import Path

import pytest

from testrepair.analysis.project_detector import ProjectDetector
from testrepair.persistence import AnalysisStore
from testrepair.pipeline import external_runner
from testrepair.pipeline.external_junit import JavaTestRequest, report_signatures
from testrepair.pipeline.external_process import ChildResult
from testrepair.pipeline.java_reports import JavaReports, classify_build, collect_java_reports
from testrepair.redaction import SecretRedactor


def write(root, path, content):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf-8")
    return file


def test_detects_maven_gradle_modules_wrappers_and_incomplete_layout(tmp_path):
    project = tmp_path / "Java and spaces"
    write(project, "pom.xml", """<project xmlns="http://maven.apache.org/POM/4.0.0">
      <parent><groupId>org.springframework.boot</groupId></parent>
      <properties><java.version>21</java.version></properties>
      <modules><module>app</module></modules>
      <build><plugins><plugin><artifactId>maven-failsafe-plugin</artifactId>
      <executions><execution><goals><goal>verify</goal></goals></execution></executions>
      </plugin></plugins></build>
    </project>""")
    write(project, "app/pom.xml", """<project><dependencies><dependency>
        <groupId>org.junit.jupiter</groupId><artifactId>junit-jupiter</artifactId>
        </dependency></dependencies></project>""")
    write(project, "app/src/main/java/lab/App.java", "class App {}")
    write(project, "app/src/test/java/lab/AppTest.java", "class AppTest {}")
    write(project, "mvnw.cmd", "must never execute during detection")
    write(project, "gradlew.bat", "must never execute during detection")
    write(project, "settings.gradle.kts", 'include(":app")')
    write(project, "app/build.gradle.kts", """
        java { toolchain { languageVersion.set(JavaLanguageVersion.of(17)) } }
        tasks.test { useJUnitPlatform() }
    """)
    detector = ProjectDetector()
    assert detector.detect(project).java.status == "ambiguous"
    maven = detector.detect(project, build_tool="maven")
    assert maven.java.status == "ready" and maven.java.modules == ["app"]
    assert maven.java.junit5 and maven.java.spring_boot and maven.java.integration_tests
    assert maven.java.java_version == "21"
    assert maven.java.wrappers == ["mvnw.cmd", "gradlew.bat"]
    assert maven.test_directories == ["app/src/test/java"] and maven.source_directory == "app/src/main/java"
    gradle = detector.detect(project, build_tool="gradle")
    assert gradle.java.modules == ["app"] and gradle.java.java_version == "17" and gradle.java.junit5

    incomplete = tmp_path / "no valid pom"
    write(incomplete, "pom.xml", "<project")
    assert detector.detect(incomplete).java.status == "incomplete"


def test_xml_aggregation_preserves_partial_reports_and_test_provenance(tmp_path):
    xml = """<testsuites><testsuite name="first">
      <testcase name="works" classname="lab.A" time="0.04"/>
      <testcase name="skipped"><skipped message="optional fixture"/></testcase>
    </testsuite><testsuite name="second">
      <testcase name="broken" classname="lab.B"><failure type="AssertionError" message="unequal">trace</failure></testcase>
      <testcase methodname="error" time="NaN"><error type="IllegalStateException">test crashed</error></testcase>
    </testsuite></testsuites>"""
    stale = write(tmp_path, "app/target/surefire-reports/TEST-old.xml", '<testsuite><testcase name="stale"/></testsuite>')
    before = report_signatures(tmp_path)
    write(tmp_path, "app/target/surefire-reports/TEST-A.xml", xml)
    write(tmp_path, "app/target/surefire-reports/TEST-copy.xml", xml)
    write(tmp_path, "app/target/failsafe-reports/TEST-B.xml", '<testsuite><testcase name="integration"/></testsuite>')
    write(tmp_path, "app/target/failsafe-reports/TEST-unfinished.xml", "")
    reports = collect_java_reports(tmp_path, before, "maven", ["app"], SecretRedactor())
    assert stale.relative_to(tmp_path).as_posix() not in reports.paths
    assert {case.status for case in reports.cases} == {"passed", "skipped", "failed", "error"}
    assert len(reports.cases) == 5 and {item["status"] for item in reports.issues} == {"invalid", "duplicate", "metadata"}
    cases = {case.name: case for case in reports.cases}
    assert cases["works"].details["suite"] == "first" and cases["works"].duration_seconds == 0.04
    assert cases["skipped"].details["skipped_reason"] == "optional fixture"
    assert cases["broken"].exception_type == "AssertionError" and cases["broken"].stack_trace == "trace"
    assert cases["error"].duration_seconds is None and cases["error"].details["method"] == "error"
    assert cases["integration"].details["report_kind"] == "failsafe"
    assert all(case.details["module"] == "app" for case in reports.cases)
    timed_out = ChildResult(("mvn",), None, "", "", 3, "timeout")
    assert classify_build(timed_out, reports, JavaTestRequest())[:2] == ("timeout", "timeout")


@pytest.mark.parametrize(("output", "code", "stop", "status", "issue"), [
    ("[ERROR] Compilation failure", 1, None, "environment_error", "compilation_error"),
    ("Could not resolve org.junit.jupiter:junit-jupiter", 1, None, "environment_error", "dependency_resolution"),
    ("A problem occurred evaluating project ':app'", 1, None, "environment_error", "build_configuration_error"),
    ("No tests found for given includes", 1, None, "environment_error", "test_discovery_error"),
    ("Unrecognized", 1, None, "environment_error", "java_build_error"),
    ("", 0, "cancelled", "cancelled", "cancelled"),
    ("", 0, "launch_error", "environment_error", "launch_error"),
    ("No tests to run", 0, None, "no_tests", "no_tests"),
    ("", 0, None, "report_error", "missing_junit_xml"),
])
def test_classifies_build_errors_separately(output, code, stop, status, issue):
    process = ChildResult(("builder",), code, "", output, 0.1, stop)
    reports = JavaReports([], [], [], None)
    assert classify_build(process, reports, JavaTestRequest())[:2] == (status, issue)


@pytest.mark.parametrize("tool", ["maven", "gradle"])
def test_wrapper_is_preferred_and_records_targeted_execution(tmp_path, monkeypatch, tool):
    project = tmp_path / "Java project"
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.setenv("GROQ_API_KEY", "fixture-secret-java-build-env")
    descriptor = "pom.xml" if tool == "maven" else "build.gradle"
    write(project, descriptor, "<project/>" if tool == "maven" else "tasks.test { useJUnitPlatform() }")
    names = {"maven": ("mvnw", "mvnw.cmd"), "gradle": ("gradlew", "gradlew.bat")}
    wrapper = write(project, names[tool][os.name == "nt"], "unexecuted fixture launcher")
    wrapper.chmod(0o755)
    jdk = tmp_path / "fake JDK"
    for executable in ("java", "javac"):
        write(jdk, f"bin/{executable}" + (".exe" if os.name == "nt" else ""), "").chmod(0o755)
    def run(command, *, cwd, env, timeout):
        assert Path(command[0]) == cwd / wrapper.name
        assert cwd != project and timeout == 20
        assert "GROQ_API_KEY" not in env and "fixture-secret-java-build-env" not in env.values()
        assert Path(env["HOME"]) != Path.home()
        if tool == "maven":
            assert "-Dtest=lab.A#method" in command and command[-1] == "test"
            report = "target/surefire-reports/TEST-A.xml"
        else:
            assert command[-2:] == ("--tests", "lab.A.method")
            report = "build/test-results/test/TEST-A.xml"
        write(cwd, report, '<testsuite name="lab.A"><testcase classname="lab.A" name="method"/></testsuite>')
        return ChildResult(command, 0, "", "", 0.2)
    monkeypatch.setattr(external_runner, "run_child", run)
    result = external_runner.ExternalTestRunner().run(
        project, workspace_mode="copy", java_home=jdk, java_test="lab.A#method",
        storage_dir=tmp_path / "data", persist=True, timeout=20,
    )
    assert result["technical_status"] == "tests_passed" and result["passed"] == 1
    assert result["environment"]["launcher"] == "wrapper"
    with AnalysisStore(tmp_path / "data") as store:
        execution, = store.get_analysis(result["analysis_id"])["test_executions"]
    assert execution["details"]["working_directory"] == result["workspace"]["path"]
    assert execution["details"]["report_paths"] == [execution["test_cases"][0]["details"]["report_path"]]
    assert {path.name for path in project.iterdir()} == {wrapper.name, descriptor}


def test_missing_java_build_tools_and_jdk_are_reported(tmp_path, monkeypatch):
    from testrepair.pipeline import external_junit

    monkeypatch.setattr(external_junit, "_find_on_path", lambda *_args: None)
    assert external_junit.select_java(tmp_path, tmp_path, "maven", None).issue == "missing_java_build_tool"
    wrapper = write(tmp_path, "mvnw.cmd" if os.name == "nt" else "mvnw", "")
    wrapper.chmod(0o755)
    assert external_junit.select_java(tmp_path, tmp_path, "maven", tmp_path / "missing-jdk").issue == "missing_jdk"
