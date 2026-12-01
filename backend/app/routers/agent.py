import json

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AgentMessage, AgentSession, AIQuery, User
from ..schemas import AgentMessageOut, AgentRunIn, AgentRunOut, AgentSessionOut, SourceOut, SubtaskSuggestion
from ..security import get_current_user
from ..services import agent, llm
from ..services.activity import log_activity

router = APIRouter(prefix="/api/agent", tags=["AI Agent"])


def _msg_out(m: AgentMessage) -> AgentMessageOut:
    return AgentMessageOut(id=m.id, role=m.role, content=m.content, trace=json.loads(m.trace_json or "[]"), created_at=m.created_at)


def _owned_session(db: Session, user: User, session_id: int) -> AgentSession:
    s = db.get(AgentSession, session_id)
    if s is None or s.user_id != user.id:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    return s


@router.get("/sessions", response_model=list[AgentSessionOut])
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AgentSession).where(AgentSession.user_id == user.id).order_by(AgentSession.updated_at.desc())).all()
    return [AgentSessionOut(id=s.id, title=s.title, created_at=s.created_at, updated_at=s.updated_at) for s in rows]


@router.get("/sessions/{session_id}", response_model=AgentSessionOut)
def get_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = _owned_session(db, user, session_id)
    return AgentSessionOut(
        id=s.id,
        title=s.title,
        created_at=s.created_at,
        updated_at=s.updated_at,
        context=json.loads(s.context_json or "{}"),
        messages=[_msg_out(m) for m in s.messages],
    )


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(_owned_session(db, user, session_id))
    db.commit()
    return Response(status_code=204)


@router.post("/run", response_model=AgentRunOut)
def run(data: AgentRunIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if data.session_id:
        session = _owned_session(db, user, data.session_id)
    else:
        session = AgentSession(user_id=user.id, title="New session")
        db.add(session)
        db.flush()

    try:
        result = agent.run_agent(db, user, data.message.strip(), session)
    except llm.LLMError as exc:
        db.rollback()
        raise HTTPException(status_code=502, detail=str(exc))

    db.add(AgentMessage(session_id=session.id, role="user", content=data.message.strip()))
    reply = AgentMessage(session_id=session.id, role="agent", content=result["answer"], trace_json=json.dumps(result["trace"]))
    db.add(reply)
    db.add(
        AIQuery(
            user_id=user.id,
            query_type="agent",
            question=data.message.strip(),
            answer=result["answer"],
            sources_json=json.dumps(result["sources"]),
            llm_used=int(result["llm_used"]),
        )
    )
    log_activity(db, user.id, "agent_run", "ai", f"Agent: \"{data.message.strip()[:90]}\"")
    db.commit()
    db.refresh(reply)
    return AgentRunOut(
        session_id=session.id,
        reply=_msg_out(reply),
        suggested_tasks=[SubtaskSuggestion(**s) for s in result["suggested_tasks"]],
        sources=[SourceOut(**s) for s in result["sources"]],
        proposal=result.get("proposal"),
    )
