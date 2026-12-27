import pytest
from pydantic import ValidationError

from forge_app.agent_tools import ARGS


def test_arguments_are_cleaned() -> None:
    steps = ARGS["run_steps"].model_validate({"steps": [' click "Go" ', "  "]})
    assert steps.model_dump() == {"steps": ['click "Go"']}
    site = ARGS["open_website"].model_validate({"url": "x.test"})
    assert site.model_dump(exclude_none=True) == {"url": "https://x.test"}


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("open_app", {"app": "not a package"}),
        ("open_app", {"apk": "C:/setup.exe"}),
        ("run_steps", {"steps": [" "]}),
        ("run_suite", {"runner": "rm", "dir": "."}),
    ],
)
def test_bad_arguments_are_refused(tool: str, args: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ARGS[tool].model_validate(args)
