# tools/test_summary_safe.py
import pytest
import yaml
from summary import load_run

def test_unsafe_yaml_is_rejected():
    # This YAML attempts to execute a system command via the unsafe loader.
    malicious_yaml = "!!python/object/apply:os.system [\"echo vulnerable\"]"
    # With the unsafe loader the command would be executed; with safe_load it raises an error.
    with pytest.raises(yaml.YAMLError):
        load_run(malicious_yaml)
