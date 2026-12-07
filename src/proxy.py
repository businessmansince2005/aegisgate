import os, httpx

async def complete(model, messages, max_tokens=256):
    if os.getenv("MOCK_UPSTREAM", "true").lower() == "true":
        text = " ".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
        count=max(1,len(text)//4)
        return {"id":"mock", "object":"chat.completion", "model":model, "choices":[{"index":0,"message":{"role":"assistant","content":text},"finish_reason":"stop"}], "usage":{"prompt_tokens":count,"completion_tokens":count,"total_tokens":count*2}}
    ollama=os.getenv("OLLAMA_BASE_URL")
    base=(ollama.rstrip('/')+'/v1') if ollama else os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip('/')
    primary=base+"/chat/completions"
    fallback=os.getenv("FALLBACK_BASE_URL", "")
    urls=[primary]+([fallback.rstrip('/')+"/chat/completions"] if fallback else [])
    headers={"Authorization":"Bearer "+(os.getenv("OLLAMA_API_KEY", "") if ollama else os.getenv("OPENAI_API_KEY", ""))}
    async with httpx.AsyncClient(timeout=20) as client:
        last=None
        for url in urls:
            try:
                response=await client.post(url,headers=headers,json={"model":model,"messages":messages,"max_tokens":max_tokens})
                if response.status_code>=500:
                    last=httpx.HTTPStatusError("upstream server error",request=response.request,response=response)
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.TimeoutException,httpx.HTTPStatusError) as exc:
                last=exc
        raise last or httpx.HTTPError("no upstream configured")
