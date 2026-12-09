from forge_app.qa_chat import choices_for, parse_reply


def test_reply_with_a_tool_block_is_split_and_validated() -> None:
    parsed = parse_reply('Sure.\n```forge\n{"tool": "run_steps", "steps": ["click \\"Go\\""]}\n```')
    assert parsed.text == "Sure."
    assert parsed.tool == "run_steps"
    assert parsed.args == {"steps": ['click "Go"']}


def test_plain_reply_and_bad_tool() -> None:
    assert parse_reply("Hello").tool is None
    bad = parse_reply('```forge\n{"tool": "open_app", "app": "not a package"}\n```')
    assert bad.tool is None and bad.error


def test_choice_needed_only_when_ambiguous() -> None:
    inv = {"browsers": [{"id": "chrome", "label": "Chrome"}]}
    args: dict[str, object] = {"url": "https://x.test"}
    assert choices_for("open_website", args, inv) == []
    assert args["target"] == "chrome"
