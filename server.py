import asyncio
import logging
import os
import re
import secrets
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from deepgram import DeepgramClient, LiveOptions, LiveTranscriptionEvents
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("transcriber")

DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "").strip()
DEEPGRAM_MODEL = os.getenv("DEEPGRAM_MODEL", "nova-3")
DEEPGRAM_LANGUAGE = os.getenv("DEEPGRAM_LANGUAGE", "en")
SAMPLE_RATE = 16000

if not DEEPGRAM_API_KEY:
    log.warning("DEEPGRAM_API_KEY not set — host websocket will reject connections")

TRANSCRIPTS_DIR = Path(__file__).parent / "transcripts"
TRANSCRIPTS_DIR.mkdir(exist_ok=True)


def transcript_path(sid: str) -> Path:
    today = time.strftime("%Y-%m-%d")
    return TRANSCRIPTS_DIR / f"{today}_{sid}.txt"


def save_session_header(sid: str):
    p = transcript_path(sid)
    if p.exists():
        return
    with p.open("w", encoding="utf-8") as f:
        f.write(f"# Session {sid}\n# Started {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")


def append_transcript_line(sid: str, text: str):
    try:
        p = transcript_path(sid)
        with p.open("a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {text}\n")
    except Exception:
        log.exception("transcript save failed for %s", sid)


KEYTERMS = [
    "OIDC", "OAuth", "OAuth2", "OAuth 2.0", "SAML", "SSO",
    "JWT", "JWK", "JWKS", "PKCE", "mTLS", "TLS", "SSL",
    "REST", "RESTful", "gRPC", "GraphQL", "WebSocket", "HTTPS",
    "Kubernetes", "k8s", "kubectl", "Docker", "Dockerfile", "Helm", "Istio",
    "Terraform", "Ansible", "Jenkins", "GitHub", "GitHub Actions", "GitLab", "Bitbucket",
    "AWS", "Azure", "GCP", "EC2", "S3", "IAM", "Lambda", "RDS", "EKS", "ECS", "Fargate",
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "Kafka", "RabbitMQ", "Elasticsearch", "DynamoDB",
    "TypeScript", "JavaScript", "Node.js", "Next.js",
    "Spring Boot", "Hibernate", "JPA", "Maven", "Gradle",
    "React", "Angular", "Vue", "Redux",
    "microservices", "monolith", "service mesh", "API gateway", "load balancer",
    "CI/CD", "SDLC", "Agile", "Scrum", "Jira", "Confluence",
    "SOLID", "DRY", "MVC", "ORM", "DTO", "DAO",
    "NoSQL", "SQL", "JSON", "XML", "YAML",
]


TECH_CORRECTIONS = [
    (re.compile(r"\boid\s*see\b", re.I), "OIDC"),
    (re.compile(r"\boidc\b", re.I), "OIDC"),
    (re.compile(r"\boh\s*auth\s*(?:two|2)\b", re.I), "OAuth2"),
    (re.compile(r"\boh\s*auth\b", re.I), "OAuth"),
    (re.compile(r"\boauth\s*(?:two|2)\b", re.I), "OAuth2"),
    (re.compile(r"\bs\s*a\s*m\s*l\b", re.I), "SAML"),
    (re.compile(r"\bjay\s*double\s*you\s*tee\b", re.I), "JWT"),
    (re.compile(r"\bj\s*w\s*t\b", re.I), "JWT"),
    (re.compile(r"\bj\s*w\s*k\s*s\b", re.I), "JWKS"),
    (re.compile(r"\bm\s*t\s*l\s*s\b", re.I), "mTLS"),
    (re.compile(r"\bs\s*s\s*l\b", re.I), "SSL"),
    (re.compile(r"\bt\s*l\s*s\b", re.I), "TLS"),
    (re.compile(r"\bcoo+ber\s*nettie?s\b", re.I), "Kubernetes"),
    (re.compile(r"\bk\s*8\s*s\b|\bk\s*eight\s*s\b", re.I), "k8s"),
    (re.compile(r"\bcube\s*c(?:tl|uddle|uttle)\b", re.I), "kubectl"),
    (re.compile(r"\bg\s*r\s*p\s*c\b|\bgrpc\b", re.I), "gRPC"),
    (re.compile(r"\bgraph\s*q\s*l\b", re.I), "GraphQL"),
    (re.compile(r"\brest\s*ful\b", re.I), "RESTful"),
    (re.compile(r"\bweb\s*socket\b", re.I), "WebSocket"),
    (re.compile(r"\bspring\s*boot\b", re.I), "Spring Boot"),
    (re.compile(r"\btype\s*script\b", re.I), "TypeScript"),
    (re.compile(r"\bnode\s*j\s*s\b|\bnode\.js\b", re.I), "Node.js"),
    (re.compile(r"\bgit\s*hub\b", re.I), "GitHub"),
    (re.compile(r"\bgit\s*lab\b", re.I), "GitLab"),
    (re.compile(r"\bdocker\s*file\b", re.I), "Dockerfile"),
    (re.compile(r"\bterra\s*form\b", re.I), "Terraform"),
    (re.compile(r"\bc\s*i\s*[/\\\s]*c\s*d\b", re.I), "CI/CD"),
    (re.compile(r"\ba\s*w\s*s\b", re.I), "AWS"),
    (re.compile(r"\bg\s*c\s*p\b", re.I), "GCP"),
    (re.compile(r"\be\s*c\s*2\b", re.I), "EC2"),
    (re.compile(r"\bi\s*a\s*m\b", re.I), "IAM"),
    (re.compile(r"\bpostgres(?:ql)?\b", re.I), "PostgreSQL"),
    (re.compile(r"\bmongo\s*d\s*b\b", re.I), "MongoDB"),
    (re.compile(r"\bmy\s*s\s*q\s*l\b", re.I), "MySQL"),
    (re.compile(r"\bno\s*s\s*q\s*l\b", re.I), "NoSQL"),
    (re.compile(r"\bs\s*q\s*l\b", re.I), "SQL"),
    (re.compile(r"\bj\s*s\s*o\s*n\b", re.I), "JSON"),
    (re.compile(r"\bm\s*v\s*c\b", re.I), "MVC"),
    (re.compile(r"\bo\s*r\s*m\b", re.I), "ORM"),
    (re.compile(r"\bj\s*p\s*a\b", re.I), "JPA"),
    (re.compile(r"\bmicro\s*services?\b", re.I), "microservices"),
]


