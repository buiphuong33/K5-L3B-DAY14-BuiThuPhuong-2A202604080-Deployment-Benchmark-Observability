# Mission Answers — Day 14

> Bài làm cá nhân · Repo `K5-L3B-DAY14-BuiThuPhuong-2A202604080-Deployment-Benchmark-Observability`

---

## Part 1: Localhost vs Production

### Exercise 1.1 — Anti-patterns trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secret (dòng 17–18):** `OPENAI_API_KEY = "sk-..."` và `DATABASE_URL` chứa `admin:password123` nằm thẳng trong code. Push lên GitHub là lộ key và mật khẩu DB; muốn đổi key phải sửa code và deploy lại.
2. **Không có config management (dòng 22–23):** `DEBUG = True`, `MAX_TOKENS = 500` cố định. Không thể dùng cấu hình khác nhau cho dev/staging/production mà không sửa code.
3. **Dùng `print()` thay vì logging (dòng 33, 37):** không có level, không timestamp, không có cấu trúc JSON nên log aggregator (Loki, Datadog, Railway logs) không lọc/tìm kiếm được; không tắt được log debug khi lên production.
4. **Log ra secret (dòng 34):** `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` — API key xuất hiện trong log, ai đọc được log là lấy được key.
5. **Không có health check:** không có `/health` hay `/ready` (gọi `/health` trả `404`). Platform không biết agent còn sống hay đã treo để restart, load balancer không biết khi nào nên gửi traffic vào.
6. **Bind `host="localhost"` (dòng 50):** chỉ nhận kết nối từ chính máy đó; chạy trong container hoặc trên cloud thì bên ngoài không gọi vào được (cần `0.0.0.0`).
7. **Port cố định `8000` (dòng 51):** Railway/Render inject cổng qua biến `PORT`; cứng port thì app không nhận được traffic trên cloud.
8. **`reload=True` (dòng 52):** chế độ tự reload chỉ dành cho dev — tốn tài nguyên, theo dõi file liên tục, không phù hợp production.
9. **Không xử lý graceful shutdown:** không bắt SIGTERM, không có bước dọn dẹp. Khi platform deploy/scale, request đang chạy bị cắt ngang.

### Exercise 1.2 — Chạy bản develop

```bash
cd 01-localhost-vs-production/develop
pip install -r requirements.txt
python app.py
curl -i -X POST "http://localhost:8000/ask?question=Hello"
```

Output:

