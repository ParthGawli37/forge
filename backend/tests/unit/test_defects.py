"""Defect rules without a database: life cycle, evidence checks, triage suggestions."""

import struct
import zlib

import pytest

from testforge.defects import evidence, lifecycle, triage
from testforge.models import AttachmentKind, DefectSeverity
from testforge.models import DefectStatus as S


def png(width: int = 2, height: int = 1) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    return (
        evidence.PNG_SIGNATURE
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


# ---------- life cycle ----------


def test_happy_path_through_verification() -> None:
    state = S.NEW
    for to in (S.OPEN, S.IN_PROGRESS, S.FIXED, S.VERIFIED, S.CLOSED):
        move = lifecycle.check(state, to, note="")
        assert not move.reopen
        state = to


@pytest.mark.parametrize("start", [S.FIXED, S.VERIFIED, S.CLOSED])
def test_back_to_open_after_a_fix_is_a_reopen(start: S) -> None:
    assert lifecycle.check(start, S.OPEN, note="").reopen


def test_reopening_a_deferred_defect_is_not_a_reopen() -> None:
    assert not lifecycle.check(S.DEFERRED, S.OPEN, note="").reopen


def test_cannot_skip_verification() -> None:
    with pytest.raises(lifecycle.TransitionError, match="can move to: verified, open"):
        lifecycle.check(S.FIXED, S.CLOSED, note="")


@pytest.mark.parametrize("to", [S.REJECTED, S.DEFERRED])
def test_rejecting_or_deferring_needs_a_reason(to: S) -> None:
    with pytest.raises(lifecycle.TransitionError, match="Say why"):
        lifecycle.check(S.NEW, to, note="  ")
    assert lifecycle.check(S.NEW, to, note="Works as designed").to == to


def test_every_state_has_transitions_and_drafts_need_approval() -> None:
    assert set(lifecycle.TRANSITIONS) == set(S)
    assert lifecycle.allowed(S.DRAFT) == (S.NEW, S.REJECTED)


# ---------- evidence ----------


def test_png_is_recognised_by_content_not_name() -> None:
    item = evidence.classify("shot.txt", png(3, 2))
    assert item.kind == AttachmentKind.IMAGE
    assert (item.width, item.height) == (3, 2)
    assert item.filename == "shot.txt.png"
    assert len(item.sha256) == 64


def test_png_with_huge_canvas_is_refused() -> None:
    with pytest.raises(evidence.EvidenceError, match="10000 pixels"):
        evidence.classify("bomb.png", png(20_000, 1))


def test_text_becomes_a_log_and_binary_is_refused() -> None:
    item = evidence.classify("../../etc/console", b"TypeError: x is undefined\n")
    assert item.kind == AttachmentKind.LOG and item.filename == "console.log"
    with pytest.raises(evidence.EvidenceError, match="PNG screenshot or a UTF-8"):
        evidence.classify("photo.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 20)
    with pytest.raises(evidence.EvidenceError, match="PNG screenshot or a UTF-8"):
        evidence.classify("nul.log", b"abc\x00def")


def test_size_limits() -> None:
    with pytest.raises(evidence.EvidenceError, match="64 KB"):
        evidence.classify("big.log", b"a" * (evidence.MAX_LOG_BYTES + 1))
    with pytest.raises(evidence.EvidenceError, match="empty"):
        evidence.classify("empty.log", b"")


def test_filenames_are_made_safe() -> None:
    assert evidence.safe_filename('a"b<script>.log', AttachmentKind.LOG) == "a_b_script_.log"
    assert evidence.safe_filename("", AttachmentKind.IMAGE) == "screenshot.png"


# ---------- triage ----------


@pytest.mark.parametrize(
    ("text", "severity"),
    [
        ("App crashes when I tap Pay", DefectSeverity.CRITICAL),
        ("Another user's orders are visible", DefectSeverity.CRITICAL),
        ("Coupon field shows server error 500", DefectSeverity.MAJOR),
        ("Typo in the footer", DefectSeverity.TRIVIAL),
        ("Sort order is surprising", DefectSeverity.MINOR),
    ],
)
def test_severity_suggestion(text: str, severity: DefectSeverity) -> None:
    suggestion = triage.suggest_severity(text)
    assert suggestion.severity == severity
    assert suggestion.reasons


def test_words_match_whole_words_only() -> None:
    # "errors" in a name like "terrorist" or "blocks" in "blockchain" must not match
    assert triage.suggest_severity("Blockchain page title").severity == DefectSeverity.MINOR


def test_likely_duplicates_ranked_and_thresholded() -> None:
    existing = [
        (1, "Checkout total wrong with coupon"),
        (2, "Login page logo blurry"),
        (3, "Coupon makes checkout total wrong on mobile"),
    ]
    found = triage.likely_duplicates("Wrong checkout total after coupon", existing)
    assert [c.key for c in found] == [1, 3]
    assert found[0].score >= found[1].score >= triage.DUPLICATE_THRESHOLD
    assert triage.likely_duplicates("", existing) == []
