import json
from dataclasses import asdict
from pathlib import Path

import pytest

from contracts.models import RepairContext
from testrepair.ai.prompt_builder import build_prompt
from testrepair.pipeline import java_guard
from testrepair.pipeline.languages import JAVA
from testrepair.pipeline.patch_guard import PatchError
from testrepair.pipeline.scenarios import load_scenario

S19 = Path(__file__).resolve().parents[2] / "scenarios-spring" / "S19"
TEST = (S19 / "tests/shop/GreetingControllerTest.java").read_text("utf-8")
CONTEXT = ({"shop"}, {"GreetingController", "greet", "ShopApplication", "main", "run"})


def edit(old, new):
    assert old in TEST
    return TEST.replace(old, new)


def test_spring_scenario_layout():
    scenario = load_scenario(S19)
    assert scenario.language is JAVA
    assert scenario.allowed_test_files == {"src/test/java/shop/GreetingControllerTest.java"}


def test_expected_spring_repair_is_accepted():
    java_guard.check_edit(TEST, TEST.replace('"/hello"', '"/greeting"'), CONTEXT)


@pytest.mark.parametrize("new", [
    edit('                .andExpect(jsonPath("$.message").value("Hello, Yassine!"));', ";"),
    edit(".andExpect(status().isOk())\n                .andExpect(jsonPath(\"$.message\").value(\"Hello, world!\"))", ""),
    edit('.value("Hello, Yassine!")', ""),
    edit("status().isOk()", "status().isNotFound()"),
    edit("@WebMvcTest(GreetingController.class)", "@WebMvcTest(GreetingController.class)\n@Disabled"),
    edit("    @Autowired\n    private MockMvc mockMvc;", "    private MockMvc mockMvc;"),
])
def test_spring_edits_that_hide_a_defect_are_rejected(new):
    with pytest.raises(PatchError):
        java_guard.check_edit(TEST, new, CONTEXT)


def test_java_prompt_stays_small():
    scenario = load_scenario(S19)
    context = RepairContext("1.0", "r", "S19", scenario.requirements, scenario.after_files,
                            scenario.test_files, (), "diff " * 200, 1)
    assert len(build_prompt(asdict(context), "P1")) < 30_000
    assert json.dumps(asdict(context))
