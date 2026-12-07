import time, datetime
from fastapi import HTTPException

BUDGET_SCRIPT = """
local current=tonumber(redis.call('GET',KEYS[1]) or '0')
local cost=tonumber(ARGV[1])
if current+cost>tonumber(ARGV[2]) then return 0 end
redis.call('INCRBYFLOAT',KEYS[1],cost); redis.call('EXPIRE',KEYS[1],172800); return 1
"""

RATE_SCRIPT = """
local rpm=redis.call('INCR',KEYS[1]); if rpm==1 then redis.call('EXPIRE',KEYS[1],60) end
local tpm=redis.call('INCRBY',KEYS[2],ARGV[1]); if tpm==ARGV[1] then redis.call('EXPIRE',KEYS[2],60) end
return {rpm,tpm}
"""

async def enforce(redis, key, tokens, cost=0.0):
    now=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    spend_key=f"spend:{key['id']}:{now}"
    if cost and not int(await redis.eval(BUDGET_SCRIPT,1,spend_key,cost,key['daily_budget_usd'])):
        raise HTTPException(402,"daily budget exceeded",headers={"Retry-After":"86400"})
    if not tokens: return
    minute=int(time.time()//60)
    vals=await redis.eval(RATE_SCRIPT,2,f"rpm:{key['id']}:{minute}",f"tpm:{key['id']}:{minute}",tokens)
    rpm,tpm=map(int,vals)
    if rpm>key['rpm_limit'] or tpm>key['tpm_limit']:
        raise HTTPException(429,"rate limit exceeded",headers={"Retry-After":"60","X-RateLimit-Remaining-Requests":str(max(0,key['rpm_limit']-rpm)),"X-RateLimit-Remaining-Tokens":str(max(0,key['tpm_limit']-tpm))})