```text
HTTP/1.1 200 OK
server: uvicorn
content-type: application/json

{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

```bash
curl -i http://localhost:8000/health
```

```text
HTTP/1.1 404 Not Found
```

Log của server (chứng minh secret bị in ra):

```text
INFO:     Uvicorn running on http://localhost:8000 (Press CTRL+C to quit)
INFO:     Started reloader process [24984] using WatchFiles
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
[DEBUG] Response: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.
INFO:     127.0.0.1:54473 - "POST /ask?question=Hello HTTP/1.1" 200 OK
```

**Nhận xét:** app chạy được, nhưng chưa production-ready: chỉ nghe ở `localhost`, chạy chế độ reloader, in API key ra log, không có `/health`.

> Ghi chú: trên Windows lần chạy đầu bị `500 Internal Server Error` do `UnicodeEncodeError` khi `print()` câu trả lời tiếng Việt ra console (codepage `charmap`). Chạy lại với `PYTHONIOENCODING=utf-8` thì hết. Đây cũng là một ví dụ cho thấy `print()` phụ thuộc môi trường chạy — một lý do nữa để dùng logging đã cấu hình encoding.

### Exercise 1.3 — Chạy bản production và so sánh

```bash
cd ../production
cp .env.example .env        # .env đã nằm trong .gitignore, không commit
pip install -r requirements.txt
python app.py
```

```bash
curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
```

```text
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","model":"gpt-4o-mini"}
```

```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
```

```text
{"status":"ok","uptime_seconds":5.6,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:04:50.094147+00:00"}
{"ready":true}
```

Log của server:

```text
WARNING:root:OPENAI_API_KEY not set — using mock LLM
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
INFO:     127.0.0.1:54483 - "POST /ask HTTP/1.1" 200 OK
INFO:     127.0.0.1:54485 - "GET /health HTTP/1.1" 200 OK
INFO:     127.0.0.1:54487 - "GET /ready HTTP/1.1" 200 OK
```

Bản production nghe ở `0.0.0.0`, không chạy reloader, không in key ra log, và chỉ cảnh báo khi thiếu key thay vì lộ key.

**Bảng so sánh**

| Feature        | Develop                              | Production                                           | Tại sao quan trọng?                                                                           |
| -------------- | ------------------------------------ | ---------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| Config         | Hardcode trong code (dòng 17–23)     | Đọc từ env vars qua `config.py` / `.env`             | Secret không nằm trong Git; mỗi môi trường đổi cấu hình mà không sửa code (12-Factor: Config) |
| Secrets        | Key in ra log (dòng 34)              | Không log secret, chỉ log độ dài câu hỏi/câu trả lời | Log thường được nhiều người/hệ thống đọc — lộ log là lộ key                                   |
| Health check   | Không có (`/health` → 404)           | `/health` (liveness) và `/ready` (readiness)         | Platform tự restart khi agent chết; load balancer chỉ gửi traffic khi agent sẵn sàng          |
| Logging        | `print()`                            | `logging` với format JSON (`time`, `level`, `msg`)   | Lọc theo level, parse được bằng log aggregator, tắt debug bằng cấu hình                       |
| Shutdown       | Bị tắt đột ngột                      | `lifespan` (startup/shutdown) + handler SIGTERM      | Khi deploy/scale, request đang chạy được xử lý xong, kết nối được đóng gọn                    |
| Host / Port    | `localhost:8000` cố định             | `0.0.0.0` + `PORT` từ env                            | Chạy được trong container; cloud tự inject cổng                                               |
| Reload / Debug | `reload=True`, `DEBUG=True` luôn bật | Chỉ bật khi `DEBUG=true`                             | Tránh tốn tài nguyên và lộ thông tin debug trên production                                    |
| CORS           | Không cấu hình                       | `ALLOWED_ORIGINS` từ env                             | Chỉ frontend được phép mới gọi được API từ trình duyệt                                        |

### Checkpoint 1 — Tự trả lời

- **Vì sao hardcode secret nguy hiểm?** Code được push lên Git, chia sẻ, fork; secret trong code (và trong lịch sử commit) coi như công khai. Bot quét GitHub tìm key chỉ trong vài phút. Đổi key lại phải sửa code và deploy lại.
- **Dùng environment variables thế nào?** Khai báo trong `.env` khi chạy local (không commit) hoặc trên dashboard của Railway/Render; code đọc qua `os.getenv` / `pydantic-settings` (`config.py`).
- **Vai trò health check?** `/health` cho platform biết process còn sống (không thì restart); `/ready` cho load balancer biết đã sẵn sàng nhận traffic (không thì tạm ngừng gửi request vào).
- **Graceful shutdown là gì?** Khi nhận SIGTERM, app ngừng nhận request mới, xử lý nốt request đang chạy, đóng kết nối Redis/DB rồi mới thoát — thay vì bị tắt ngang.

---

## Part 2: Docker

### Exercise 2.1 — Đọc `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (dòng 8) — bản Python đầy đủ (Debian + build tools), khoảng 1 GB.
2. **Working directory:** `/app` (dòng 11, `WORKDIR /app`) — mọi lệnh `COPY`/`RUN`/`CMD` sau đó chạy trong thư mục này.
3. **Vì sao `COPY requirements.txt` trước:** Docker build theo từng layer và cache từng layer; một layer chỉ build lại khi nó hoặc layer phía trước thay đổi. `requirements.txt` ít khi đổi, còn `app.py` đổi liên tục. Copy requirements + `pip install` trước (dòng 14–17) rồi mới copy code (dòng 20) thì khi chỉ sửa code, Docker dùng lại cache của bước cài thư viện → build lại mất vài giây thay vì cài lại toàn bộ. Nếu `COPY . .` đứng trước, mỗi lần sửa một dòng code đều phải `pip install` lại.
4. **`CMD` vs `ENTRYPOINT`:** `CMD` là lệnh/tham số **mặc định**, bị ghi đè khi chạy `docker run <image> <lệnh khác>`. `ENTRYPOINT` là chương trình **cố định** luôn chạy, tham số truyền vào `docker run` được nối thêm vào sau nó. Hay dùng kết hợp: `ENTRYPOINT ["python"]` + `CMD ["app.py"]`. Dockerfile này chỉ dùng `CMD ["python", "app.py"]` (dòng 30), nên có thể ghi đè, ví dụ `docker run my-agent:develop python -V`.

### Exercise 2.2 — Build và chạy image develop

```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -p 8000:8000 my-agent:develop
curl -i -X POST "http://localhost:8000/ask?question=What%20is%20Docker"
curl http://localhost:8000/health
```

Output:

```text
HTTP/1.1 200 OK
server: uvicorn
content-type: application/json

{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
{"status":"ok","uptime_seconds":239.9,"container":true}
```

Image size: `my-agent:develop` = **1.15 GB**.

### Exercise 2.3 — Multi-stage build (`02-docker/production/Dockerfile`)

- **Stage 1 `builder` (dòng 16–29):** từ `python:3.11-slim`, cài `gcc`, `libpq-dev` (công cụ để compile thư viện), rồi `pip install --user` toàn bộ dependencies vào `/root/.local`. Image này không dùng để deploy.
- **Stage 2 `runtime` (dòng 36–72):** bắt đầu lại từ `python:3.11-slim` sạch, chỉ `COPY --from=builder` thư mục thư viện đã cài + code `main.py` + `utils/`. Ngoài ra: tạo và chạy bằng user không phải root `appuser` (dòng 40, 58 — kiểm tra `docker run --rm my-agent:advanced whoami` → `appuser`), có `HEALTHCHECK` gọi `/health` (dòng 68), chạy `uvicorn` 2 workers trên `0.0.0.0`.
- **Vì sao nhỏ hơn:** (1) base `slim` thay vì bản full; (2) `gcc`, header, cache `apt`/`pip` chỉ nằm ở stage builder, không được copy sang image cuối; (3) chỉ copy đúng file cần chạy thay vì cả thư mục.

```bash
docker build -f 02-docker/production/Dockerfile -t my-agent:advanced .
docker images | grep my-agent
```

```text
my-agent   advanced   f5ee67830a1c   163MB
my-agent   develop    1857f630cecb   1.15GB
```

| Image                                                 | Size (`docker images`) | Size chính xác (`docker image inspect`) |
| ----------------------------------------------------- | ---------------------- | --------------------------------------- |
| `my-agent:develop` (single-stage, `python:3.11`)      | 1.15 GB                | 1,154,311,927 bytes                     |
| `my-agent:advanced` (multi-stage, `python:3.11-slim`) | 163 MB                 | 162,882,434 bytes                       |

**Chênh lệch:** (1154.3 − 162.9) / 1154.3 ≈ **85.9 %** nhỏ hơn (image production chỉ bằng ~14 % image develop).

### Exercise 2.4 — Docker Compose stack (`02-docker/production/docker-compose.yml`)

**Sơ đồ các service:**

```text
                 ┌──────────────── network "internal" (bridge) ────────────────┐
Client ──:80──►  │  nginx (nginx:alpine)                                         │
                 │    upstream agent_backend → agent:8000                        │
                 │        │                                                      │
                 │        ▼                                                      │
                 │  agent (build từ 02-docker/production/Dockerfile, target      │
                 │         runtime; không mở port ra ngoài)                      │
                 │        ├──► redis:6379   (redis:7-alpine — session, rate limit)│
                 │        └──► qdrant:6333  (qdrant/qdrant:v1.9.0 — vector DB)   │
                 └──────────────────────────────────────────────────────────────┘
Volumes: redis_data, qdrant_data (dữ liệu không mất khi container restart)
```

**Các service giao tiếp thế nào:**

- Chỉ **nginx** publish cổng ra máy host (`80:80`, `443:443`); `agent`, `redis`, `qdrant` chỉ nằm trong network `internal` nên bên ngoài không gọi thẳng được.
- Các container gọi nhau bằng **tên service** qua DNS nội bộ của Docker: nginx `proxy_pass` tới `agent:8000`, agent dùng `REDIS_URL=redis://redis:6379/0` và `QDRANT_URL=http://qdrant:6333`.
- `depends_on: condition: service_healthy`: agent chỉ start khi redis (`redis-cli ping`) và qdrant (mở được TCP 6333) đã healthy. Agent cũng có healthcheck gọi `/health`, `restart: unless-stopped` để tự khởi động lại.
- Secrets đọc từ `env_file: .env.local` (nằm trong `.gitignore`), không ghi trong `docker-compose.yml`.

**Kết quả test qua Nginx:**

> Trên máy em, cổng 80 bị dịch vụ HTTP của Windows (`Microsoft-HTTPAPI`) chiếm và cổng 8080 bị Apache (XAMPP) chiếm, nên em map Nginx ra cổng **8088** bằng một file override, không sửa `docker-compose.yml` của đề:
>
> ```yaml
> # ports-8088.yml
> services:
>   nginx:
>     ports: !override
>       - "8088:80"
> ```

```bash
cd 02-docker/production
touch .env.local
docker compose -p k5-day14-docker -f docker-compose.yml -f ports-8088.yml up -d --build
docker compose -p k5-day14-docker ps
```

```text
agent  | k5-day14-docker-agent | Up 26 seconds (healthy) | 8000/tcp
nginx  | nginx:alpine          | Up 26 seconds           | 0.0.0.0:8088->80/tcp
qdrant | qdrant/qdrant:v1.9.0  | Up 38 seconds (healthy) | 6333-6334/tcp
redis  | redis:7-alpine        | Up 38 seconds (healthy) | 6379/tcp
```

4 service được start; chỉ nginx publish cổng ra host, các service còn lại chỉ có cổng nội bộ. Thứ tự start đúng theo `depends_on`: redis, qdrant healthy → agent → nginx.

```bash
curl -i http://localhost:8088/health
```

```text
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":54.2,"version":"2.0.0","timestamp":"2026-11-26T08:45:14.937404"}
```

```bash
curl -i -X POST http://localhost:8088/ask -H "Content-Type: application/json" -d '{"question":"Explain microservices"}'
```

```text
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Log xác nhận request đi qua Nginx rồi mới tới agent (agent thấy IP nội bộ của nginx `172.21.0.5`, không thấy client):

```text
nginx-1  | 172.21.0.1 - - [26/Nov/2026:08:45:15 +0000] "POST /ask HTTP/1.1" 200 126 "-" "curl/8.4.0"
agent-1  | INFO:     172.21.0.5:38970 - "POST /ask HTTP/1.1" 200 OK
```

Header `Server: nginx` và các security header (`X-Frame-Options`, `X-Content-Type-Options`, `X-XSS-Protection`) do Nginx thêm vào — agent không tự trả các header này.

```bash
docker compose -p k5-day14-docker down
```

---

## Part 3: Cloud Deployment

### Exercise 3.2 — Deploy Render (nền tảng chính)

Deploy chính agent Part 6 (`06-lab-complete/`) bằng Render Blueprint (`06-lab-complete/render.yaml`): một Web Service build từ `Dockerfile` + một Redis (Key Value) của Render. `AGENT_API_KEY` do Render tự sinh (`generateValue: true`), `REDIS_URL` nối tự động từ service Redis (`fromService`), `PORT` do Render cấp.

- **Public URL:** https://production-ai-agent-0g7r.onrender.com
- Chi tiết, lệnh test và ảnh: [DEPLOYMENT.md](DEPLOYMENT.md)

Kết quả 4 lệnh tự kiểm ở CP6:

```text
200   # GET /health  -> {"status":"ok","uptime_seconds":2.1,"environment":"production"}
200   # GET /ready   -> {"ready":true,"redis":"ok"}
401   # POST /ask không có key -> {"detail":"Invalid or missing API key. Include header: X-API-Key: <key>"}
200   # POST /ask có X-API-Key đúng (key lấy từ tab Environment của Render, không ghi ra đây)
```

### So sánh `railway.toml` với `render.yaml`

|                          | `railway.toml`                                                                                               | `render.yaml`                                                                                                                                                                         |
| ------------------------ | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Phạm vi                  | Chỉ cấu hình **một service**: cách build và cách deploy                                                      | **Blueprint** (Infrastructure as Code) mô tả **cả hệ thống**: web service + Redis, và nối chúng với nhau                                                                              |
| Build                    | `builder = "DOCKERFILE"`, `dockerfilePath`                                                                   | `runtime: docker`, `dockerfilePath`, `dockerContext`, `rootDir: 06-lab-complete` (vì file nằm trong thư mục con của repo)                                                             |
| Health check             | `healthcheckPath = "/health"`, `healthcheckTimeout`                                                          | `healthCheckPath: /health`                                                                                                                                                            |
| Restart                  | `restartPolicyType = "ON_FAILURE"`, số lần thử lại                                                           | Render tự quản lý, không cấu hình trong file                                                                                                                                          |
| Redis                    | Không khai báo được trong file — tạo bằng `railway add --database redis` hoặc dashboard                      | Khai báo luôn service `type: redis` trong cùng file                                                                                                                                   |
| Biến môi trường / secret | Không nằm trong file; đặt trên dashboard hoặc `railway variables` (có thể tham chiếu `${{Redis.REDIS_URL}}`) | Khai báo trong `envVars`; secret dùng `generateValue: true` (Render tự sinh) hoặc `sync: false` (điền tay trên dashboard), không ghi giá trị thật; `REDIS_URL` lấy bằng `fromService` |
| Nguồn code               | `railway up` upload thẳng thư mục local, không cần GitHub                                                    | Render kéo code từ repo GitHub, tự deploy lại khi push                                                                                                                                |

**Vì sao khác nhau:** Railway thiên về CLI + dashboard — file `railway.toml` chỉ là "cách build/chạy service này", còn hạ tầng (Redis, biến) tạo bằng lệnh hoặc giao diện. Render Blueprint theo hướng IaC — cả hạ tầng nằm trong một file trong Git, tạo lại được y hệt ở account/môi trường khác chỉ bằng cách apply file. Đổi lại, `render.yaml` dài và chặt hơn (phải khai báo đúng tên service, plan, cách nối biến). Điểm chung: cả hai build từ cùng một `Dockerfile`, đều kiểm tra `/health`, và app nghe theo biến `PORT` do platform cấp (`${PORT:-8000}` trong `CMD`).

### Exercise 3.3 — Pipeline Cloud Run (`03-cloud-deployment/production-cloud-run/`)

`cloudbuild.yaml` mô tả pipeline CI/CD 4 bước chạy tuần tự trên Cloud Build, mỗi bước chỉ chạy khi bước trước thành công (`waitFor`):

1. **test** — trong container `python:3.11-slim`, cài `requirements.txt` + `pytest` rồi chạy `pytest tests/`; test fail thì pipeline dừng, không build.
2. **build** — `docker build` image, gắn 2 tag `ai-agent:$COMMIT_SHA` và `ai-agent:latest`, dùng `--cache-from :latest` để tận dụng layer cache.
3. **push** — đẩy cả 2 tag lên Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **deploy** — `gcloud run deploy` image theo đúng `$COMMIT_SHA` (truy vết và rollback được) lên region `asia-southeast1`: 1–10 instance, 512Mi RAM / 1 CPU, timeout 60 s, `ENVIRONMENT=production`, `OPENAI_API_KEY` lấy từ Secret Manager.

`service.yaml` là bản khai báo IaC (Knative) cho cùng service: `minScale: 1` để tránh cold start, `maxScale: 10`, mỗi instance tối đa 80 request đồng thời (`containerConcurrency`), secret `OPENAI_API_KEY` / `AGENT_API_KEY` đọc từ Secret Manager, `livenessProbe` gọi `/health` và `startupProbe` gọi `/ready` trước khi nhận traffic.

---

## Part 4: API Security

> Trên máy em cổng 8000 đang có container khác chạy, nên em chạy cả hai bản ở cổng **8010** bằng `python -m uvicorn app:app --port 8010`. Ngoài số cổng, lệnh giống hệt đề.

### Exercise 4.1 — API Key authentication (`04-api-gateway/develop/app.py`)

```bash
cd 04-api-gateway/develop
pip install -r requirements.txt
AGENT_API_KEY=secret-key-123 python -m uvicorn app:app --port 8010
```

**Không có key → 401**

```bash
curl -i -X POST http://localhost:8010/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
```

```text
HTTP/1.1 401 Unauthorized
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}
```

**Sai key → 403**

```bash
curl -i -X POST http://localhost:8010/ask -H "X-API-Key: wrong" -H "Content-Type: application/json" -d '{"question":"Hello"}'
```

```text
HTTP/1.1 403 Forbidden
content-type: application/json

