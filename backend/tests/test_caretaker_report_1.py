import json
import pytest
from testforge.agentrun.report import parse, AgentReportError

def test_non_string_action():
    # The 'action' field is an integer; clean() should treat it as empty string, not crash.
    data = json.dumps({
        "scenario": "test",
        "steps": [
            {"status": "passed", "description": "desc", "action": 123}
        ],
        "status": "passed"
    }).encode()
    upload = parse(data)
    assert upload.runs[0].steps[0].action == ""
