# aegisgate

## Problem Statement

Enterprise AI deployments fail operationally when provider credentials, spend controls, tool permissions, and sensitive-data handling live in individual applications. Aegisgate places those decisions in a service that authenticates each virtual key, checks budgets and policy, and records request outcomes.

## Request Lifecycle

```text
                         CONTROL PLANE
                 PostgreSQL virtual key registry
                        | create/revoke
                        v
Client -> Authorization -> FastAPI gateway -> Redis policy/cache
                              |                    |
                              | guardrails          | RPM/TPM, spend, cache
                              v                    v
                       OpenAI/Ollama/mock <- clean request
                              |
                              v
                         Client response
                              |
                  asyncio audit queue (off path)
                              v
                       PostgreSQL audit
```

## Measured Benchmark Results

Measured on the local Docker Compose stack with 300 requests per concurrency level. Mock upstream has no configured delay; reported latency includes the gateway and local HTTP transport. Raw measurements are in `artifacts/benchmark_results.json`.

| Concurrency | Requests | Throughput (requests/s) | P50 latency (ms) | P95 latency (ms) | Cache hits |
|---:|---:|---:|---:|---:|---:|
| 1 | 300 | 153.03 | 6.64 | 8.00 | 80 (6.09 ms mean) |
| 10 | 300 | 229.64 | 44.14 | 53.43 | 73 (37.96 ms mean) |
| 25 | 300 | 224.38 | 111.01 | 123.85 | 78 (101.59 ms mean) |

## Design Trade-offs & Rejected Alternatives

- Redis Lua increments keep RPM and TPM decisions atomic across replicas. Process-local counters lose correctness during restarts and with multiple workers.
- Verhoeff and Luhn checks reduce false-positive masking compared with matching digit shapes alone.
- The bounded asyncio queue batches audit inserts away from response handling. A full queue drops new telemetry rather than blocking inference; synchronous commits would add database latency to every response.
- Semantic matching uses normalized word and adjacent-word hashing to avoid a model download. It is cheaper to deploy than an embedding model, but paraphrase recall is limited. Threshold: cosine similarity 0.92.

## Known Limitations & Failure Modes

- Similarity cache entries can be wrong for time-sensitive prompts. Keep cacheable requests at temperature 0.2 or lower and send `Cache-Control: no-cache` when freshness matters.
- CPU embedding alternatives may add latency; this implementation uses a small deterministic hashed representation and is not a sentence-transformer substitute.
- The injection detector covers known direct patterns. It cannot reliably identify indirect injection carried inside retrieved content or images.
- Tool validation is intentionally limited to the included read-only query and refund examples. Production deployments should validate every tool against registered JSON Schema and enforce downstream authorization.
- Redis or PostgreSQL outage prevents normal startup or policy enforcement. Audit queue overflow drops audit events; operators should monitor queue depth and database health.
- Provider routing currently supports OpenAI-compatible endpoints and mock mode. Local Ollama can be configured with `OLLAMA_BASE_URL`, but fallback routing and token pricing need deployment-specific policies.

## Quickstart

1. `docker-compose up -d --build`
2. `python3 -m pytest`
3. `python3 -m src.benchmark`

Create a key with `POST /admin/keys` and `Authorization: Bearer local-admin-token`. The returned virtual key is the only credential clients send to Aegisgate.


## Operator console

The FastAPI root serves a responsive console that reads live gateway health and audit aggregates, creates and revokes virtual keys, and sends chat and tool-policy requests through the API. It does not store credentials in browser storage. The local Compose admin token is `local-admin-token`; set `ADMIN_TOKEN` to a private deployment secret. For a separately hosted console, set `CORS_ORIGINS` to its exact origin. Same-origin deployment needs no CORS setting. The root response revalidates on each visit.