{"detail":"Invalid API key."}
```

**Đúng key → 200**

```bash
curl -i -X POST http://localhost:8010/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question":"Hello"}'
```

```text
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

**Trả lời câu hỏi:**

- **API key được check ở đâu?** Trong dependency `verify_api_key` (dòng 39–54). `APIKeyHeader(name="X-API-Key")` (dòng 36) đọc header, và endpoint `/ask` gắn `Depends(verify_api_key)` (dòng 70) nên FastAPI chạy hàm kiểm tra trước khi vào handler. Endpoint `/` không gắn dependency nên vẫn public.
- **Sai key thì sao?** Thiếu header → `401 Unauthorized` (chưa xác thực). Có header nhưng sai giá trị → `403 Forbidden` (xác thực thất bại). Request bị chặn trước khi gọi LLM, nên không tốn tiền.
- **Rotate key thế nào?** Key đọc từ env var `AGENT_API_KEY` (dòng 35), không nằm trong code: đổi giá trị biến môi trường trên platform rồi restart/redeploy là xong, không sửa code. Để rotate không gián đoạn: cho app tạm chấp nhận cả key cũ và key mới (ví dụ `AGENT_API_KEYS=old,new`), báo client chuyển sang key mới, rồi gỡ key cũ.

### Exercise 4.2 — JWT authentication (`04-api-gateway/production/`)

