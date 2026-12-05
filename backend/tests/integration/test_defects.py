"""Defects through the API against real Postgres: report, life cycle, evidence, links, triage."""

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor
from tests.unit.test_defects import png

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def _project(app: FastAPI, name: str = "Ada") -> tuple[Actor, str, str]:
    actor = await register_actor(app, name)
    ws = f"/api/v1/w/{actor.workspace_id}"
    project = (await actor.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    return actor, ws, f"{ws}/projects/{project['id']}"


async def _report(actor: Actor, base: str, **fields: object) -> dict[str, object]:
    made = await actor.client.post(
        f"{base}/defects", json={"title": "Coupon breaks total"} | fields
    )
    assert made.status_code == 201, made.text
    body: dict[str, object] = made.json()
    return body


async def test_report_numbers_per_project_and_lists_newest_first(app: FastAPI) -> None:
    ada, ws, base = await _project(app)

    first = await _report(ada, base, severity="major", actual_result=" Total is 0 ")
    second = await _report(ada, base, title="Logo blurry", severity="trivial")

    assert (first["key"], second["key"]) == ("DEF-1", "DEF-2")
    assert first["status"] == "new" and first["reported_by"] == ada.user_id
    assert first["actual_result"] == "Total is 0"
    assert first["allowed_transitions"] == ["open", "in_progress", "rejected", "deferred"]
    page = (await ada.client.get(f"{base}/defects")).json()
    assert [d["key"] for d in page["items"]] == ["DEF-2", "DEF-1"] and page["total"] == 2
    major = (await ada.client.get(f"{base}/defects", params={"severity": "major"})).json()
    assert [d["key"] for d in major["items"]] == ["DEF-1"]
    by_key = (await ada.client.get(f"{base}/defects", params={"q": "def-2"})).json()
    assert [d["title"] for d in by_key["items"]] == ["Logo blurry"]
    by_title = (await ada.client.get(f"{base}/defects", params={"q": "100%_coupon"})).json()
    assert by_title["total"] == 0  # wildcards are escaped
    kinds = [e["kind"] for e in (await ada.client.get(f"{ws}/activity")).json()]
    assert kinds.count("defect.reported") == 2


async def test_life_cycle_with_verification_and_reopen(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    defect = await _report(ada, base)
    url = f"{ws}/defects/{defect['id']}/transition"

    for to in ("open", "in_progress"):
        assert (await ada.client.post(url, json={"to": to})).status_code == 200
    fixed = (await ada.client.post(url, json={"to": "fixed", "build": "1.4.2"})).json()
    assert fixed["fixed_in"] == "1.4.2" and fixed["allowed_transitions"] == ["verified", "open"]
    skip = await ada.client.post(url, json={"to": "closed"})
    assert skip.status_code == 409 and "verified, open" in skip.json()["error"]["message"]

    reopened = (await ada.client.post(url, json={"to": "open", "note": "Still 0 on Safari"})).json()
    assert reopened["reopen_count"] == 1 and reopened["resolution_note"] == "Still 0 on Safari"
    await ada.client.post(url, json={"to": "fixed", "build": "1.4.3"})
    verified = (await ada.client.post(url, json={"to": "verified", "build": "1.4.3"})).json()
    assert verified["verified_in"] == "1.4.3"
    closed = (await ada.client.post(url, json={"to": "closed"})).json()
    assert closed["status"] == "closed" and closed["closed_at"]

    titles = [e["title"] for e in (await ada.client.get(f"{ws}/activity")).json()]
    assert any(t.startswith("Reopened DEF-1") for t in titles)
    assert any("verified in 1.4.3" in t for t in titles)
    xp = (await ada.client.get(f"{ws}/progress")).json()["xp"]
    assert xp == 20  # only the project; defect work earns no XP yet


async def test_reject_needs_reason_and_can_mark_duplicate(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    original = await _report(ada, base)
    repeat = await _report(ada, base, title="Coupon total broken again")
    url = f"{ws}/defects/{repeat['id']}/transition"

    assert (await ada.client.post(url, json={"to": "rejected"})).status_code == 409
    wrong = await ada.client.post(url, json={"to": "open", "duplicate_of_id": original["id"]})
    assert wrong.status_code == 422
    done = await ada.client.post(
        url, json={"to": "rejected", "note": "Duplicate", "duplicate_of_id": original["id"]}
    )
    assert done.json()["duplicate_of_id"] == original["id"] and done.json()["closed_at"]


async def test_edit_fields_and_assign_only_members(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    bob = await register_actor(app, "Bob")
    defect = await _report(ada, base)
    url = f"{ws}/defects/{defect['id']}"

    edited = await ada.client.patch(
        url,
        json={
            "title": "Coupon zeroes the total",
            "severity": "critical",
            "assignee_id": ada.user_id,
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["severity"] == "critical" and edited.json()["assignee_id"] == ada.user_id
    stranger = await ada.client.patch(url, json={"assignee_id": bob.user_id})
    assert stranger.status_code == 422 and "member" in stranger.json()["error"]["message"]
    nulls = await ada.client.patch(url, json={"title": None, "assignee_id": None})
    assert (
        nulls.json()["title"] == "Coupon zeroes the total" and nulls.json()["assignee_id"] is None
    )
    status_ignored = await ada.client.patch(url, json={"status": "closed"})
    assert status_ignored.json()["status"] == "new"


async def test_defect_from_a_failed_test_result(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    case = (
        await ada.client.post(
            f"{base}/test-cases",
            json={"title": "Pay by card", "status": "ready", "steps": [{"action": "Pay"}]},
        )
    ).json()
    run = (await ada.client.post(f"{base}/test-runs", json={"name": "R"})).json()
    result_id = run["results"][0]["id"]

    defect = await _report(ada, base, title="Card declined", test_result_id=result_id)

    assert defect["test_result_id"] == result_id and defect["test_case_id"] == case["id"]
    linked = (await ada.client.get(f"{base}/defects", params={"test_result_id": result_id})).json()
    assert [d["key"] for d in linked["items"]] == ["DEF-1"]

    other, _, other_base = await _project(app, "Cy")
    other_run_result = await other.client.post(
        f"{other_base}/defects", json={"title": "X", "test_result_id": result_id}
    )
    assert other_run_result.status_code == 422


async def test_evidence_png_and_log(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    defect = await _report(ada, base)
    url = f"{ws}/defects/{defect['id']}/attachments"

    shot = await ada.client.post(url, files={"file": ("shot.png", png(4, 3), "image/png")})
    log = await ada.client.post(
        url, files={"file": ("console", b"TypeError: total\n", "text/plain")}
    )
    bad = await ada.client.post(
        url, files={"file": ("x.jpg", b"\xff\xd8\xff" + b"\x00" * 9, "image/jpeg")}
    )

    assert shot.status_code == 201, shot.text
    assert (shot.json()["kind"], shot.json()["width"], shot.json()["height"]) == ("image", 4, 3)
    assert log.json()["kind"] == "log" and log.json()["filename"] == "console.log"
    assert bad.status_code == 422
    image = await ada.client.get(f"{url}/{shot.json()['id']}")
    assert image.headers["content-type"] == "image/png" and image.content == png(4, 3)
    assert image.headers["x-content-type-options"] == "nosniff"
    text = await ada.client.get(f"{url}/{log.json()['id']}")
    assert text.text == "TypeError: total\n" and text.headers["content-disposition"].startswith(
        "attachment"
    )
    detail = (await ada.client.get(f"{ws}/defects/{defect['id']}")).json()
    assert sorted(a["kind"] for a in detail["attachments"]) == ["image", "log"]

    assert (await ada.client.delete(f"{url}/{log.json()['id']}")).status_code == 204
    assert (await ada.client.get(f"{url}/{log.json()['id']}")).status_code == 404


async def test_members_cannot_delete_others_defects_or_evidence(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    defect = await _report(ada, base)
    shot = (
        await ada.client.post(
            f"{ws}/defects/{defect['id']}/attachments",
            files={"file": ("s.png", png(), "image/png")},
        )
    ).json()
    bob = await register_actor(app, "Bob")
    invite = await ada.client.post(f"{ws}/members", json={"email": bob.email})
    assert invite.status_code == 201, invite.text

    assert (
        await bob.client.delete(f"{ws}/defects/{defect['id']}/attachments/{shot['id']}")
    ).status_code == 403
    assert (await bob.client.delete(f"{ws}/defects/{defect['id']}")).status_code == 403
    own = await _report(bob, base, title="Bob's bug")
    assert (await bob.client.delete(f"{ws}/defects/{own['id']}")).status_code == 204
    assert (await ada.client.delete(f"{ws}/defects/{defect['id']}")).status_code == 204


async def test_triage_suggests_severity_and_duplicates(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    existing = await _report(ada, base, title="Checkout total wrong with coupon")
    await _report(ada, base, title="Logo blurry on retina")

    hint = await ada.client.post(
        f"{base}/defects/triage",
        json={"title": "Wrong checkout total after coupon", "actual_result": "App crashes"},
    )

    assert hint.status_code == 200, hint.text
    body = hint.json()
    assert body["severity"] == "critical" and "crash" in body["reasons"][0]
    assert [d["key"] for d in body["duplicates"]] == [existing["key"]]
    excluded = await ada.client.post(
        f"{base}/defects/triage",
        json={"title": "Checkout total wrong with coupon", "exclude_id": existing["id"]},
    )
    assert excluded.json()["duplicates"] == []
