"""The QA chat over HTTP: chat with the workspace's own model, and the forge-agent link.

Two audiences:
- the browser (session cookie, workspace routes): chat, start agent jobs, read their results,
  download Excel, extract text from documents;
- forge-agent on the tester's computer (``Authorization: Bearer fga1...``): say hello with what
  it can drive, long-poll for jobs, post results.
"""

from __future__ import annotations

import asyncio
import csv
import io
import re
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from forge_app import limits
from forge_app.agentlink import AgentHub, make_token, read_token
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from forge_app.providers import ProviderSettingsDep, models_enabled
from forge_app.qa_chat import (
    _ARGS,
    AGENT_TOOLS,
    CONFIRM,
    MakeExcel,
    choices_for,
    parse_reply,
    system_prompt,
)
from forge_core.errors import ForbiddenError, InvalidError, NotFoundError
from forge_core.providers import CompletionRequest, Message, ProviderError
from forge_core.providers import service as providers

router = APIRouter(tags=["chat"])

MAX_HISTORY = 40
MAX_CHARS = 150_000
REPLY_TOKENS = 2000
MAX_DOC_BYTES = 10 * 1024 * 1024
MAX_DOC_CHARS = 40_000


def get_hub(request: Request) -> AgentHub:
    hub: AgentHub = request.app.state.agent_hub
    return hub


HubDep = Annotated[AgentHub, Depends(get_hub)]


def _agent_view(hub: AgentHub, workspace_id: uuid.UUID) -> dict[str, Any]:
    link = hub.link(workspace_id)
    return {"connected": link.connected, "inventory": link.inventory if link.connected else {}}


# ---- the browser side -------------------------------------------------------------------


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=MAX_CHARS)


class ChatCreate(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=400)


class Choice(BaseModel):
    id: str
    label: str


class ChatReply(BaseModel):
    text: str
    tool: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    choices: list[Choice] = Field(default_factory=list)
    confirm: bool = False
    error: str | None = None
    model: str | None = None


class AgentStatus(BaseModel):
    connected: bool
    inventory: dict[str, Any]


class AgentToken(BaseModel):
    token: str
    command: str