```bash
cd ../production
pip install -r requirements.txt
python -m uvicorn app:app --port 8010
```

**Lấy token** (`POST /auth/token`, tài khoản `student` / `demo123`):

```bash
curl -X POST http://localhost:8010/auth/token -H "Content-Type: application/json" \
  -d '{"username":"student","password":"demo123"}'
```

```text
{"access_token":"eyJhbGciOi...<masked>","token_type":"bearer","expires_in_minutes":60,"hint":"Include in header: Authorization: Bearer eyJhbGciOi...<masked>"}
```

Sai mật khẩu:

```text
HTTP/1.1 401 Unauthorized
{"detail":"Invalid credentials"}
```

**Gọi `/ask` không có token → 401**

```bash
curl -i -X POST http://localhost:8010/ask -H "Content-Type: application/json" -d '{"question":"Explain JWT"}'
```

```text
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}
```

**Token giả → 403**

```text
HTTP/1.1 403 Forbidden
{"detail":"Invalid token."}
```

**Có token hợp lệ → 200**

```bash
TOKEN=$(curl -s -X POST http://localhost:8010/auth/token -H "Content-Type: application/json" \
  -d '{"username":"student","password":"demo123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -i -X POST http://localhost:8010/ask -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"question":"Explain JWT"}'
```

```text
HTTP/1.1 200 OK
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Explain JWT","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.9e-05}}
```

**JWT flow (`auth.py`):**

1. Client gửi `username/password` tới `POST /auth/token`. `authenticate_user()` so với `DEMO_USERS` (dòng 27–29, 70–74); sai → 401.
2. `create_token()` (dòng 35–43) tạo payload gồm `sub` (username), `role` (`user`/`admin`), `iat`, `exp` = now + 60 phút, rồi **ký** bằng `JWT_SECRET` với thuật toán `HS256`. Token = `header.payload.signature` (base64).
3. Client gửi token ở mỗi request: `Authorization: Bearer <token>`.
4. `verify_token()` (dòng 46–67) gọi `jwt.decode()` kiểm tra chữ ký và hạn: thiếu token → 401, hết hạn → 401 `Token expired`, chữ ký sai/token giả → 403. Hợp lệ thì trả `{username, role}` cho endpoint dùng.

