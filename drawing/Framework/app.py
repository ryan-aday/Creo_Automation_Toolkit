"""Local, single-user browser UI. Bind only to loopback with no public sharing."""
import argparse
from pathlib import Path
import re
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict
from typing import Literal
from review_case import Case
from gpt_review import ask

HERE=Path(__file__).resolve().parent

class ChatMessage(BaseModel):
    model_config=ConfigDict(extra="forbid")
    role: Literal["user","assistant"]
    text: str

class Query(BaseModel):
    model_config=ConfigDict(extra="forbid")
    question: str
    pages: list[int]
    authorized: bool
    images: bool
    mode: Literal["analysis","chat","reduction"]
    history: list[ChatMessage]

class Approval(BaseModel):
    model_config=ConfigDict(extra="forbid")
    selected: list[str]
    reviewer: str
    preview: bool

def build_app(case_file):
    case=Case(case_file)
    app=FastAPI(title="Creo engineering review",docs_url=None,redoc_url=None,openapi_url=None)
    @app.middleware("http")
    async def local_only(req: Request, call_next):
        # Prototype local trust boundary; no public multi-user deployment.
        host=req.url.hostname
        origin=req.headers.get("origin")
        if host not in ("127.0.0.1","localhost") or (origin and urlsplit(origin).netloc!=req.url.netloc):
            return JSONResponse({"detail":"Only the same local origin is authorized."},status_code=403)
        if req.method=="POST" and req.headers.get("content-type","").split(";")[0]!="application/json":
            return JSONResponse({"detail":"JSON request required."},status_code=415)
        response=await call_next(req)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        return response
    @app.get("/",response_class=HTMLResponse)
    def home():
        return (HERE/"ui.html").read_text(encoding="utf-8")
    @app.get("/api/overview")
    def overview(): return case.overview()
    @app.get("/api/page/{n}")
    def page(n:int):
        if n not in case.pages: raise HTTPException(404,"Unknown drawing page")
        return FileResponse(case.page_png(n),media_type="image/png")
    @app.post("/api/ask")
    def query(q:Query):
        if len(q.history)>8 or any(len(m.text)>4000 for m in q.history):
            raise HTTPException(400,"Chat history exceeds bounded context.")
        try:
            return ask(case,q.question,q.pages,authorized=q.authorized,images=q.images,mode=q.mode,
                       history=[m.model_dump() for m in q.history])
        except (RuntimeError,ValueError,PermissionError) as exc:
            raise HTTPException(400,str(exc))
        except Exception:
            raise HTTPException(502,"API request unsuccessful. Check network, credentials and model availability.")
    @app.post("/api/proposal")
    def proposal(a:Approval):
        try: return case.make_proposal(a.selected,a.reviewer,a.preview)
        except (RuntimeError,ValueError,PermissionError) as exc: raise HTTPException(400,str(exc))
    @app.get("/api/output/{name}")
    def output(name:str):
        if not re.fullmatch(r"reduction_(?:markup|preview|plan)_\d{8}T\d{12}Z\.(?:pdf|json)",name):
            raise HTTPException(404,"Unknown output")
        p=case.work/name
        if not p.is_file() or p.resolve().parent!=case.work.resolve(): raise HTTPException(404,"Unknown output")
        return FileResponse(p,filename=name)
    return app

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("case");p.add_argument("--port",type=int,default=8765)
    a=p.parse_args()
    import uvicorn
    uvicorn.run(build_app(a.case),host="127.0.0.1",port=a.port)