class JobCreate(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class JobRead(BaseModel):
    id: str
    tool: str
    status: str
    result: dict[str, Any] | None = None


class ExtractRead(BaseModel):
    name: str
    text: str
    truncated: bool


@router.get("/w/{workspace_id}/agent", response_model=AgentStatus)
async def agent_status(ctx: WorkspaceCtx, hub: HubDep) -> AgentStatus:
    return AgentStatus(**_agent_view(hub, ctx.workspace_id))


@router.get("/w/{workspace_id}/agent/token", response_model=AgentToken)
async def agent_token(ctx: WorkspaceCtx, hub: HubDep, request: Request) -> AgentToken:
    if not ctx.is_owner:
        raise ForbiddenError("Only workspace owners can connect a computer.")
    token = make_token(hub.secret, ctx.workspace_id)
    server = str(request.base_url).rstrip("/")
    forwarded = request.headers.get("x-forwarded-host")
    if forwarded:
        proto = request.headers.get("x-forwarded-proto", "http")
        server = f"{proto}://{forwarded}"
    return AgentToken(token=token, command=f"forge-agent connect --server {server} --token {token}")


@router.post("/w/{workspace_id}/chat", response_model=ChatReply)
async def chat(
    ctx: WorkspaceCtx,
    db: DbSession,
    settings: ProviderSettingsDep,
    hub: HubDep,
    body: ChatCreate,
    request: Request,
) -> ChatReply:
    if not models_enabled(request):
        return ChatReply(
            text="FORGE doesn't call AI models itself on this install. Connect Claude or another "
            "assistant to FORGE under AI actors, and it works in FORGE directly.",
            error="models_off",
        )
    limits.model_calls_by_user.hit(str(ctx.user.id))
    conn = await providers.default_connection(db, ctx.workspace_id)
    if conn is None:
        return ChatReply(
            text="No model is connected yet. Open Models, pick a provider, paste your key and "
            "choose a model; then come back and chat.",
            error="no_model",
        )
    agent = _agent_view(hub, ctx.workspace_id)
    history = body.messages[-MAX_HISTORY:]
    while sum(len(m.content) for m in history) > MAX_CHARS and len(history) > 1:
        history = history[1:]
    messages = [Message("system", system_prompt(agent))]
    messages += [Message(m.role, m.content) for m in history]
    try:
        result = await providers.call_model(
            db,
            settings,
            conn,
            CompletionRequest(model=conn.model, messages=messages, max_tokens=REPLY_TOKENS),
            user_id=ctx.user.id,
            purpose="chat",
        )
    except ProviderError as exc:
        await db.commit()
        return ChatReply(text=f"The model call failed: {exc}", error="provider", model=conn.model)
    await db.commit()
    parsed = parse_reply(result.text)
    reply = ChatReply(
        text=parsed.text or ("" if parsed.tool else "(empty answer)"),
        tool=parsed.tool,
        args=parsed.args,
        error=parsed.error,
        model=result.model,
    )
    if parsed.tool in AGENT_TOOLS:
        if not agent["connected"]:
            reply.error = "agent_offline"
        else:
            reply.choices = [
                Choice(**c) for c in choices_for(parsed.tool, reply.args, agent["inventory"])
            ]
            reply.confirm = parsed.tool in CONFIRM or bool(reply.args.get("apk"))
    return reply


@router.post("/w/{workspace_id}/agent/jobs", response_model=JobRead, status_code=201)
async def start_job(ctx: WorkspaceCtx, hub: HubDep, body: JobCreate) -> JobRead:
    if not ctx.is_owner:  # the paired computer is the owner's own machine
        raise ForbiddenError("Only workspace owners can drive the connected computer.")
    if body.tool not in AGENT_TOOLS:
        raise InvalidError(f"Unknown agent tool {body.tool!r}.")
    if not hub.link(ctx.workspace_id).connected:
        raise InvalidError("The FORGE agent on your computer is not connected.")
    try:
        args = _ARGS[body.tool].model_validate(body.args).model_dump(exclude_none=True)
    except ValueError as exc:
        raise InvalidError(str(exc).splitlines()[0][:300]) from None
    job = hub.submit(ctx.workspace_id, body.tool, args)
    return JobRead(id=job.id, tool=job.kind, status=job.status)


@router.get("/w/{workspace_id}/agent/jobs/{job_id}", response_model=JobRead)
async def read_job(ctx: WorkspaceCtx, hub: HubDep, job_id: str) -> JobRead:
    job = hub.get(ctx.workspace_id, job_id)
    if job is None:
        raise NotFoundError("No such job.")
    return JobRead(id=job.id, tool=job.kind, status=job.status, result=job.result)


def _safe_name(name: str, ext: str) -> str:
    stem = re.sub(r"[^\w\- .]", "_", name).strip(" .") or "forge"
    return stem if stem.lower().endswith(ext) else stem + ext


@router.post("/w/{workspace_id}/chat/excel")
async def make_excel(ctx: WorkspaceCtx, body: MakeExcel) -> Response:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    limits.exports_by_user.hit(str(ctx.user.id))
    wb = Workbook()
    wb.remove(wb.active)  # type: ignore[arg-type]
    used: set[str] = set()
    for i, sheet in enumerate(body.sheets, start=1):
        title = re.sub(r"[\[\]:*?/\\]", "_", sheet.name)[:31] or f"Sheet{i}"
        base, n = title, 1
        while title in used:
            n += 1
            title = f"{base[:27]}_{n}"
        used.add(title)
        ws = wb.create_sheet(title)
        if sheet.columns:
            ws.append([_cell(str(c)) for c in sheet.columns])
            for cell in ws[1]:
                cell.font = Font(bold=True)
            ws.freeze_panes = "A2"
        for row in sheet.rows:
            ws.append([_cell(v) for v in row])
        for col in ws.columns:
            width = max((len(str(c.value or "")) for c in col), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 8), 60)
    out = io.BytesIO()
    wb.save(out)
    name = _safe_name(body.filename, ".xlsx")
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    # A cell starting with = + - @ would run as a formula in Excel: keep it text.
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@router.post("/w/{workspace_id}/chat/extract", response_model=ExtractRead)
async def extract(ctx: WorkspaceCtx, file: Annotated[UploadFile, File()]) -> ExtractRead:
    limits.uploads_by_user.hit(str(ctx.user.id))
    data = await file.read(MAX_DOC_BYTES + 1)
    if len(data) > MAX_DOC_BYTES:
        raise InvalidError("The document is larger than 10 MB.")
    name = (file.filename or "document")[:200]
    text = await asyncio.to_thread(_text_of, name, data)
    return ExtractRead(name=name, text=text[:MAX_DOC_CHARS], truncated=len(text) > MAX_DOC_CHARS)