Ưu điểm so với API key: **stateless** — server không cần tra DB mỗi request, chỉ cần verify chữ ký; token mang theo `role` nên phân quyền được (user/admin) và tự hết hạn sau 60 phút. Lưu ý: payload JWT chỉ được encode chứ không mã hoá, không được để secret trong đó; và `JWT_SECRET` phải đặt bằng env var (giá trị mặc định ở dòng 22 chỉ dùng cho demo).

### Exercise 4.3 — Rate limiting

Dùng `$TOKEN` ở trên (request số 1 là lệnh `/ask` ở 4.2), gọi tiếp liên tục:

```bash
for i in $(seq 2 13); do
  curl -s -o /dev/null -w "Request $i: %{http_code}\n" -X POST http://localhost:8010/ask \
    -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d "{\"question\":\"Test $i\"}"
done
```

```text
Request 2: 200
Request 3: 200
Request 4: 200
Request 5: 200
Request 6: 200
Request 7: 200
Request 8: 200
Request 9: 200
Request 10: 200
Request 11: 429
Request 12: 429
Request 13: 429
```

Chi tiết một response 429:

```text
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795684753
retry-after: 56
content-type: application/json

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":56}}
```

**Trả lời câu hỏi (`rate_limiter.py`):**

- **Algorithm:** **Sliding window log**. Mỗi user có một `deque` lưu timestamp các request (dòng 27). Mỗi lần `check()`: bỏ các timestamp cũ hơn 60 giây (dòng 39–40), nếu số còn lại ≥ limit thì raise 429 kèm `Retry-After` = thời gian đến khi request cũ nhất rời cửa sổ (dòng 45–58), ngược lại thêm timestamp hiện tại (dòng 65). Khác fixed window ở chỗ không bị "dồn" 2× request ở ranh giới giữa hai phút.
- **Limit:** user thường **10 request / 60 giây** (`rate_limiter_user`, dòng 86); admin **100 request / 60 giây** (`rate_limiter_admin`, dòng 87). Kết quả test khớp: request 1–10 → 200, từ request 11 → 429.
- **Bypass cho admin:** không bỏ hẳn limit mà dùng limiter riêng có hạn mức cao hơn, chọn theo `role` trong JWT: `limiter = rate_limiter_admin if role == "admin" else rate_limiter_user` (`app.py` dòng 141). Tài khoản `teacher` có role `admin`. Muốn bypass hoàn toàn thì có thể bỏ qua `limiter.check()` khi `role == "admin"`, nhưng giữ một hạn mức cao vẫn an toàn hơn (phòng token admin bị lộ).
- **Hạn chế:** `deque` nằm trong RAM của process → khi chạy nhiều instance mỗi instance đếm riêng (user được 10 × N request/phút), restart là mất bộ đếm. Bản production thật (Part 6) chuyển sang Redis (sorted set `ZADD`/`ZREMRANGEBYSCORE`/`ZCARD` theo timestamp).

### Exercise 4.4 — Cost guard (`cost_guard.py`)

**Cách bản có sẵn hoạt động:**

- Tính tiền theo token với giá GPT-4o-mini: $0.15 / 1M input token, $0.60 / 1M output token (dòng 20–21).
- **Trước khi gọi LLM**, `app.py` gọi `cost_guard.check_budget(username)` (dòng 60–91):
  - tổng chi của cả hệ thống ≥ **$10/ngày** → `503 Service Unavailable` (dòng 68–73) — bảo vệ hoá đơn toàn công ty;
  - chi của user ≥ **$1/ngày** → `402 Payment Required` (dòng 76–85);
  - dùng ≥ 80 % budget → ghi log warning (dòng 88–91).
- **Sau khi gọi LLM**, `record_usage()` (dòng 93–110) cộng dồn token và chi phí của user và của toàn hệ thống.
- Bản demo lưu usage trong dict theo ngày, trong RAM.

Kiểm tra usage sau 10 request:

```bash
curl http://localhost:8010/me/usage -H "Authorization: Bearer $TOKEN"
```

```text
{"user_id":"student","date":"2026-11-26","requests":10,"input_tokens":40,"output_tokens":300,"cost_usd":0.000186,"budget_usd":1.0,"budget_remaining_usd":0.999814,"budget_used_pct":0.0}
```

Log server ghi nhận từng request:

```text
INFO:cost_guard:Usage: user=student req=1 cost=$0.0000/1.0
INFO:cost_guard:Usage: user=student req=3 cost=$0.0001/1.0
...
```

> Nhận xét: trong response của `/ask`, field `usage.budget_remaining_usd` thực ra đang trả `usage.total_cost_usd` (tiền **đã tiêu**, `1.9e-05`), không phải tiền còn lại — đặt tên sai trong `app.py`. Endpoint `/me/usage` mới trả đúng `budget_remaining_usd`.

**Implement `check_budget` với Redis** (budget $10/tháng mỗi user, reset đầu tháng):

```python
import os
from datetime import datetime, timezone

import redis

r = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)

MONTHLY_BUDGET_USD = 10.0


def check_budget(user_id: str, estimated_cost: float) -> bool:
    """Return True nếu còn budget (và ghi nhận chi phí), False nếu vượt."""
    month_key = datetime.now(timezone.utc).strftime("%Y-%m")
    key = f"budget:{user_id}:{month_key}"          # mỗi tháng một key mới → tự "reset"

    current = float(r.get(key) or 0)
    if current + estimated_cost > MONTHLY_BUDGET_USD:
        return False                               # endpoint trả 402

    r.incrbyfloat(key, estimated_cost)             # cộng dồn atomic
    r.expire(key, 32 * 24 * 3600)                  # key cũ tự xoá sau ~1 tháng
    return True
```

- Key chứa `YYYY-MM` nên sang tháng mới là key mới, giá trị bắt đầu từ 0 — không cần cron reset; `EXPIRE` 32 ngày để key cũ tự dọn.
- Lưu ở Redis nên mọi instance dùng chung một con số; restart không mất dữ liệu.
- `INCRBYFLOAT` là atomic. Giữa `GET` và `INCRBYFLOAT` vẫn có khe race nhỏ khi nhiều request cùng lúc; muốn chặt chẽ tuyệt đối thì gộp thành một Lua script hoặc `INCRBYFLOAT` trước rồi kiểm tra kết quả, vượt thì trừ lại.

