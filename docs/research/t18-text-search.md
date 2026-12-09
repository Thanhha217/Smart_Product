# T18 — Độ chính xác tìm kiếm chữ trên dữ liệu hiện tại (09/12/2026)

**Trạng thái: CHƯA XONG — dừng trước khi gọi API trả phí.** Đã ghi lại top-10 của hệ thống đang chạy cho 48 câu và viết xong code gán nhãn / tính điểm có chặn chi phí cứng. Ước tính chi phí gán nhãn top-10 của `POST /query` là **$1,61**, vượt mức chặn **$1,10** (khóa OpenAI có hạn mức $2/tháng dùng chung với chatbot đang chạy) → theo quy định, **chưa gọi lần nào, chưa có số P@k / NDCG / MRR**. Cần người dùng chọn một phương án ở mục "Cần quyết định".

Số duy nhất đo được mà không cần nhãn: **trang Find products trả 0 kết quả cho 23/39 câu trong phạm vi** (mục 3).

## 1. Hệ thống được đo (chỉ đọc)

| | |
|---|---|
| Ngày, giờ ghi top-10 | 09/12/2026, 16:43 UTC (`*_top10.meta.json`) |
| Commit đang chạy | `52c83b4` (Merge PR #65 feature/image-search, 09/12/2026 23:16 +0700), `git -C ~/smart/Smart_Product log -1` |
| Gateway | `http://127.0.0.1:8010` trên máy GPU (cùng gateway với https://desktop-vq1fsp1.tailc5c92f.ts.net) |
| `RANKER_MODE` (env container `smartproductfinder-ranking-system`) | `faiss` → FAISS + CatBoost 7 đặc trưng + RRF CO₂ |
| Database | database đang chạy (796 sản phẩm theo TASKS T20, 08/12/2026) |

**Lưu ý quan trọng — trang Find products không gọi `POST /query`.** Trong commit đang chạy, trang `/search` (`frontend/src/pages/SearchResults.jsx`) gọi `GET /api/search?q=<q>&sort=relevance&page=1&page_size=24` (tìm từ khóa/danh mục của db-search). `POST /query?q=` (FAISS + CatBoost + RRF) chỉ dùng cho kệ sách CO₂ (`BookShelf.jsx`, `limit=12`) và WebMCP (`webmcp.js`). Vì vậy đã ghi top-10 của **cả hai** đường:

| Nguồn | Lệnh gọi (như front end) | Số dòng top-10 | Cặp (câu, tên, giá) khác nhau |
|---|---|---|---|
| `find` — trang Find products | `GET /api/search?q=…&sort=relevance&page=1&page_size=24` | 88 | 66 |
| `query` — FAISS + CatBoost + RRF | `POST /query?q=…&limit=12`, body `{}` | 480 | 392 |
| cả hai | | 568 | 443 |

Mỗi sản phẩm được đọc một lần qua `GET /product/<id>` để giám khảo nhận cùng các trường như T2 (tên, sàn, giá, rating 0–1, số đánh giá, mô tả ≤ 600 ký tự; không gửi danh mục vì ứng viên T2 không có trường này).

## 2. Bộ câu

48 câu = 39 câu trong phạm vi 6 danh mục (`evaluation/queries_6cat.txt`, bộ câu chính của T2) + 9 câu tìm phụ kiện/hàng ngoài 6 danh mục mà T2 đã bỏ (`evaluation/queries_out_of_scope.txt`, lấy từ `query_list.txt`). Đây đúng là 48 câu có trong nhãn `t2-6cat/labels.jsonl`. 9 câu ngoài phạm vi được tính riêng.

`evaluation/eval_queries.txt` (40 câu, toàn đồ gia dụng) **không dùng**: không thuộc 6 danh mục đang bán (T8 hoãn), T2 cũng không dùng; thêm vào sẽ thêm 400 cặp, vượt ngân sách.

Danh mục dự định của mỗi câu (để báo theo danh mục) ghi trong `evaluation/t18_query_categories.tsv`, viết từ nội dung câu trước khi gán nhãn: điện thoại 11, laptop 10, máy tính bảng 7, tai nghe 5, đồng hồ 3, màn hình 3.

## 3. Đo được không cần nhãn: số câu không có kết quả

| | Câu trong phạm vi trả 0 kết quả | trả < 10 kết quả | Câu ngoài phạm vi trả 0 |
|---|---|---|---|
| Trang Find (`GET /api/search`) | **23/39** | 33/39 | 9/9 |
| `POST /query` | 0/39 | 0/39 | 0/9 |

Theo danh mục (Find, câu trả 0 kết quả): laptop 5/10, điện thoại 9/11, máy tính bảng 4/7, tai nghe 1/5, đồng hồ 2/3, màn hình 2/3.

Câu trả 0 kết quả thì P@5 = P@10 = NDCG@10 = MRR = 0 dù nhãn thế nào, nên với trang Find **ít nhất 23/39 câu không có sản phẩm đúng nào trong top-10**. Nguyên nhân thấy trong `understood` của db-search: mọi từ còn lại của câu phải khớp tên sản phẩm (ví dụ "apple watch series 10" → danh mục smartwatches + hãng Apple + từ "series", "10" → 0; gợi ý bỏ "10" cho 7 sản phẩm), từ tiếng Việt không dấu như "chinh hang", "do hoa", "pin trau" không có trong tên, và vài câu bị hiểu sai danh mục ("laptop màn hình oled" → monitors; "4k monitor for macbook" → laptops). Trang hiện nút "nới điều kiện" (`relaxations`) cho 10/23 câu; người dùng phải tự bấm, nên không tính vào top-10.

Với `POST /query` mọi câu đều có 10 kết quả, nhưng chưa có nhãn nên chưa biết bao nhiêu kết quả đúng.

## 4. Chi phí ước tính (chưa gọi lần nào)

Giám khảo giống T2: OpenAI `gpt-5-2025-08-07`, Responses API, reasoning effort `medium`, prompt `v2` và thang 0–3 trong `evaluation/llm_judge.py`; ngưỡng liên quan = nhãn ≥ 2 (`metrics.py`).

Giá (truy cập 09/12/2026, không đổi so với 05/12/2026): $1,25 / 1M token vào, $0,125 / 1M token vào đã cache, $10 / 1M token ra (gồm token suy luận) — https://developers.openai.com/api/docs/models/gpt-5 (trang ghi `gpt-5` và snapshot `gpt-5-2025-08-07` là *Deprecated*).

Chi phí một lần gọi lấy từ token thật của 1.348 lần gọi GPT-5 trong T2 (`data/2026-12-05/hybrid/labels.jsonl`, tập này chứa cả nhãn t2 và t2-6cat): trung bình $0,00411, p95 $0,00794, lớn nhất $0,0175.

| Phương án | Cặp cần gán | Ước tính (trung bình) | Ước tính (p95) | Trong mức $1,10? |
|---|---|---|---|---|
| `POST /query`, 48 câu (phương án đã giao) | 392 | **$1,61** | $3,11 | **Không** |
| `POST /query`, chỉ 39 câu trong phạm vi | 327 | $1,34 | — | Không |
| Trang Find, 48 câu | 66 | $0,27 | $0,52 | Có |
| Cả hai | 443 | $1,82 | $3,52 | Không |

File: `data/2026-12-09/t18/estimate_{query,find,both}.json`. Số lần gọi thực tế: **0**, chi phí thực tế: **$0**.

## 5. Cần quyết định (người dùng)

1. Đo đường nào: trang Find (đúng là trang người dùng thấy, $0,27) hay `POST /query` (đúng như giao, $1,61) hay cả hai.
2. Nếu đo `POST /query`: cần nâng mức chặn (hoặc chờ hạn mức tháng sau / dùng khóa khác). Không được đổi effort hay model để rẻ hơn mà vẫn gọi là "giống T2".
3. Huấn luyện lại mô hình xếp hạng trên nhãn mới (yêu cầu sau của người dùng) **chưa làm được** vì chưa có nhãn. Ngoài ra `train_ranker.py` cần 7 đặc trưng CatBoost của từng ứng viên (`features`, tính trong container ranking-system từ FAISS + database), mà danh sách top-10 lấy qua gateway không có; phải chạy `export_candidates.py` / `export_hybrid.py` trong một container ranking-system đọc database (chỉ đọc) rồi ghép với nhãn theo khóa (câu, tên, giá). Bộ ứng viên chỉ là top-10 (T2 dùng 50) nên mô hình mới chỉ sắp lại trong 10 sản phẩm đó.

## 6. Chặn chi phí trong code

- `t18_eval label` tính ước tính trước; nếu đã tiêu + ước tính > `--cap-usd` (mặc định 1,10) thì dừng, **không gọi**.
- Trước mỗi lần gọi giữ chỗ $0,0175 (lần gọi đắt nhất của T2); lần gọi bị từ chối nếu đã tiêu + đang chạy + giữ chỗ > mức chặn. Sau khi gọi, thay chỗ giữ bằng chi phí tính từ token thật (gồm token suy luận); lần gọi lỗi giữ nguyên chỗ giữ như đã tiêu (có thể đã bị tính tiền).
- Lỗi 429 / quota / usage limit → dừng ngay, không gọi thêm; client OpenAI tạo với `max_retries=0`. Nhãn đã gán được giữ trong `labels.jsonl`; chạy lại chỉ gán phần thiếu và tính cả số đã tiêu trước đó vào mức chặn.
- Khóa đọc từ `--env-file` vào biến môi trường của tiến trình, không in, không ghi file.
- Mỗi lần chạy ghi `cost_log.jsonl` (số lần gọi, token vào / cache / ra / suy luận, $).

## 7. Cách tính điểm (khi có nhãn)

- Top-10 như hệ thống trả (giữ cả bản trùng như người dùng thấy); thiếu chỗ (ít hơn 10 kết quả) tính là không liên quan.
- P@5, P@10 (nhãn ≥ 2), NDCG@10 (nhãn 0–3, gain 2^rel − 1), MRR (nhãn ≥ 2); trung bình theo câu; CI 95 % bootstrap n = 2000, seed 42 (`metrics.bootstrap_ci`).
- Xếp hạng lý tưởng của NDCG mỗi câu = mọi sản phẩm đã gán nhãn của câu đó ở mọi nguồn được tính cùng lúc (mỗi cặp một lần). Vì chỉ gán top-10, NDCG chỉ so với những gì các nguồn đã trả, không phải với toàn bộ catalogue.
- Báo riêng: 39 câu trong phạm vi, theo 6 danh mục, 9 câu ngoài phạm vi; số câu không có kết quả đúng nào; các câu tệ nhất.
- Giới hạn: nhãn liên quan (0–3) do mô hình GPT-5 gán theo hướng dẫn trong `llm_judge.py`, chưa được người kiểm tra.

## 8. Lệnh chạy lại

```
cd backend/services/ranking_system
O=~/smart_latest/docs/research/data/2026-12-09/t18
# 1. top-10 của hệ thống đang chạy (chỉ đọc, chạy trên máy chủ, stdlib)
python3 -m evaluation.fetch_topk --source find  --queries evaluation/queries_6cat.txt --queries evaluation/queries_out_of_scope.txt --out $O/find_top10.jsonl
python3 -m evaluation.fetch_topk --source query --queries evaluation/queries_6cat.txt --queries evaluation/queries_out_of_scope.txt --out $O/query_top10.jsonl
# 2-4. trong container (cần pydantic + openai): ước tính → gán nhãn (trả phí, có chặn) → tính điểm
python -m evaluation.t18_eval estimate --topk $O/query_top10.jsonl --out $O --usage-ref <T2>/hybrid/labels.jsonl
python -m evaluation.t18_eval label    --topk $O/query_top10.jsonl --out $O --usage-ref <T2>/hybrid/labels.jsonl --paid --cap-usd 1.10 --env-file ~/smart_latest/.env
python -m evaluation.t18_eval score    --topk $O/query_top10.jsonl --out $O
```

`<T2>` = `~/smart/Smart_Product/docs/research/data/2026-12-05`. Thêm `--topk $O/find_top10.jsonl` để tính cả trang Find. `score` ghi `results.json` và `results_table.tex`.
