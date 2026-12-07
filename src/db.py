import os
import asyncpg

pool = None

async def connect():
    global pool
    pool = await asyncpg.create_pool(os.getenv("DATABASE_URL", "postgres://aegis:aegis@localhost:5432/aegis"), min_size=1, max_size=10)
    async with pool.acquire() as c:
        await c.execute("""CREATE TABLE IF NOT EXISTS virtual_keys (id text primary key, secret_hash text not null, owner_team text not null, allowed_models jsonb not null, allowed_tools jsonb not null, rpm_limit int not null, tpm_limit int not null, daily_budget_usd float not null, pii_mode text not null, revoked bool not null default false)""")
        await c.execute("""CREATE TABLE IF NOT EXISTS audit (request_id text, key_id text, team text, model text, cache_status text, pii_masked_count int, guardrail_status text, prompt_tokens int, completion_tokens int, estimated_cost_usd float, gateway_overhead_ms float, total_latency_ms float, created_at timestamptz default now())""")

async def close():
    if pool: await pool.close()

async def get_key(key_id):
    async with pool.acquire() as c:
        return await c.fetchrow("select * from virtual_keys where id=$1 and revoked=false", key_id)

async def create_key(row):
    async with pool.acquire() as c:
        await c.execute("insert into virtual_keys(id,secret_hash,owner_team,allowed_models,allowed_tools,rpm_limit,tpm_limit,daily_budget_usd,pii_mode) values($1,$2,$3,$4::jsonb,$5::jsonb,$6,$7,$8,$9)", row['id'], row['secret_hash'], row['owner_team'], row['allowed_models'], row['allowed_tools'], row['rpm_limit'], row['tpm_limit'], row['daily_budget_usd'], row['pii_mode'])

async def revoke(key_id):
    async with pool.acquire() as c:
        await c.execute("update virtual_keys set revoked=true where id=$1", key_id)