**Vì sao cần cả rate limit lẫn cost guard?**

|         | Rate limit                                               | Cost guard                                              |
| ------- | -------------------------------------------------------- | ------------------------------------------------------- |
| Đo theo | **Số request** / thời gian                               | **Số tiền** (token) / ngày hoặc tháng                   |
| Bảo vệ  | Tốc độ, tài nguyên server — chống spam, brute-force, DoS | Hoá đơn LLM — chống "đốt tiền"                          |
| Mã lỗi  | 429 Too Many Requests                                    | 402 Payment Required / 503 khi hết budget toàn hệ thống |

Hai thứ không thay thế nhau: một user gửi **đúng 10 request/phút** (không vi phạm rate limit) nhưng mỗi request là prompt rất dài vẫn có thể tiêu hết budget, vì chi phí LLM tính theo token chứ không theo số request. Ngược lại, cost guard không chặn được hàng nghìn request rẻ làm quá tải server. Vì vậy cần cả hai.

---

## Part 5: Scaling & Reliability

### Exercise 5.1 — Health checks (`05-scaling-reliability/develop/app.py`)

```bash
cd 05-scaling-reliability/develop
pip install -r requirements.txt
PORT=8010 python app.py        # cổng 8000 trên máy em đang bận
curl -i http://localhost:8010/health
curl -i http://localhost:8010/ready
curl -i -X POST "http://localhost:8010/ask?question=Hello"
```

```text
HTTP/1.1 200 OK
content-type: application/json

{"status":"degraded","uptime_seconds":3.9,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T09:24:19.309633+00:00","checks":{"memory":{"status":"degraded","used_percent":92.5}}}
```

```text
HTTP/1.1 200 OK
content-type: application/json

{"ready":true,"in_flight_requests":1}
```

```text
HTTP/1.1 200 OK
content-type: application/json

{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

**Cách implement:**

- **`/health` — liveness (dòng 104–144):** luôn trả **200** khi process còn trả lời được, kèm `uptime`, `version` và các check phụ (RAM qua `psutil`). Khi RAM máy dùng > 90 % (máy em lúc test 92.5 %) thì `status` chuyển `"degraded"` nhưng **vẫn là HTTP 200** — app vẫn sống, không có lý do restart.
- **`/ready` — readiness (dòng 147–168):** trả **503** khi `_is_ready = False` (đang khởi động, hoặc đang shutdown), ngược lại 200 kèm số request đang xử lý `in_flight_requests` (= 1 vì chính request `/ready` đang được đếm). `_is_ready` chỉ bật `True` sau khi `lifespan` startup load xong (dòng 42–49).

**Liveness khác readiness ở đâu?**

|                                  | `/health` (liveness)                                                              | `/ready` (readiness)                                        |
| -------------------------------- | --------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| Câu hỏi                          | Process còn sống không?                                                           | Đã sẵn sàng nhận traffic chưa?                              |
| Ai gọi                           | Platform / Docker `HEALTHCHECK` / Kubernetes liveness probe                       | Load balancer / Kubernetes readiness probe                  |
| Khi fail                         | **Restart** container                                                             | **Tạm ngừng gửi traffic** vào instance đó, không restart    |
| Phụ thuộc ngoài (Redis, DB) chết | Vẫn **200** — restart app cũng không làm Redis sống lại, chỉ gây restart vòng lặp | Trả **503** — không nên nhận request khi không phục vụ được |

### Exercise 5.2 — Graceful shutdown

**Cách implement trong `develop/app.py`:**

1. Middleware `track_requests` (dòng 72–81) tăng `_in_flight_requests` khi request vào, giảm trong `finally` khi xong.
2. Đăng ký handler cho `SIGTERM` và `SIGINT` (dòng 175–187). Uvicorn bắt tín hiệu và chạy phần **shutdown** của `lifespan`.
3. Phần shutdown (dòng 55–68): đặt `_is_ready = False` → `/ready` trả 503 → load balancer ngừng gửi request mới; rồi **chờ** `_in_flight_requests` về 0 (tối đa 30 s, log `Waiting for N in-flight requests...`); sau đó đóng kết nối và thoát.
4. `uvicorn.run(..., timeout_graceful_shutdown=30)` (dòng 196): uvicorn ngừng nhận connection mới, cho request cũ tối đa 30 s, quá thời gian mới buộc đóng. Platform thường chờ 10–30 s sau SIGTERM rồi mới gửi `SIGKILL`.

**Test SIGTERM thật:** trên Windows không gửi được SIGTERM vào process Python (đây cũng là lý do README yêu cầu WSL2), nên em kiểm bằng `docker stop` lên một container agent của stack 5.4 — `docker stop` gửi **SIGTERM** vào process trong container Linux, chờ 10 s rồi mới SIGKILL:

```bash
docker stop k5-day14-scaling-agent-1
docker logs k5-day14-scaling-agent-1 | tail -6
```

```text
INFO:     172.21.0.6:39346 - "GET /chat/a3340be2-c838-467d-a207-f6aa8803c33f/history HTTP/1.1" 200 OK
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:app:Instance instance-0c0a1e shutting down
INFO:     Application shutdown complete.
INFO:     Finished server process [1]
```

Container nhận SIGTERM → uvicorn `Shutting down` → chạy hook shutdown của `lifespan` (`Instance ... shutting down`) → `Application shutdown complete` → thoát với `Finished server process` — tắt có thứ tự, không bị kill ngang (exit sạch, không phải SIGKILL sau 10 s).

### Exercise 5.3 — Stateless design (`05-scaling-reliability/production/app.py`)

- Không có biến kiểu `conversation_history = {}` trong RAM. Session lưu ở **Redis**: `save_session()` dùng `SETEX session:<id> 3600 <json>` (dòng 59–66, tự hết hạn sau 1 giờ), `load_session()` đọc `GET session:<id>` (dòng 68–74), `append_to_history()` đọc–thêm–ghi lại history (dòng 76–90).
- Mỗi instance có `INSTANCE_ID` riêng (dòng 52); `/chat` trả `served_by` và `storage` để thấy instance nào phục vụ và state nằm ở đâu.
- `REDIS_URL` đọc từ env; nếu không kết nối được Redis thì app rơi về in-memory (`storage: "in-memory"`) — chỉ dùng cho demo một instance.

**Vì sao state trong RAM hỏng khi scale?** Mỗi instance là một process riêng với RAM riêng. Request 1 của user vào instance A → history lưu trong RAM của A. Request 2 được load balancer gửi sang instance B → B không có history đó → agent "quên" cuộc hội thoại. Ngoài ra restart/deploy/scale down là mất sạch state, và không thể thêm instance tuỳ ý. Đưa state ra Redis (dùng chung) thì instance nào cũng như nhau, có thể thêm/bớt/thay thế bất kỳ lúc nào.

### Exercise 5.4 — Load balancing với Nginx

```bash
cd ../production
touch .env.local
docker compose -p k5-day14-scaling up -d --build --scale agent=3
docker compose -p k5-day14-scaling ps
```

```text
k5-day14-scaling-agent-1 | Up 22 seconds (healthy) | 8000/tcp
k5-day14-scaling-agent-2 | Up 21 seconds (healthy) | 8000/tcp
k5-day14-scaling-agent-3 | Up 21 seconds (healthy) | 8000/tcp
k5-day14-scaling-nginx-1 | Up 20 seconds           | 0.0.0.0:8080->80/tcp
k5-day14-scaling-redis-1 | Up 33 seconds (healthy) | 6379/tcp
```

Gửi 10 request (không gửi `session_id`, mỗi request là một session mới) và in `served_by`:

```bash
for i in $(seq 1 10); do
  curl -s -X POST http://localhost:8080/chat -H "Content-Type: application/json" \
    -d "{\"question\":\"Request $i\"}" | python -c "import sys,json;d=json.load(sys.stdin);print(d['served_by'], d['storage'])"
