# Deployment Information

## Public URL

https://production-ai-agent-0g7r.onrender.com

## Platform

**Render** — Blueprint `06-lab-complete/render.yaml`:

- Web Service `production-ai-agent`: `runtime: docker`, build từ `06-lab-complete/Dockerfile` (multi-stage, `python:3.11-slim`, user non-root), `healthCheckPath: /health`
- Redis (Key Value) `agent-redis`: lưu state rate limit và cost guard

Code deploy là agent Part 6 trong `06-lab-complete/` (cùng code đã chạy `check_production_ready.py`).

## Test Commands

```bash
BASE=https://production-ai-agent-0g7r.onrender.com
AGENT_API_KEY=<key trong tab Environment của Render — không commit>

curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"     # 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"      # 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'   # 200
```

Kết quả:

```text
200   # GET /health  -> {"status":"ok","uptime_seconds":2.1,"environment":"production"}
200   # GET /ready   -> {"ready":true,"redis":"ok"}
401   # POST /ask không có key -> {"detail":"Invalid or missing API key. Include header: X-API-Key: <key>"}
200   # POST /ask có X-API-Key đúng (key lấy từ tab Environment của Render, không ghi ra đây)
```

### Health check

```bash
curl $BASE/health
# {"status":"ok","uptime_seconds":...,"environment":"production"}
```

### API test (có xác thực)

```bash
curl -X POST $BASE/ask \
  -H "X-API-Key: $AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
```

> Gói Free của Render cho service ngủ sau 15 phút không có request; lần gọi đầu sau đó mất ~30–60 s để khởi động lại.

## Environment Variables Set

Đặt trên Render (khai báo trong `render.yaml`), **không** ghi giá trị secret trong code hay repo:

| Biến | Nguồn |
|---|---|
| `AGENT_API_KEY` | `generateValue: true` — Render tự sinh |
| `REDIS_URL` | `fromService` → connection string của `agent-redis` |
| `ENVIRONMENT` | `production` |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `DAILY_BUDGET_USD` | `1.0` |
| `PORT` | Render tự cấp; app nghe theo `${PORT:-8000}` |

## Screenshots

Ảnh `test.jpg`: chạy 4 lệnh trên trong Git Bash, kết quả `200 / 200 / 401 / 200` (key nhập bằng `read -s`, không hiện trên màn hình).


- [Deployment dashboard](screenshots/dashboard.jpg)
- [Service running](screenshots/running.jpg)
- [Test results](screenshots/test.jpg)
