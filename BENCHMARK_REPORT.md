# Benchmark & Observability Report — Day 14

**Họ tên:** Bui Thu Phuong
**Ngày chạy:** 2026-11-26
**Môi trường:** Laptop Windows 11, Intel Core i7-10510U (4 nhân / 8 luồng), 8 GB RAM; Docker Desktop 27.5 (WSL2 backend, 8 CPU / 3.7 GB cho Docker). Phần develop chạy Python 3.13 trên Windows. RAM máy lúc chạy ~90 % (nhiều ứng dụng khác mở), nên số tuyệt đối thấp hơn máy chuyên dụng.

Số liệu lấy từ: `reports/*.json` (load test, eval), `benchmark-results/scale_*_stats.csv` (Locust), Prometheus API và Jaeger lúc chạy stack production.

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Mock LLM mất ~120–200 ms mỗi call, cộng retrieval + mạng thì p50 ~200 ms. Ngưỡng 500 ms (≈ 2.5× p50) đủ chỗ cho dao động bình thường nhưng bắt được khi tail latency bị kéo dài. Trùng với ngưỡng mặc định của `load_test.py` và alert `AgentHighLatencyP95`. |
| Error rate `/ask` | < 2 % | Mock có `MOCK_ERROR_RATE=1 %` lỗi LLM upstream ngẫu nhiên; 2 % là gấp đôi mức nền — vượt ngưỡng nghĩa là có sự cố thật chứ không phải nhiễu. |
| Accuracy trên golden dataset | ≥ 85 % | Ngưỡng của quality gate trong CI (`.github/workflows/eval.yml`). v2 đạt 91.3 % trước khi sửa và 100 % sau khi sửa; dưới 85 % là thấp hơn hẳn mức đã đạt được → chặn merge. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

300 request mỗi mức, `MOCK_SLOW_RATE=0.03` (mặc định). File: `reports/load_v2_c{1,10,50,100}.json`.

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 3.92 | 206.6 | 237.9 | 1720.5 | 1.67 % | ✅ PASS |
| 10 | 34.13 | 203.3 | 476.5 | 1720.0 | 0.33 % | ✅ PASS |
| 50 | 91.93 | 208.1 | 576.2 | 1732.9 | 0.33 % | ❌ FAIL (p95) |
| 100 | 40.48 | 877.3 | 5083.6 | 5531.9 | 0.33 % | ❌ FAIL (p95) |

**Nhận xét:** RPS gần như tuyến tính từ 1 → 10 (3.9 → 34.1, ×8.7) và còn tăng tới 50 (91.9), vì mỗi request chủ yếu là *chờ* LLM (I/O-bound, `async`) nên một process xử lý được nhiều request song song. Nhưng p95 ở c=50 đã vượt SLO (576 ms) do hàng đợi bắt đầu hình thành. Tới c=100 hệ thống **quá tải**: RPS **giảm** còn 40.5, p50 tăng gấp 4 (877 ms), p95 lên 5 s — một process Python + máy đang thiếu RAM không đẩy nhanh hơn được, request chỉ xếp hàng lâu hơn. Điểm "gãy" nằm giữa 50 và 100 concurrent; muốn phục vụ nhiều hơn phải scale ngang (xem mục 5), không phải tăng concurrency.

p99 ≈ 1720 ms ở cả c=1 và c=10 dù p95 thấp: đó là ~3 % request bị mock làm chậm (`MOCK_SLOW_RATE=0.03`, ~1.5 s), đúng bằng phần đuôi mà p99 bắt được còn p95 thì không.

### 2.2 Tail latency

`--requests 300 --concurrency 20`, khởi động lại v2 cho từng giá trị. File: `reports/load_v2_slow_{0,0.03,0.1}.json`.

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 221.0 | 469.4 | 501.4 |
| 0.03 (mặc định) | 257.0 | 496.2 | 1687.3 |
| 0.1 | 406.7 | 1711.7 | 1742.6 |