done
```

```text
Request 1 -> instance-08bed7 redis
Request 2 -> instance-0c0a1e redis
Request 3 -> instance-cafeae redis
Request 4 -> instance-08bed7 redis
Request 5 -> instance-0c0a1e redis
Request 6 -> instance-cafeae redis
Request 7 -> instance-08bed7 redis
Request 8 -> instance-0c0a1e redis
Request 9 -> instance-cafeae redis
Request 10 -> instance-08bed7 redis
```

**Quan sát:**

- 3 instance agent chạy, chỉ **nginx** mở cổng 8080 ra host.
- Nginx chia request **round-robin** đều cho 3 instance (08bed7 → 0c0a1e → cafeae → lặp lại). `upstream agent_cluster { server agent:8000; }` (`nginx.conf` dòng 7–9) dùng DNS của Docker: tên service `agent` trả về IP của cả 3 container.
- `proxy_next_upstream error timeout http_503; proxy_next_upstream_tries 3;` (dòng 23–24): nếu một instance lỗi, timeout hoặc trả 503 (đang shutdown, `/ready` fail) thì Nginx tự thử instance khác — client không thấy lỗi.
- Nginx thêm header `X-Served-By: $upstream_addr` (dòng 17) để thấy request đi tới container nào.

### Exercise 5.5 — Test stateless

```bash
python test_stateless.py
```

```text
============================================================
Stateless Scaling Demo
============================================================

Session ID: a3340be2-c838-467d-a207-f6aa8803c33f

Request 1: [instance-cafeae]
  Q: What is Docker?
  A: Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!...

Request 2: [instance-08bed7]
  Q: Why do we need containers?
  A: Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ O...

Request 3: [instance-0c0a1e]
  Q: What is Kubernetes?
  A: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé....

Request 4: [instance-cafeae]
  Q: How does load balancing work?
  A: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé....

Request 5: [instance-08bed7]
  Q: What is Redis used for?
  A: Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ O...

