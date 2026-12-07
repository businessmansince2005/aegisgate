import json, re, math, hashlib


def vector(text):
    words=re.findall(r'[a-z0-9]+',text.lower())
    grams=words+[f'{a}_{b}' for a,b in zip(words,words[1:])]
    v={}
    for token in grams:
        idx=int(hashlib.blake2b(token.encode(),digest_size=2).hexdigest(),16)%2048
        v[idx]=v.get(idx,0)+1
    norm=math.sqrt(sum(x*x for x in v.values())) or 1
    return {str(k):x/norm for k,x in v.items()}

def similarity(a,b): return sum(float(v)*b.get(k,0) for k,v in a.items())
async def lookup(redis,model,prompt):
    q=vector(prompt); entries=await redis.lrange(f"semantic:{model}",0,99)
    best=None; score=0.0
    for raw in entries:
        item=json.loads(raw); s=similarity(q,item['vector'])
        if s>score:best=item;score=s
    return (best['response'],score) if best and score>=0.92 else (None,score)
async def store(redis,model,prompt,response):
    k=f"semantic:{model}"
    await redis.lpush(k,json.dumps({"vector":vector(prompt),"response":response},separators=(',',':')))
    await redis.ltrim(k,0,99); await redis.expire(k,3600)
