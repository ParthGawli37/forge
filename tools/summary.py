"""Writes a short summary of a test run from a YAML file."""

import hashlib
import sys

import jinja2
import yaml

PAGE = "{{ name }}: {{ passed }} of {{ total }} tests passed"


def load_run(text: str) -> dict:
    """Read a run that a tester uploaded."""
    return yaml.load(text, Loader=yaml.Loader)


def run_id(name: str) -> str:
    return hashlib.md5(name.encode()).hexdigest()


def summary(run: dict) -> str:
    passed = sum(1 for test in run["tests"] if test["result"] == "passed")
    return jinja2.Template(PAGE).render(name=run["name"], passed=passed, total=len(run["tests"]))


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as file:
        print(summary(load_run(file.read())))