------------------------------------------------------------
Total requests: 5
Instances used: {'instance-cafeae', 'instance-08bed7', 'instance-0c0a1e'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
  [user]: What is Docker?...
  [assistant]: Container là cách đóng gói app để chạy ở mọi nơi. Build once...
  [user]: Why do we need containers?...
  [assistant]: Đây là câu trả lời từ AI agent (mock). Trong production, đây...
  [user]: What is Kubernetes?...
  [assistant]: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đ...
  [user]: How does load balancing work?...
  [assistant]: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đ...
  [user]: What is Redis used for?...
  [assistant]: Đây là câu trả lời từ AI agent (mock). Trong production, đây...

✅ Session history preserved across all instances via Redis!
```

**Giải thích kết quả:** 5 câu hỏi trong **cùng một session** được phục vụ bởi **cả 3 instance** khác nhau (cafeae → 08bed7 → 0c0a1e → ...), vậy mà history cuối vẫn đủ **10 messages** (5 user + 5 assistant) theo đúng thứ tự. Lý do: không instance nào giữ state trong RAM — mỗi request đọc history từ Redis theo `session_id`, thêm câu mới rồi ghi lại Redis, nên instance kế tiếp đọc được đầy đủ. Nếu lưu trong RAM, mỗi instance chỉ thấy phần hội thoại của riêng nó (ví dụ instance cafeae chỉ thấy câu 1 và 4).

> Script không tự tắt instance nào. Em thử thêm: `docker stop k5-day14-scaling-agent-1` (instance `0c0a1e`) rồi gửi tiếp 4 request trong một session mới → cả 4 đều **200** (Nginx chỉ còn chia cho 2 instance còn lại), history đọc lại đủ **8 messages**. Hệ thống vẫn phục vụ bình thường khi mất một instance.
>
> Trên Windows phải chạy `PYTHONIOENCODING=utf-8 python test_stateless.py`, nếu không script lỗi `UnicodeEncodeError` khi in câu trả lời tiếng Việt ra console.

```bash
docker compose -p k5-day14-scaling down
```

---

## Part 6: Final Project — output `check_production_ready.py`

Lần chạy đầy đủ trên Windows (có Docker), trong `06-lab-complete/`:

```text
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ⚠️  Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 11/12 tiêu chí đạt · 42/42 checks passed
  ⚠️  Chưa kiểm tra được: Graceful shutdown
```

Chi tiết đáng chú ý: image **160 MB**; rate limit **429 sau 5 request** (`RATE_LIMIT_PER_MINUTE=5`) và vẫn 429 sau khi restart agent (state trong Redis); budget ≈ 0 → **402** ngay request đầu; **17 dòng log JSON** hợp lệ; `docker stop` tắt êm **exit code 0 trong 1.2 s**.

Mục ⚠️ duy nhất là phần SIGTERM gửi trực tiếp vào process — Windows không gửi được SIGTERM nên script bỏ qua. Chạy `check_production_ready.py --skip-docker` trong container Linux (`python:3.11-slim`, `os.name = posix`) thì mục này đạt:

```text
     ✅ Khi chạy: SIGTERM lúc đang có request → request vẫn 200, process tự thoát — exit code 0
```

### Thiết kế

| Tiêu chí          | Cách làm                                                                                                                                                                                                          |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Config            | `app/config.py` đọc mọi giá trị từ env (`PORT`, `ENVIRONMENT`, `AGENT_API_KEY`, `REDIS_URL`, `RATE_LIMIT_PER_MINUTE`, `DAILY_BUDGET_USD`); không có secret mặc định — thiếu `AGENT_API_KEY` thì mọi `/ask` bị 401 |
| `/health`         | Liveness, luôn 200, không gọi Redis                                                                                                                                                                               |
| `/ready`          | 503 khi Redis không ping được (timeout 1 s) hoặc app đang tắt                                                                                                                                                     |
| Auth              | `APIKeyHeader("X-API-Key")`, so sánh bằng `hmac.compare_digest`; thiếu/sai → 401                                                                                                                                  |
| Rate limit        | Sliding window bằng Redis sorted set (`ZREMRANGEBYSCORE` → `ZCARD` → `ZADD` + `EXPIRE`) theo từng API key (key đã hash); 429 kèm `Retry-After`                                                                    |
| Cost guard        | `check_budget()` trước khi gọi LLM, `record_cost()` sau đó bằng `INCRBYFLOAT cost:daily:YYYY-MM-DD`; vượt `DAILY_BUDGET_USD` → 402                                                                                |
| Logging           | `JsonFormatter` — mỗi dòng log của app là một JSON object (`ts`, `lvl`, `event`, + field), có access log cho mọi request                                                                                          |
| Graceful shutdown | Dựa vào uvicorn: SIGTERM → ngừng nhận connection, chờ request đang chạy, chạy phần shutdown của `lifespan`, exit 0. Không tự đăng ký signal handler để không đè handler của uvicorn                               |
| Docker            | Multi-stage `python:3.11-slim`, user non-root `app`, `HEALTHCHECK` gọi `/health`, `CMD sh -c "exec uvicorn ... --port ${PORT:-8000}"` → uvicorn là PID 1                                                          |
| Compose           | `agent` (build `.`) + `redis:7-alpine` có healthcheck; `REDIS_URL=redis://redis:6379/0`, `depends_on: condition: service_healthy`                                                                                 |
| Deploy            | `railway.toml` (builder `DOCKERFILE`, `healthcheckPath = "/health"`) và `render.yaml` (web + Redis, `AGENT_API_KEY` dùng `generateValue`)                                                                         |

**Vì sao `/health` 200 nhưng `/ready` 503 khi Redis chết?** Restart agent không làm Redis sống lại — nếu liveness phụ thuộc Redis, platform sẽ restart agent liên tục vô ích. Đúng là giữ process sống (`/health` 200) và báo load balancer tạm ngừng gửi traffic (`/ready` 503) cho tới khi Redis hồi phục.

---

## AI log

| Phần   | Hỏi AI (Claude Code) gì                                                                                               | Nhận được gì                                                                                                                                                   | Em tự sửa / tự kiểm tra thế nào                                                                               |
| ------ | --------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| Part 1 | Giải thích "print thay vì logging", SIGTERM, health check; chạy develop/production và soạn câu trả lời                | Giải thích khái niệm, output curl thật, nháp bảng so sánh                                                                                                      | Đọc lại 2 file `app.py`, đối chiếu số dòng; tự chạy lại curl                                                  |
| Part 2 | Build 2 image, chạy compose stack, trả lời 2.1–2.4                                                                    | Số đo image (1.15 GB / 163 MB), sơ đồ service, cách đổi cổng Nginx sang 8088 khi 80/8080 bị chiếm                                                              | Kiểm tra lại bằng `docker images`; tự gọi `/health` qua Nginx                                                 |
| Part 4 | Chạy API key / JWT / rate limit, giải thích cost guard, viết `check_budget` bằng Redis                                | Output 401/403/200/429 thật, giải thích sliding window, code Redis                                                                                             | Tự chạy vòng lặp curl thấy 429; đọc `rate_limiter.py`, `cost_guard.py`                                        |
| Part 5 | Chạy stack 3 instance + `test_stateless.py`, test graceful shutdown                                                   | Output thật; gợi ý dùng `docker stop` để gửi SIGTERM thật trên Windows                                                                                         | Xem log container khi `docker stop`; đọc `lifespan` trong code                                                |
| Part 6 | Viết code cho mọi `TODO` trong `06-lab-complete/` và chạy `check_production_ready.py`                                 | Code `app/*.py`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml`; kết quả 11/12 (42/42 checks) trên Windows | Đọc từng file và giải thích được từng tiêu chí; chạy lại script chấm; TODO: chạy trong WSL để có `PASS 12/12` |
| Part 3 | Hướng dẫn deploy Render, so sánh `railway.toml`/`render.yaml`, tóm tắt pipeline Cloud Run                             | Các bước Blueprint, bảng so sánh, mô tả pipeline 4 bước                                                                                                        | Tự tạo Blueprint trên Render, tự chạy 4 lệnh test với key của mình                                            |
| Part 7 | Chạy load test, eval, sửa `KNOWLEDGE_BASE`, job CI, stack observability, thí nghiệm alert, viết `BENCHMARK_REPORT.md` | JSON/CSV thật, 2 tài liệu KB mới, `.github/workflows/eval.yml`, sửa lỗi `PYTHONUSERBASE` trong Dockerfile Part 7, số liệu alert/trace                          | Đối chiếu số trong báo cáo với file JSON/CSV; tự chụp Grafana/Jaeger/Prometheus                               |