def apply_corrections(text: str) -> str:
    if not text:
        return text
    for pat, repl in TECH_CORRECTIONS:
        text = pat.sub(repl, text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


class SessionManager:
    def __init__(self):
        self.viewers: dict[str, set[WebSocket]] = defaultdict(set)
        self.transcripts: dict[str, list[dict]] = defaultdict(list)
        self.last_active: dict[str, float] = {}

    def add_viewer(self, sid: str, ws: WebSocket):
        self.viewers[sid].add(ws)
        self.last_active[sid] = time.time()

    def remove_viewer(self, sid: str, ws: WebSocket):
        self.viewers[sid].discard(ws)

    async def broadcast(self, sid: str, message: dict, persist: bool):
        if persist:
            self.transcripts[sid].append(message)
        self.last_active[sid] = time.time()
        dead = []
        for ws in list(self.viewers[sid]):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.viewers[sid].discard(ws)

    def history(self, sid: str) -> list[dict]:
        return list(self.transcripts.get(sid, []))


sessions = SessionManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Server starting (Deepgram %s, language=%s)", DEEPGRAM_MODEL, DEEPGRAM_LANGUAGE)
    yield


app = FastAPI(lifespan=lifespan)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def root():
    return RedirectResponse("/host")


@app.get("/host")
async def host_page():
    return FileResponse(STATIC_DIR / "host.html")


@app.get("/view/{sid}")
async def view_page(sid: str):
    return FileResponse(STATIC_DIR / "view.html")


@app.get("/api/new-session")
async def new_session():
    sid = secrets.token_urlsafe(8)
    return {"session_id": sid}


@app.get("/api/transcript/{sid}")
async def get_transcript(sid: str):
    return {"messages": sessions.history(sid)}


def make_options() -> LiveOptions:
    kwargs = dict(
        model=DEEPGRAM_MODEL,
        language=DEEPGRAM_LANGUAGE,
        smart_format=True,
        punctuate=True,
        interim_results=True,
        encoding="linear16",
        sample_rate=SAMPLE_RATE,
        channels=1,
        endpointing=300,
        vad_events=False,
    )
    if DEEPGRAM_MODEL.startswith("nova-3"):
        kwargs["keyterm"] = KEYTERMS
    else:
        kwargs["keywords"] = [f"{k}:2" for k in KEYTERMS]
    return LiveOptions(**kwargs)


@app.websocket("/ws/host/{sid}")
async def ws_host(ws: WebSocket, sid: str):
    await ws.accept()
    if not DEEPGRAM_API_KEY:
        await ws.send_json({"type": "error", "text": "Server not configured: DEEPGRAM_API_KEY missing"})
        await ws.close()
        return

    log.info("Host connected: %s", sid)
    save_session_header(sid)

    deepgram = DeepgramClient(DEEPGRAM_API_KEY)
    dg = deepgram.listen.asyncwebsocket.v("1")

    chunk_count = {"n": 0, "bytes": 0, "transcripts": 0}
    main_loop = asyncio.get_running_loop()

    async def on_open(_self, *_args, **_kwargs):
        log.info("[%s] DG open", sid)

    async def on_transcript(_self, result, **_kwargs):
        try:
            chunk_count["transcripts"] += 1
            alts = result.channel.alternatives
            if not alts:
                return
            transcript = (alts[0].transcript or "").strip()
            is_final = bool(getattr(result, "is_final", False))
            log.info("[%s] DG transcript final=%s text=%r", sid, is_final, transcript[:80])
            if not transcript:
                return
            corrected = apply_corrections(transcript)
            speech_final = bool(getattr(result, "speech_final", False))
            msg = (
                {"type": "transcript", "text": corrected, "ts": time.time()}
                if (is_final or speech_final)
                else {"type": "partial", "text": corrected, "ts": time.time()}
            )
            try:
                await ws.send_json(msg)
            except Exception as e:
                log.warning("[%s] host send failed: %s", sid, e)
            await sessions.broadcast(sid, msg, persist=msg["type"] == "transcript")
            if msg["type"] == "transcript":
                append_transcript_line(sid, corrected)
        except Exception:
            log.exception("on_transcript error")

    async def on_metadata(_self, metadata, **_kwargs):
        log.info("[%s] DG metadata: %s", sid, str(metadata)[:200])

    async def on_speech_started(_self, *_args, **_kwargs):
        log.info("[%s] DG speech_started", sid)

    async def on_utterance_end(_self, *_args, **_kwargs):
        log.info("[%s] DG utterance_end", sid)

    async def on_error(_self, error, **_kwargs):
        log.warning("[%s] DG error: %s", sid, error)

    async def on_close(_self, *_args, **_kwargs):
        log.info("[%s] DG close (chunks=%d bytes=%d transcripts=%d)",
                 sid, chunk_count["n"], chunk_count["bytes"], chunk_count["transcripts"])

    async def on_unhandled(_self, *args, **kwargs):
        log.info("[%s] DG unhandled: args=%s kwargs=%s", sid, args, list(kwargs.keys()))

    dg.on(LiveTranscriptionEvents.Open, on_open)
    dg.on(LiveTranscriptionEvents.Transcript, on_transcript)
    dg.on(LiveTranscriptionEvents.Metadata, on_metadata)
    dg.on(LiveTranscriptionEvents.SpeechStarted, on_speech_started)
    dg.on(LiveTranscriptionEvents.UtteranceEnd, on_utterance_end)
    dg.on(LiveTranscriptionEvents.Error, on_error)
    dg.on(LiveTranscriptionEvents.Close, on_close)
    dg.on(LiveTranscriptionEvents.Unhandled, on_unhandled)

    options = make_options()
    log.info("[%s] DG starting with options: %s", sid, options)
    started = await dg.start(options)
    log.info("[%s] DG start returned: %s", sid, started)
    if not started:
        log.error("[%s] Failed to start Deepgram connection", sid)
        await ws.send_json({"type": "error", "text": "Could not connect to Deepgram"})
        await ws.close()
        return

    keep_alive_task = asyncio.create_task(_keep_alive(dg, sid))

    try:
        while True:
            data = await ws.receive_bytes()
            f32 = np.frombuffer(data, dtype=np.float32)
            if f32.size == 0:
                continue
            i16 = (np.clip(f32, -1.0, 1.0) * 32767.0).astype(np.int16)
            payload = i16.tobytes()
            try:
                await dg.send(payload)
            except Exception as e:
                log.warning("[%s] dg.send failed: %s", sid, e)
                break
            chunk_count["n"] += 1
            chunk_count["bytes"] += len(payload)
            if chunk_count["n"] % 25 == 0:
                log.info("[%s] sent %d chunks (%d bytes total) transcripts=%d",
                         sid, chunk_count["n"], chunk_count["bytes"], chunk_count["transcripts"])
    except WebSocketDisconnect:
        log.info("[%s] Host disconnected (chunks=%d bytes=%d transcripts=%d)",
                 sid, chunk_count["n"], chunk_count["bytes"], chunk_count["transcripts"])
    except Exception:
        log.exception("[%s] Host websocket error", sid)
    finally:
        keep_alive_task.cancel()
        try:
            await dg.finish()
        except Exception:
            pass


async def _keep_alive(dg, sid: str):
    try:
        while True:
            await asyncio.sleep(5)
            try:
                await dg.keep_alive()
            except Exception as e:
                log.warning("[%s] keepalive failed: %s", sid, e)
                return
    except asyncio.CancelledError:
        return


@app.websocket("/ws/view/{sid}")
async def ws_view(ws: WebSocket, sid: str):
    await ws.accept()
    sessions.add_viewer(sid, ws)
    log.info("Viewer joined: %s (count=%d)", sid, len(sessions.viewers[sid]))
    try:
        for msg in sessions.history(sid):
            await ws.send_json(msg)
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        log.info("Viewer left: %s", sid)
    except Exception:
        log.exception("Viewer websocket error: %s", sid)
    finally:
        sessions.remove_viewer(sid, ws)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("server:app", host="0.0.0.0", port=port, log_level="info")
