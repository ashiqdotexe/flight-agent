import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import select

from .agent import run_agent
from .config import settings
from .db import ChatMessage, ChatSession, Session, get_session, init_db, llm_history

BASE = Path(__file__).parent
OWNER_COOKIE = "fa_owner"


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Flight Agent", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


def owner_id(request: Request, response: Response) -> str:
    """Anonymous per-browser id kept in a cookie, so each visitor only sees their own chats.
    Swap this for real auth (user id from a login) when you add accounts."""
    oid = request.cookies.get(OWNER_COOKIE)
    try:
        uuid.UUID(oid or "")
    except ValueError:
        oid = str(uuid.uuid4())
    response.set_cookie(OWNER_COOKIE, oid, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
    return oid


class ChatIn(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1, max_length=1000)


class RenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


def _summary(s: ChatSession) -> dict:
    return {"id": s.id, "title": s.title, "updated_at": s.updated_at.isoformat()}


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/sessions")
async def list_sessions(owner: str = Depends(owner_id)):
    async with Session() as db:
        rows = (await db.scalars(
            select(ChatSession).where(ChatSession.owner == owner).order_by(ChatSession.updated_at.desc()).limit(100)
        )).all()
    return [_summary(s) for s in rows]


@app.get("/api/sessions/{session_id}")
async def read_session(session_id: str, owner: str = Depends(owner_id)):
    async with Session() as db:
        s = await get_session(db, session_id, owner)
        if not s:
            raise HTTPException(404, "Chat not found")
        rows = (await db.scalars(
            select(ChatMessage).where(ChatMessage.session_id == s.id, ChatMessage.role.in_(["user", "assistant"]))
            .order_by(ChatMessage.id)
        )).all()
    visible = [
        {"role": m.role, "content": m.content or "", "flights": m.flights}
        for m in rows if not m.tool_calls  # hide the intermediate "calling the tool" step
    ]
    return {**_summary(s), "messages": visible}


@app.patch("/api/sessions/{session_id}")
async def rename_session(session_id: str, body: RenameIn, owner: str = Depends(owner_id)):
    async with Session() as db:
        s = await get_session(db, session_id, owner)
        if not s:
            raise HTTPException(404, "Chat not found")
        s.title = body.title.strip()
        await db.commit()
        return _summary(s)


@app.delete("/api/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str, owner: str = Depends(owner_id)):
    async with Session() as db:
        s = await get_session(db, session_id, owner)
        if not s:
            raise HTTPException(404, "Chat not found")
        await db.delete(s)
        await db.commit()


@app.post("/api/chat")
async def chat(body: ChatIn, owner: str = Depends(owner_id)):
    text = body.message.strip()
    async with Session() as db:
        s = await get_session(db, body.session_id, owner) if body.session_id else None
        if body.session_id and not s:
            raise HTTPException(404, "Chat not found")
        if not s:
            title = text if len(text) <= 60 else text[:57].rstrip() + "..."
            s = ChatSession(owner=owner, title=title)
            db.add(s)
            await db.flush()

        history = await llm_history(db, s.id, settings.history_limit)
        try:
            reply, flights, new_msgs = await run_agent([*history, {"role": "user", "content": text}])
        except Exception as exc:
            await db.rollback()  # nothing saved, a brand-new empty chat is discarded too
            raise HTTPException(502, f"Agent error: {exc}")

        # Persist the user turn plus everything the agent produced (tool calls, results, reply).
        db.add(ChatMessage(session_id=s.id, role="user", content=text))
        for i, m in enumerate(new_msgs):
            is_final = i == len(new_msgs) - 1
            db.add(ChatMessage(
                session_id=s.id,
                role=m["role"],
                content=m.get("content"),
                tool_calls=m.get("tool_calls"),
                tool_call_id=m.get("tool_call_id"),
                flights=flights if is_final and flights else None,
            ))
        s.updated_at = datetime.now(timezone.utc)
        await db.commit()
        return {"session": _summary(s), "reply": reply, "flights": flights}
