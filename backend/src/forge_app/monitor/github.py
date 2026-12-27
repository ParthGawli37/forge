"""Reads one GitHub repository's recent activity. Only GET requests, only to api.github.com.

Everything here is a rule, not a guess: an item needs the user when GitHub says so (a review
request, an assignment) or when someone writes their @name.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from forge_core.errors import InvalidError
from forge_core.monitor.service import NewItem

API = "https://api.github.com"
SITE = "https://github.com/"
TIMEOUT_SECONDS = 20
PAGE = 100
MAX_PAGES = 5
MAX_REVIEWED_PULLS = 50
FIRST_LOOK = timedelta(days=7)
# Read a little before the last check again: GitHub's lists can lag. Known items are skipped.
OVERLAP = timedelta(minutes=10)
# A commit can be written days before it is pushed, so commits are listed further back.
COMMIT_LOOKBACK = timedelta(days=14)

_REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}")
_NUMBER = re.compile(r"(?<![\w/&])#(\d{1,9})\b")


class GitHubError(Exception):
    """A check failed. The message is shown to the user and never contains the token."""


def repo_name(text: str) -> str:
    """``owner/name`` from what the user pasted: a link, an SSH address or the name itself."""
    value = text.strip()
    value = re.sub(r"^(https?://(www\.)?github\.com/|git@github\.com:)", "", value, flags=re.I)
    value = "/".join(re.split(r"[?#]", value)[0].strip("/").split("/")[:2])
    value = value.removesuffix(".git").lower()
    if not _REPO.fullmatch(value) or value.split("/")[1] in (".", ".."):
        raise InvalidError("Paste a GitHub repo link, such as https://github.com/owner/name.")
    return value


@dataclass(frozen=True, slots=True)
class Activity:
    items: list[NewItem]
    checked_until: datetime
    note: str | None = None


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _login(user: Any) -> str:
    return str(user.get("login") or "") if isinstance(user, dict) else ""


def _link(row: dict[str, Any]) -> str:
    url = str(row.get("html_url") or "")
    return url if url.startswith(SITE) else ""


class GitHubReader:
    def __init__(
        self,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._token = token
        self._transport = transport  # tests pass httpx.MockTransport; None means the network
        self._clock = clock

    async def read(self, repo: str, checked_until: datetime | None) -> Activity:
        """What happened in ``repo`` since ``checked_until`` (the last week on a first look)."""
        now = self._clock()
        first = checked_until is None
        since = now - FIRST_LOOK if checked_until is None else checked_until - OVERLAP
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "forge-monitor",
        }
        async with httpx.AsyncClient(
            base_url=API,
            headers=headers,
            transport=self._transport,
            timeout=TIMEOUT_SECONDS,
            follow_redirects=True,  # a renamed repo; httpx drops the token for another host
        ) as http:
            look = _Look(http, f"/repos/{repo}", since, now, first)
            try:
                return await look.run()
            except httpx.HTTPError as exc:
                raise GitHubError("FORGE could not reach GitHub.") from exc


class _Look:
    """One check of one repository."""

    def __init__(
        self, http: httpx.AsyncClient, base: str, since: datetime, now: datetime, first: bool
    ) -> None:
        self.http = http
        self.base = base
        self.since = since
        self.now = now
        self.first = first
        self.me = ""
        self.items: list[NewItem] = []
        self.cut: list[str] = []
        self.reviews: dict[int, list[dict[str, Any]]] = {}

    async def _get(self, path: str, what: str, params: dict[str, Any] | None = None) -> Any:
        response = await self.http.get(path, params=params)
        code = response.status_code
        if code == 200:
            try:
                return response.json()
            except ValueError as exc:
                raise GitHubError("GitHub sent an answer FORGE could not read.") from exc
        if code in (409, 410):  # an empty repository, or issues switched off
            return []
        if code == 401:
            raise GitHubError("GitHub refused the token. It may have expired: create a new one.")
        if code == 429 or (code == 403 and response.headers.get("x-ratelimit-remaining") == "0"):
            raise GitHubError("GitHub's request limit is used up. FORGE will try again soon.")
        if code == 403:
            raise GitHubError(f"The token can't read {what}. Give it read-only access to that.")
        if code == 404:
            raise GitHubError(
                "GitHub can't find that repo with this token. Check the link, that the token "
                "includes the repo, and that your organisation has approved it."
            )
        raise GitHubError(f"GitHub answered with an error ({code}).")

    async def _pages(
        self, path: str, what: str, params: dict[str, Any], stop: str | None = None
    ) -> list[dict[str, Any]]:
        """Up to ``MAX_PAGES`` pages. ``stop`` names a date field sorted newest first: rows from
        before ``since`` end the reading."""
        rows: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            batch = await self._get(
                self.base + path, what, {**params, "per_page": PAGE, "page": page}
            )
            if not isinstance(batch, list):
                raise GitHubError("GitHub sent an answer FORGE could not read.")
            for row in batch:
                if stop is not None:
                    changed = _when(row.get(stop))
                    if changed is not None and changed < self.since:
                        return rows
                rows.append(row)
            if len(batch) < PAGE:
                return rows
        self.cut.append(what)
        return rows

    def _recent(self, value: Any) -> datetime | None:
        when = _when(value)
        return when if when is not None and when >= self.since else None

    def _mentions_me(self, text: str, author: str) -> bool:
        if not self.me or author.lower() == self.me.lower():
            return False
        return bool(re.search(rf"(?<![\w/.@-])@{re.escape(self.me)}(?![\w-])", text, re.I))

    async def run(self) -> Activity:
        await self._get(self.base, "the repo")  # says clearly when the repo itself is out of reach
        me = await self._get("/user", "your GitHub name")
        self.me = _login(me)
        stamp = self.since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        newest = {"state": "all", "sort": "updated", "direction": "desc"}
        pulls = await self._pages("/pulls", "Pull requests", newest, stop="updated_at")
        for row in pulls:
            self._pull(row)
        for row in await self._pages("/issues", "Issues", {**newest, "since": stamp}):
            if "pull_request" not in row:
                self._issue(row)
        await self._commits()
        changed = {"since": stamp, "sort": "updated", "direction": "asc"}
        for row in await self._pages("/issues/comments", "Issues", changed):
            self._comment(row, "comment")
        for row in await self._pages("/pulls/comments", "Pull requests", changed):
            self._comment(row, "code-comment")
        if len(pulls) > MAX_REVIEWED_PULLS:
            self.cut.append("Reviews")
        for row in pulls[:MAX_REVIEWED_PULLS]:
            for review in await self._reviews(row["number"]):
                self._review(review, row)

        if self.first:  # what already waits for the user, however old it is
            still_open = {"state": "open", "sort": "updated", "direction": "desc"}
            pulls = await self._pages("/pulls", "Pull requests", still_open)
            for row in pulls:
                self._assigned(row, "pull")
            for row in await self._pages("/issues", "Issues", still_open):
                if "pull_request" not in row:
                    self._assigned(row, "issue")
        for row in pulls:
            await self._review_request(row)

        cut = ", ".join(dict.fromkeys(self.cut))
        note = f"There was too much to read at once, so some of this is missing: {cut}."
        return Activity(self.items, self.now, note if cut else None)

    def _pull(self, row: dict[str, Any]) -> None:
        number, title = row["number"], str(row.get("title") or "")
        shared: dict[str, Any] = {
            "kind": "pull",
            "title": title,
            "url": _link(row),
            "topic": f"#{number}",
        }
        author, body = _login(row.get("user")), str(row.get("body") or "")
        if when := self._recent(row.get("created_at")):
            named = self._mentions_me(body, author)
            self.items.append(
                NewItem(
                    f"pull:{number}:opened", action="opened", occurred_at=when, body=body,
                    author=author, reason="You were mentioned" if named else "",
                    todo=f"Read PR #{number}: {title}", **shared,
                )
            )  # fmt: skip
        if when := self._recent(row.get("merged_at")):
            self.items.append(
                NewItem(f"pull:{number}:merged", action="merged", occurred_at=when, author=author,
                        **shared)
            )  # fmt: skip
        elif not row.get("merged_at") and (when := self._recent(row.get("closed_at"))):
            self.items.append(
                NewItem(f"pull:{number}:closed:{when.isoformat()}", action="closed",
                        occurred_at=when, author=author, **shared)
            )  # fmt: skip
        self._assigned(row, "pull")

    async def _reviews(self, number: int) -> list[dict[str, Any]]:
        if number not in self.reviews:
            self.reviews[number] = await self._pages(f"/pulls/{number}/reviews", "Reviews", {})
        return self.reviews[number]

    async def _review_request(self, row: dict[str, Any]) -> None:
        asked = {_login(u).lower() for u in row.get("requested_reviewers") or []}
        if row.get("state") != "open" or not self.me or self.me.lower() not in asked:
            return
        number, title = row["number"], str(row.get("title") or "")
        # Counting the user's earlier reviews makes being asked again a new item.
        done = sum(_login(r.get("user")) == self.me for r in await self._reviews(number))
        self.items.append(
            NewItem(f"pull:{number}:review-requested:{done}", "pull", "review requested", title,
                    self._changed(row), author=_login(row.get("user")), url=_link(row),
                    topic=f"#{number}", reason="Your review is requested",
                    todo=f"Review PR #{number}: {title}")
        )  # fmt: skip

    def _changed(self, row: dict[str, Any]) -> datetime:
        # The lists don't say when someone was asked or assigned; the last change stands in.
        return min(_when(row.get("updated_at")) or self.now, self.now)

    def _issue(self, row: dict[str, Any]) -> None:
        number, title = row["number"], str(row.get("title") or "")
        shared: dict[str, Any] = {
            "kind": "issue",
            "title": title,
            "url": _link(row),
            "topic": f"#{number}",
        }
        author, body = _login(row.get("user")), str(row.get("body") or "")
        if when := self._recent(row.get("created_at")):
            named = self._mentions_me(body, author)
            self.items.append(
                NewItem(
                    f"issue:{number}:opened", action="opened", occurred_at=when, body=body,
                    author=author, reason="You were mentioned" if named else "",
                    todo=f"Read issue #{number}: {title}", **shared,
                )
            )  # fmt: skip
        if when := self._recent(row.get("closed_at")):
            self.items.append(
                NewItem(f"issue:{number}:closed:{when.isoformat()}", action="closed",
                        occurred_at=when, author=author, **shared)
            )  # fmt: skip
        self._assigned(row, "issue")

    def _assigned(self, row: dict[str, Any], kind: str) -> None:
        assignees = {_login(u).lower() for u in row.get("assignees") or []}
        if row.get("state") != "open" or not self.me or self.me.lower() not in assignees:
            return
        number, title = row["number"], str(row.get("title") or "")
        what = "PR" if kind == "pull" else "issue"
        self.items.append(
            NewItem(f"{kind}:{number}:assigned", kind, "assigned", title, self._changed(row),
                    author=_login(row.get("user")), url=_link(row), topic=f"#{number}",
                    reason="Assigned to you", todo=f"Work on {what} #{number}: {title}")
        )  # fmt: skip

    async def _commits(self) -> None:
        start = self.since if self.first else self.since - COMMIT_LOOKBACK
        stamp = start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        for row in await self._pages("/commits", "Contents", {"since": stamp}):
            commit = row.get("commit") or {}
            message = str(commit.get("message") or "")
            title, _, body = message.partition("\n")
            when = _when((commit.get("committer") or {}).get("date")) or self.now
            if not self.first:
                when = max(when, self.since)  # written earlier, pushed since the last check
            about = _NUMBER.search(title)
            self.items.append(
                NewItem(
                    f"commit:{row['sha']}", "commit", "pushed", title, min(when, self.now),
                    body=body,
                    author=_login(row.get("author"))
                    or str((commit.get("author") or {}).get("name") or ""),
                    url=_link(row),
                    topic=f"#{about[1]}" if about else "",
                )
            )  # fmt: skip

    def _comment(self, row: dict[str, Any], prefix: str) -> None:
        when = self._recent(row.get("created_at"))
        if when is None:  # an old comment that was edited
            return
        body, author, url = str(row.get("body") or ""), _login(row.get("user")), _link(row)
        parent = re.search(r"/(?:issues|pull)/(\d+)", url)
        topic = f"#{parent[1]}" if parent else ""
        where = topic or "the repo"
        named = self._mentions_me(body, author)
        self.items.append(
            NewItem(
                f"{prefix}:{row['id']}", "comment", "commented", f"Comment on {where}",
                when, body=body, author=author, url=url, topic=topic,
                reason="You were mentioned" if named else "",
                todo=f"Reply to {author or 'a comment'} on {where}",
            )
        )  # fmt: skip

    def _review(self, row: dict[str, Any], pull: dict[str, Any]) -> None:
        when = self._recent(row.get("submitted_at"))
        state, body = str(row.get("state") or ""), str(row.get("body") or "")
        action = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes requested"}.get(state)
        if when is None or (action is None and not (state == "COMMENTED" and body)):
            return
        author, number = _login(row.get("user")), pull["number"]
        reason = ""
        if state == "CHANGES_REQUESTED" and self.me and _login(pull.get("user")) == self.me:
            reason = "Changes requested on your PR"
        elif self._mentions_me(body, author):
            reason = "You were mentioned"
        title = str(pull.get("title") or "")
        self.items.append(
            NewItem(f"review:{row['id']}", "review", action or "reviewed", title, when, body=body,
                    author=author, url=_link(row), topic=f"#{number}", reason=reason,
                    todo=f"Answer the review on PR #{number}: {title}")
        )  # fmt: skip