**Nhận xét:** Từ 0 → 0.03, **avg chỉ tăng 16 %** (221 → 257 ms) và p95 gần như không đổi, nhưng **p99 tăng 3.4 lần** (501 → 1687 ms): 3 % request chậm nằm hết ở phần đuôi trên 95 %, nên chỉ p99 thấy. Lên 0.1 thì 10 % request chậm đã vượt qua mốc 95 % → p95 cũng nhảy lên 1712 ms (×3.6), trong khi avg tăng chưa tới 2 lần.

Average bị "pha loãng" bởi phần lớn request nhanh: nó cho cảm giác hệ thống chỉ chậm hơn một chút, trong khi cứ 10–30 người dùng thì có một người chờ gần 2 giây. SLO phải đặt theo **percentile (p95/p99)** vì nó mô tả trải nghiệm của nhóm người dùng tệ nhất — đúng thứ người dùng phàn nàn — và nhạy với sự cố tail latency hơn hẳn average.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

Golden dataset 23 câu. File: `reports/eval_v1.json`, `reports/eval_v2.json`, `reports/eval_v2_fixed.json`.

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3 % (1/23) | 91.3 % (21/23) | 100 % (23/23) |
| Avg tokens / câu | 56.9 | 108.8 | 114.5 |
| Tổng cost (USD) | 0.000401 | 0.000758 | 0.000798 |
| Cost / câu đúng (USD) | 0.00040095 | 0.00003607 | 0.00003468 |
| Quality gate | ❌ FAIL (gate 80 %) | ✅ PASS (gate 80 %, 0 regression so với v1) | ✅ PASS (gate 100 %, 0 regression so với v2) |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` — "JWT khác gì API key trong xác thực?" | `token`, `hết hạn`, `chữ ký` | Thêm tài liệu kích hoạt bởi `jwt` / `api key` vào `KNOWLEDGE_BASE`: API key là chuỗi bí mật cố định, không hết hạn; JWT là token có chữ ký số, chứa user/role và thời điểm hết hạn, server chỉ cần verify chữ ký. |
| `scaling-03` — "Kubernetes HPA scale dựa trên những chỉ số nào?" | `cpu`, `memory`, `custom metrics` | Thêm tài liệu kích hoạt bởi `hpa` / `kubernetes` / `autoscal`: HPA tăng giảm số pod theo CPU, memory hoặc custom metrics (RPS, độ dài hàng đợi). |

Nguyên nhân: retrieval là keyword match, cả hai câu không chứa từ khoá nào của tài liệu sẵn có → không retrieve được gì → mock trả câu chung chung. Sửa ở `develop/utils/mock_llm.py` và chép sang `production/utils/mock_llm.py`; khởi động lại v2 rồi chạy `run_eval.py --min-accuracy 1.0 --baseline reports/eval_v2.json` → **100 %, 2 câu cải thiện, 0 regression**.

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

- v2 thêm bước retrieval nên prompt dài gấp ~2 lần (56.9 → 108.8 tokens/câu), **tổng cost tăng 89 %** và p95 tăng ~42 ms (196 → 238 ms, theo so sánh baseline của `run_eval.py`).
- Đổi lại accuracy tăng từ 4.3 % lên 91.3 %. Nhìn "cost / câu" thì v2 đắt hơn, nhưng **cost / câu đúng rẻ hơn 11 lần** ($0.000401 → $0.000036): v1 tốn tiền cho 22 câu trả lời vô dụng. Đây là lý do so sánh hai phiên bản phải dùng cost / câu đúng chứ không dùng cost / câu.
- Sửa KB tăng thêm ~5 % token nhưng cost / câu đúng còn giảm tiếp, vì thêm 2 câu đúng.

**Job CI (Exercise 7.3):** `.github/workflows/eval.yml` — khởi động agent v2 (`MOCK_ERROR_RATE=0`), chạy `run_eval.py --min-accuracy 0.85`. `run_eval.py` trả exit code 1 khi accuracy dưới ngưỡng hoặc có regression → step fail → job fail; bật *Require status checks to pass* cho `main` thì PR không merge được.

---

## 4. Observability stack (production)

Stack: `docker compose -p k5-day14-observability up -d --build` — agent (1–3 instance) + Nginx + Prometheus + Grafana + Jaeger + Locust. Unit test alert rules: `promtool test rules /p/alert_rules_test.yml` → **SUCCESS**.

> Ghi chú: Dockerfile của `production/` có sẵn bị lỗi `ModuleNotFoundError: No module named 'uvicorn'` — user `agent` có HOME là `/app` (`useradd -d /app`) nên Python tìm package ở `/app/.local`, trong khi package được copy vào `/home/agent/.local`. Em sửa bằng một dòng `ENV PYTHONUSERBASE=/home/agent/.local`.

Số liệu đọc từ Prometheus khi có tải Locust 30 user, 2 instance phục vụ (1 instance đang bị pause), `MOCK_ERROR_RATE=0.2`:

| Câu hỏi 7.4 | Trả lời |
|---|---|
| p95 và avg? | p95 ≈ **671 ms**, avg ≈ **258 ms**. Khoảng cách ~2.6× cho thấy phân bố lệch đuôi dài: đa số request nhanh, một phần nhỏ (request bị mock làm chậm) rất chậm — avg che mất điều đó. |
| Nginx có chia đều traffic? | Có: 8.58 vs 8.90 req/s giữa 2 instance đang sống (chênh ~4 %), round-robin. |
| Vì sao input tokens/s > output tokens/s? | 929 vs 487 tokens/s. Agent v2 nhét tài liệu retrieve được vào prompt, nên input = câu hỏi + context, dài gần gấp đôi câu trả lời. |
| `curl http://localhost:8080/metrics`? | **404**. Nginx không proxy `/metrics` ra ngoài; Prometheus scrape trực tiếp từng container trong network nội bộ (`dns_sd_configs`). Metric nội bộ (version, model, traffic, cost) không nên công khai cho Internet. |

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals) — [screenshots/grafana-dashboard.png](screenshots/grafana-dashboard.png)
- [x] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian) — [screenshots/jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger (có event `exception`) — [screenshots/jaeger-error-trace.png](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing** — [screenshots/prometheus-alert-firing.png](screenshots/prometheus-alert-firing.png)

### 4.2 Thí nghiệm "phá hệ thống"

Locust chạy nền 30 user, 3 instance. Thời gian đo bằng cách poll `GET /api/v1/alerts` của Prometheus mỗi 5–10 s.

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` (21:17:59) | `AgentHighErrorRate` | **117 s** từ lúc sửa `.env` + `up -d` (gồm 55 s chờ 3 container khởi động lại và healthy); **~62 s** từ lúc agent mới nhận traffic — khớp `for: 1m` | Error rate (đỏ, ~20.6 %); trace lỗi trong Jaeger |
| B | `MOCK_SLOW_RATE=0.3` | Chưa làm | — | — |
| C | `LLM_MODEL=mock-llm-large` | Chưa làm | — | — |
| D | `docker pause k5-day14-observability-agent-3` (21:20:07) | `AgentInstanceDown` | **43 s** (pending sau ~13 s khi scrape fail, firing sau `for: 30s`) | Instances up: 3 → 2 (`up{instance="172.21.0.9:8000"} = 0`) |
| E | `AGENT_VERSION=v1` | Chưa làm (theo đề: không alert nào firing) | — | — |

Thêm: `LLMCostBurnRateHigh` đã firing ngay từ đầu thí nghiệm A dù vẫn dùng `mock-llm-small`. Nguyên nhân là đợt Locust 100 user chạy trước đó (mục 5) đẩy chi phí trong cửa sổ `rate(...[5m])` lên trên $2/giờ; khi tải giảm xuống 30 user, burn rate đo được còn ~$1.56/giờ, dưới ngưỡng. Alert phản ánh đúng *tốc độ tiêu tiền*, không phụ thuộc model nào gây ra.

Ở thí nghiệm D, panel Error rate của agent **không** tăng thêm dù 1/3 instance không trả lời: request gửi tới instance bị pause bị Nginx timeout (504) trước khi agent kịp xử lý, nên metric của agent không bao giờ đếm chúng. Cần giám sát thêm ở tầng Nginx hoặc synthetic check từ bên ngoài.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

v1 vẫn trả 200 nhanh và rẻ hơn — mọi metric hạ tầng (latency, error rate, up) đều xanh, chỉ *nội dung* sai. Cách phát hiện:

1. **Eval trước khi deploy:** quality gate trong CI chạy golden dataset — v1 chỉ đạt 4.3 % nên bị chặn ngay từ PR.
2. **Eval liên tục trên production:** định kỳ (vd mỗi 15 phút) gửi một mẫu câu golden vào endpoint thật, xuất accuracy thành metric `agent_eval_accuracy` và đặt alert khi < 85 %.
3. **Metric hành vi / proxy chất lượng:** retrieval hit ratio, tokens/s, độ dài câu trả lời, phân bố `agent_info{version}` — đổi đột ngột so với baseline là dấu hiệu (với v1 thì retrieval hit ratio rơi về 0).
4. **Phản hồi người dùng:** tỉ lệ thumbs-down / hỏi lại, và LLM-as-judge chấm một phần trăm câu trả lời thật.

### 4.3 Debug bằng trace

Trace chậm nhất trong 500 trace gần nhất (Jaeger, service `observable-agent`):

- `trace_id`: `4fe69ca73ad2a74a269d3341898c25d9`
- Tổng thời gian: 2400.7 ms (`POST /ask`, HTTP 200)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (**1796.8 ms, 75 %**, 72 input / 40 output tokens) nằm trong `agent.run` (1897.3 ms, 79 %); `agent.retrieve_context` chỉ 99.8 ms (4 %). Phần còn lại (~500 ms) là thời gian chờ trước/sau `agent.run` trong `POST /ask` — request phải xếp hàng khi instance đang bận.
- Kết luận: nút thắt là LLM call (request rơi vào nhóm "slow" của mock), không phải retrieval hay code của agent.
- Dòng log tương ứng (`docker compose -p k5-day14-observability logs agent | grep 4fe69ca73ad2a74a269d3341898c25d9`):

```json
{"ts": "2026-11-26T14:21:47.286438+00:00", "level": "INFO", "service": "observable-agent", "instance": "c1fae111239d", "event": "llm_call", "trace_id": "4fe69ca73ad2a74a269d3341898c25d9", "span_id": "c6a375683588126b", "request_id": "2396a618cca4", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 72, "output_tokens": 40, "cost_usd": 3.5e-05, "llm_ms": 1645.3}
{"ts": "2026-11-26T14:21:47.299426+00:00", "level": "INFO", "service": "observable-agent", "instance": "c1fae111239d", "event": "http_request", "trace_id": "4fe69ca73ad2a74a269d3341898c25d9", "span_id": "c6a375683588126b", "request_id": "2396a618cca4", "method": "POST", "route": "/ask", "status": 200, "ms": 2307.9}
```

Trace lỗi (trong thí nghiệm A):

- `trace_id`: `ca15e2778dfa0709b9d2cb0e8da831e6` — `POST /ask` 108.2 ms, HTTP 503
- Span `chat mock-llm-small` (81.9 ms) có status `ERROR` và event `exception`: `utils.mock_llm.LLMError: Upstream LLM error: 503 Service Unavailable (mock)`; lỗi lan lên `agent.run` và `POST /ask`.

```json
{"ts": "2026-11-26T14:22:07.488242+00:00", "level": "INFO", "service": "observable-agent", "instance": "7ca9c88f9278", "event": "llm_error", "trace_id": "ca15e2778dfa0709b9d2cb0e8da831e6", "span_id": "3853e2ee8118a7e8", "request_id": "d0f9e2e275c6", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
{"ts": "2026-11-26T14:22:07.489496+00:00", "level": "INFO", "service": "observable-agent", "instance": "7ca9c88f9278", "event": "http_request", "trace_id": "ca15e2778dfa0709b9d2cb0e8da831e6", "span_id": "3853e2ee8118a7e8", "request_id": "d0f9e2e275c6", "method": "POST", "route": "/ask", "status": 503, "ms": 104.8}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

`-u 100 -r 10 -t 2m`, qua Nginx. File: `benchmark-results/scale_1_stats.csv`, `benchmark-results/scale_3_stats.csv` (dòng `Aggregated`).

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 34.73 | 230 | 7500 | 16000 | 163 / 4082 (4.0 %) — 129 × 504, 34 × 503 |
| 3 | 54.32 | 210 | 2300 | 4300 | 75 / 6475 (1.2 %) — gần như toàn bộ là 503 (lỗi LLM mô phỏng), vài 502 |

> Lần chạy `scale_1` đầu tiên bị loại: `docker compose run locust` tự khởi động lại các service phụ thuộc theo `replicas: 2` mặc định, tạo thêm một agent mới đang khởi động → hàng nghìn lỗi 502. Em chạy lại với `--no-deps` để đúng 1 instance; số trong bảng là của lần chạy lại.

**Giải thích kết quả:** Scale 1 → 3 instance cải thiện rõ: **RPS +56 %** (34.7 → 54.3), **p95 giảm 3.3 lần** (7.5 s → 2.3 s), p99 giảm 3.7 lần, và lỗi 504 (Nginx chờ quá timeout) biến mất. Với 1 instance, 100 user dồn vào một process → hàng đợi dài → đuôi latency và timeout; 3 instance chia tải nên hàng đợi ngắn lại.

Nhưng không tuyến tính (3× instance chỉ cho 1.56× RPS) và p50 gần như không đổi (~210–230 ms): p50 được quyết định bởi **thời gian gọi LLM** (~120–200 ms mỗi call), thứ mà thêm instance không làm nhanh hơn — panel LLM latency vẫn như cũ. Phần còn lại bị giới hạn bởi chính máy test: 3 agent + Locust + Grafana/Prometheus/Jaeger tranh nhau 4 nhân CPU và RAM đã ~90 %. Locust cũng giới hạn RPS vì mỗi user nghỉ 0.5–2 s giữa các request (`wait_time`). Lỗi 503 còn lại là lỗi LLM mô phỏng (`MOCK_ERROR_RATE=0.01`), không giảm khi scale vì nó nằm ở upstream.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. **Average nói dối, percentile thì không.** Thêm 3 % request chậm làm avg tăng 16 % nhưng p99 tăng 3.4 lần; SLO và alert phải đặt theo p95/p99.
  2. **Hạ tầng xanh không có nghĩa là agent đúng.** Agent v1 nhanh, rẻ, 0 lỗi nhưng chỉ đúng 4.3 %; với AI agent phải có eval (golden dataset + quality gate) song song với metric hạ tầng, và so sánh phiên bản theo cost / câu đúng.
  3. **Metric, trace, log phải nối được với nhau.** Từ alert error rate → mở Jaeger thấy span `chat` lỗi → grep log theo `trace_id` ra đúng request, instance, model, thời gian — debug trong vài phút thay vì đoán. Đồng thời mỗi tầng chỉ thấy những gì nó xử lý (504 của Nginx không có trong metric agent), nên cần giám sát nhiều tầng.
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?
  - `agent_eval_accuracy` từ eval định kỳ trên production + alert khi < 85 % (bắt sự cố kiểu thí nghiệm E).
  - Metric và alert ở tầng Nginx/load balancer: tỉ lệ 5xx (502/504) và upstream response time; cộng synthetic check từ bên ngoài gọi `/ask` mỗi phút.
  - Alert retrieval hit ratio giảm đột ngột và alert số token trung bình / request thay đổi > 50 % so với baseline.
  - Alert SLO theo **error budget burn rate** (multi-window, vd 1 h và 6 h) thay vì ngưỡng tức thời, để giảm báo động giả.
  - Alert ngân sách theo ngày (`DAILY_BUDGET_USD`) sắp cạn, và alert số request bị 429/402 tăng bất thường (dấu hiệu bị lạm dụng hoặc cấu hình limit sai).
