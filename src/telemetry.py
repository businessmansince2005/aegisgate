import asyncio
from . import db

queue=asyncio.Queue(maxsize=10000)
worker=None

def enqueue(record):
    try: queue.put_nowait(record)
    except asyncio.QueueFull: pass

async def run_writer():
    while True:
        first=await queue.get(); batch=[first]
        try:
            while len(batch)<100: batch.append(queue.get_nowait())
        except asyncio.QueueEmpty: pass
        try:
            async with db.pool.acquire() as conn:
                await conn.executemany("insert into audit(request_id,key_id,team,model,cache_status,pii_masked_count,guardrail_status,prompt_tokens,completion_tokens,estimated_cost_usd,gateway_overhead_ms,total_latency_ms) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)",[(r['request_id'],r['key_id'],r['team'],r['model'],r['cache_status'],r['pii_masked_count'],r['guardrail_status'],r['prompt_tokens'],r['completion_tokens'],r['estimated_cost_usd'],r['gateway_overhead_ms'],r['total_latency_ms']) for r in batch])
        except Exception:
            for r in batch:
                try: queue.put_nowait(r)
                except asyncio.QueueFull: break
        finally:
            for _ in batch: queue.task_done()
