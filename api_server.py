from __future__ import annotations

import json
import uuid

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from python_a2a import A2AClient, Message, MessageRole, Task, TextContent

from config import Config
from workflow import LANGGRAPH_AVAILABLE, LANGGRAPH_IMPORT_ERROR


conf = Config()
app = FastAPI(title="Enterprise IT Service Desk Agent API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory="static"), name="static")


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1)
    employee_id: str = ""
    session_id: str = ""


def verify_api_key(x_api_key: str) -> None:
    if conf.api_token and x_api_key != conf.api_token:
        raise HTTPException(status_code=401, detail="Invalid API token")


def extract_text(task) -> str:
    task_dict = task.to_dict() if hasattr(task, "to_dict") else task
    status_message = ((task_dict.get("status") or {}).get("message") or {}) if isinstance(task_dict, dict) else {}
    content = status_message.get("content") or {}
    if isinstance(content, dict) and content.get("text"):
        return content["text"]
    for artifact in task_dict.get("artifacts") or []:
        for part in artifact.get("parts") or []:
            if part.get("type") == "text" and part.get("text"):
                return part["text"]
    return json.dumps(task_dict, ensure_ascii=False)


@app.get("/")
def index():
    return FileResponse("static/index.html")


@app.get("/api/health")
def health(x_api_key: str = Header(default="")):
    verify_api_key(x_api_key)
    return {
        "status": "ok",
        "router_llm_configured": bool(conf.router_api_key),
        "langgraph_available": LANGGRAPH_AVAILABLE,
        "langgraph_import_error": LANGGRAPH_IMPORT_ERROR,
    }


@app.post("/api/chat")
async def chat(payload: ChatRequest, x_api_key: str = Header(default="")):
    verify_api_key(x_api_key)
    session_id = payload.session_id.strip() or str(uuid.uuid4())
    employee_id = payload.employee_id.strip() or conf.default_employee_id
    router_payload = json.dumps(
        {
            "query": payload.query.strip(),
            "employee_id": employee_id,
            "session_id": session_id,
        },
        ensure_ascii=False,
    )
    message = Message(content=TextContent(text=router_payload), role=MessageRole.USER)
    task = Task(id=str(uuid.uuid4()), message=message.to_dict())
    client = A2AClient(f"http://localhost:{conf.router_port}")
    try:
        result = await client.send_task_async(task)
        return {
            "status": "success",
            "session_id": session_id,
            "employee_id": employee_id,
            "answer": extract_text(result),
        }
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "session_id": session_id,
                "employee_id": employee_id,
                "answer": "IT service desk agent is unavailable. Check MCP services and Route Agent.",
                "detail": str(exc),
            },
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=conf.api_host, port=conf.api_port)
