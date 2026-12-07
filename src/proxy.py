import os, httpx

async def complete(model, messages, max_tokens=256):
    if os.getenv("MOCK_UPSTREAM", "true").lower() == "true":
        text = " ".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
        return {"id":"mock", "object":"chat.completion", "model":model, "choices":[{"index":0,"message":{"role":"assistant","content":text},"finish_reason":"stop"}], "usage":{"prompt_tokens":max(1,len(text)//4),"completion_tokens":max(1,len(text)//4),"total_tokens":max(2,len(text)//2)}}
    url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1") + "/chat/completions"
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url, headers={"Authorization":"Bearer " + os.getenv("OPENAI_API_KEY", "")}, json={"model":model,"messages":messages,"max_tokens":max_tokens})
        response.raise_for_status()
        return response.json()
