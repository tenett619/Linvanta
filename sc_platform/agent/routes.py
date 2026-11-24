"""FastAPI routes for AI Analyst chat and readiness."""

import json
from queue import Queue
from threading import Thread
from typing import Annotated, Literal

import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .ollama import AgentError, Ollama, Settings
from .service import respond
from .tools import Tools

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: Question


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Question
    history: list[Turn] = Field(default_factory=list, max_length=4)


def assistant_router(demo_path):
    router = APIRouter(prefix="/api/assistant", tags=["AI Analyst"])
    tools = Tools(demo_path)

    @router.get("/status")
    def status():
        model = provider = location = None
        try:
            settings = Settings.from_env()
            model, provider, location = settings.model, settings.provider, settings.inference_location
            with requests.Session() as session:
                session.trust_env = False
                Ollama(settings, session).ready()
        except AgentError as error:
            return {"ready": False, "provider": provider, "inference_location": location, "model": model, "message": str(error)}
        return {"ready": True, "provider": provider, "inference_location": location, "model": model, "message": f"{settings.target} model available."}

    def run(body, progress):
        settings = Settings.from_env()
        with requests.Session() as session:
            session.trust_env = False
            return respond(Ollama(settings, session), tools, body.question,
                           [turn.model_dump() for turn in body.history], progress)

    @router.post("/chat")
    def chat(body: ChatRequest):
        try:
            return run(body, lambda event: None)
        except AgentError as error:
            raise HTTPException(error.status, detail=str(error)) from None

    @router.post("/chat/stream")
    def stream(body: ChatRequest):
        events = Queue()

        def worker():
            try:
                answer = run(body, lambda event: events.put({"type": "tool", "event": event}))
                events.put({"type": "answer", "answer": answer})
            except AgentError as error:
                events.put({"type": "error", "message": str(error)})
            except Exception:
                events.put({"type": "error", "message": "AI Analyst could not complete the analysis."})
            finally:
                events.put(None)

        def chunks():
            Thread(target=worker, daemon=True).start()
            yield '{"type":"planning"}\n'
            while (event := events.get()) is not None:
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(chunks(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    return router