def _text_of(name: str, data: bytes) -> str:
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    try:
        if ext in ("xlsx", "xlsm"):
            from openpyxl import load_workbook

            _check_zip(data)
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                parts.append(f"## Sheet: {ws.title}")
                size = sum(map(len, parts))
                for row in ws.iter_rows(values_only=True):
                    if any(v is not None for v in row):
                        line = "\t".join("" if v is None else str(v) for v in row)
                        parts.append(line)
                        size += len(line)
                    if size > MAX_DOC_CHARS:
                        break
            return "\n".join(parts)
        if ext == "docx":
            from docx import Document

            _check_zip(data)
            doc = Document(io.BytesIO(data))
            lines = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    lines.append("\t".join(c.text.strip() for c in row.cells))
            return "\n".join(lines)
        if ext == "pdf":
            return _pdf_text(data)
        if ext == "csv":
            rows = csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace")))
            return "\n".join("\t".join(r) for r in rows)
    except InvalidError:
        raise
    except Exception as exc:
        raise InvalidError(f"Couldn't read {name}: {exc.__class__.__name__}") from None
    if b"\x00" in data[:4096]:
        raise InvalidError("That file isn't a document FORGE can read (text, Excel, Word, PDF).")
    return data.decode("utf-8", errors="replace")


MAX_ZIP_ENTRIES = 2_000
MAX_ZIP_EXPANDED = 100 * 1024 * 1024


def _check_zip(data: bytes) -> None:
    """Refuse zip bombs before a library inflates the package."""
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise InvalidError("The document has too many parts.")
        total = 0
        for info in infos:
            with zf.open(info) as part:
                while chunk := part.read(1 << 20):
                    total += len(chunk)
                    if total > MAX_ZIP_EXPANDED:
                        raise InvalidError("The document is too large once unpacked.")


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover - pypdf is a dependency
        raise InvalidError("PDF reading isn't available on this server.") from None
    reader = PdfReader(io.BytesIO(data))
    parts = []
    for page in reader.pages[:200]:
        parts.append(page.extract_text() or "")
        if sum(map(len, parts)) > MAX_DOC_CHARS:
            break
    return "\n".join(parts)


# ---- the agent side ---------------------------------------------------------------------


def agent_workspace(
    hub: HubDep, authorization: Annotated[str | None, Header()] = None
) -> uuid.UUID:
    token = (authorization or "").removeprefix("Bearer ").strip()
    workspace_id = read_token(hub.secret, token) if token else None
    if workspace_id is None:
        raise HTTPException(status_code=401, detail="Invalid or missing agent token.")
    return workspace_id


AgentWorkspace = Annotated[uuid.UUID, Depends(agent_workspace)]


class Hello(BaseModel):
    inventory: dict[str, Any]


class HelloRead(BaseModel):
    workspace_id: uuid.UUID


class NextJob(BaseModel):
    job: JobRead | None = None
    args: dict[str, Any] = Field(default_factory=dict)


class JobResult(BaseModel):
    ok: bool
    result: dict[str, Any]


@router.post("/agent/hello", response_model=HelloRead)
async def agent_hello(workspace_id: AgentWorkspace, hub: HubDep, body: Hello) -> HelloRead:
    hub.hello(workspace_id, body.inventory)
    return HelloRead(workspace_id=workspace_id)


@router.get("/agent/next", response_model=NextJob)
async def agent_next(
    workspace_id: AgentWorkspace, hub: HubDep, wait: Annotated[float, Query(ge=0, le=30)] = 25
) -> NextJob:
    job = await hub.next_job(workspace_id, wait)
    if job is None:
        return NextJob()
    return NextJob(job=JobRead(id=job.id, tool=job.kind, status=job.status), args=job.args)


@router.post("/agent/jobs/{job_id}", status_code=204)
async def agent_result(
    workspace_id: AgentWorkspace, hub: HubDep, job_id: str, body: JobResult
) -> Response:
    if not hub.finish(workspace_id, job_id, body.ok, body.result):
        raise NotFoundError("No such running job.")
    return Response(status_code=204)
