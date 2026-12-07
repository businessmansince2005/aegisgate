import time, uuid, json, os, asyncio
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from . import db
from .auth import virtual_key, require_admin, digest
from .proxy import complete

ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = ROOT / "static"
redis = None

@asynccontextmanager
async def lifespan(app):
    global redis
    await db.connect()
    from .telemetry import run_writer
    writer = asyncio.create_task(run_writer())
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)
    yield
    writer.cancel()
    await redis.aclose(); await db.close()

app = FastAPI(title="aegisgate", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[item.strip() for item in os.getenv("CORS_ORIGINS", "").split(",") if item.strip()], allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type", "Cache-Control"])


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


class KeyCreate(BaseModel):
    owner_team: str
    allowed_models: list[str] = ["mock-echo"]
    allowed_tools: list[str] = []
    rpm_limit: int = 60
    tpm_limit: int = 60000
    daily_budget_usd: float = 10
    pii_mode: str = "mask"

@app.get('/health')
async def health():
    return {"status":"ok", "redis": await redis.ping() if redis else False}

@app.post('/admin/keys')
async def add_key(spec: KeyCreate, authorization: str = Header(default="")):
    require_admin(authorization)
    kid = uuid.uuid4().hex[:12]; secret = uuid.uuid4().hex
    await db.create_key({"id":kid,"secret_hash":digest(secret),"owner_team":spec.owner_team,"allowed_models":json.dumps(spec.allowed_models),"allowed_tools":json.dumps(spec.allowed_tools),"rpm_limit":spec.rpm_limit,"tpm_limit":spec.tpm_limit,"daily_budget_usd":spec.daily_budget_usd,"pii_mode":spec.pii_mode})
    await redis.set(f"key:{kid}:active", "1")
    return {"key_id":kid,"key":f"ag_live_{kid}_{secret}"}

@app.post('/admin/keys/{key_id}/revoke')
async def revoke_key(key_id: str, authorization: str = Header(default="")):
    require_admin(authorization); await db.revoke(key_id); await redis.delete(f"key:{key_id}:active")
    return {"revoked":True}

@app.post('/v1/chat/completions')
async def chat(body: dict, request: Request, key=Depends(virtual_key)):
    start=time.perf_counter(); model=body.get('model',''); allowed=key['allowed_models']
    if isinstance(allowed,str): allowed=json.loads(allowed)
    if model not in allowed: raise HTTPException(403,"model not allowed")
    if not await redis.exists(f"key:{key['id']}:active"): raise HTTPException(401,"key revoked")
    from .limiter import enforce
    prompt=' '.join(str(m.get('content','')) for m in body.get('messages',[]))
    estimated_prompt=max(1,len(prompt)//4)
    estimated_completion=int(body.get("max_tokens",256))
    estimated_cost=(estimated_prompt+estimated_completion)*0.000001
    await enforce(redis,key,estimated_prompt+estimated_completion)
    from .guardrails import inspect_prompt, redact
    score=inspect_prompt(prompt)
    if score >= 0.8:
        await redis.incr("metrics:blocked")
        from .telemetry import enqueue
        enqueue({"request_id":str(uuid.uuid4()),"key_id":key['id'],"team":key['owner_team'],"model":model,"cache_status":"BYPASS","pii_masked_count":0,"guardrail_status":"blocked","prompt_tokens":max(1,len(prompt)//4),"completion_tokens":0,"estimated_cost_usd":0,"gateway_overhead_ms":(time.perf_counter()-start)*1000,"total_latency_ms":(time.perf_counter()-start)*1000})
        raise HTTPException(400,detail={"error":"guardrail_violation","score":score})
    clean,count=redact(prompt)
    if key['pii_mode']=='block' and count: raise HTTPException(400,detail={"error":"pii_detected"})
    if key['pii_mode']=='mask':
        for m in body.get('messages',[]):
            if m.get('role')=='user': m['content'],_=redact(str(m.get('content','')))
    from .cache import lookup, store
    bypass=request.headers.get('cache-control','').lower()=='no-cache'
    if body.get('temperature',0)<=0.2 and not bypass:
        hit,similarity=await lookup(redis,model,prompt)
        if hit:
            from fastapi.responses import JSONResponse
            elapsed=(time.perf_counter()-start)*1000
            usage=hit.get("usage",{})
            from .telemetry import enqueue
            enqueue({"request_id":str(uuid.uuid4()),"key_id":key['id'],"team":key['owner_team'],"model":model,"cache_status":"HIT","pii_masked_count":count,"guardrail_status":"allow","prompt_tokens":usage.get("prompt_tokens",estimated_prompt),"completion_tokens":usage.get("completion_tokens",0),"estimated_cost_usd":0,"gateway_overhead_ms":elapsed,"total_latency_ms":elapsed})
            return JSONResponse(hit, headers={"X-Cache":"HIT","X-Cache-Similarity":str(round(similarity,4))})
    await enforce(redis,key,0,cost=estimated_cost)
    out=await complete(model,body.get('messages',[]),body.get('max_tokens',256))
    p=out.get('usage',{}).get('prompt_tokens',max(1,len(prompt)//4)); c=out.get('usage',{}).get('completion_tokens',1)
    cost=estimated_cost
    if body.get('temperature',0)<=0.2 and not bypass: await store(redis,model,prompt,out)
    from .telemetry import enqueue
    enqueue({"request_id":str(uuid.uuid4()),"key_id":key['id'],"team":key['owner_team'],"model":model,"cache_status":"MISS","pii_masked_count":count,"guardrail_status":"allow","prompt_tokens":p,"completion_tokens":c,"estimated_cost_usd":cost,"gateway_overhead_ms":max(0,(time.perf_counter()-start)*1000),"total_latency_ms":(time.perf_counter()-start)*1000})
    return out

@app.post('/v1/tools/execute')
async def tools_execute(body: dict, key=Depends(virtual_key)):
    from jsonschema import ValidationError
    from .tools import TOOL_SCHEMAS, validate_tool_arguments
    names=key['allowed_tools']; names=json.loads(names) if isinstance(names,str) else names
    name=body.get('tool_name',''); args=body.get('arguments',{})
    if name not in names: raise HTTPException(403,"tool not allowed")
    if name not in TOOL_SCHEMAS: raise HTTPException(400,"tool has no registered schema")
    try:
        validate_tool_arguments(name,args)
    except (ValidationError, ValueError, TypeError) as exc:
        raise HTTPException(400,detail={"error":"invalid_tool_arguments","message":str(exc)}) from exc
    return {"ok":True,"tool_name":name,"result":{"accepted":True}}

@app.get('/v1/metrics/summary')
async def summary():
    async with db.pool.acquire() as c:
        rows=await c.fetch("select team, percentile_cont(0.5) within group(order by gateway_overhead_ms) p50, percentile_cont(0.95) within group(order by gateway_overhead_ms) p95, count(*) n, count(*) filter(where cache_status='HIT') hits, sum(estimated_cost_usd) spend from audit group by team")
    total=sum(r['n'] for r in rows); hits=sum(r['hits'] for r in rows)
    return {"p50_overhead_ms":sorted([float(r['p50'] or 0) for r in rows])[len(rows)//2] if rows else 0,"p95_overhead_ms":max([float(r['p95'] or 0) for r in rows],default=0),"cache_hit_rate":hits/total if total else 0,"blocked_injections":int(await redis.get('metrics:blocked') or 0),"spend_by_team":{r['team']:float(r['spend'] or 0) for r in rows}}
