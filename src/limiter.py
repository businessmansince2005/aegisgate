import time, datetime
from fastapi import HTTPException

RATE_SCRIPT = """
local rpm=redis.call('INCR',KEYS[1]); if rpm==1 then redis.call('EXPIRE',KEYS[1],60) end
local tpm=redis.call('INCRBY',KEYS[2],ARGV[1]); if tpm==ARGV[1] then redis.call('EXPIRE',KEYS[2],60) end
return {rpm,tpm}
"""

async def enforce(redis, key, tokens, cost=0.0):
    now=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    spend_key=f"spend:{key['id']}:{now}"
    spent=float(await redis.get(spend_key) or 0)
    if spent+cost > float(key['daily_budget_usd']):
        raise HTTPException(402,"daily budget exceeded",headers={"Retry-After":"86400"})
    if cost:
        pipe=redis.pipeline(transaction=True); pipe.incrbyfloat(spend_key,cost); pipe.expire(spend_key,172800); await pipe.execute()
    if not tokens: return
    minute=int(time.time()//60)
    vals=await redis.eval(RATE_SCRIPT,2,f"rpm:{key['id']}:{minute}",f"tpm:{key['id']}:{minute}",tokens)
    rpm,tpm=map(int,vals)
    if rpm>key['rpm_limit'] or tpm>key['tpm_limit']:
        raise HTTPException(429,"rate limit exceeded",headers={"Retry-After":"60","X-RateLimit-Remaining-Requests":str(max(0,key['rpm_limit']-rpm)),"X-RateLimit-Remaining-Tokens":str(max(0,key['tpm_limit']-tpm))})
