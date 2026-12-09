# T18 — Độ chính xác tìm kiếm chữ trên dữ liệu hiện tại (09–10/12/2026)

**Kết luận.** Trên 39 câu thuộc 6 danh mục, top-10 của web đang chạy:

| Đường tìm | P@5 | P@10 | NDCG@10* | MRR | Câu không có SP đúng trong top-10 |
|---|---|---|---|---|---|
| **Trang Find products** (`GET /api/search`) | 0,272 (0,15–0,41) | 0,223 (0,11–0,35) | 0,296 (0,17–0,43) | 0,385 (0,23–0,54) | **24/39** (23 câu trả 0 kết quả) |
| `POST /query` (FAISS + CatBoost + RRF CO₂) | 0,692 (0,57–0,81) | 0,626 (0,52–0,73) | 0,753 (0,65–0,85) | 0,774 (0,65–0,89) | 5/39 |

Trung bình theo câu, trong ngoặc là CI 95 % bootstrap (n = 2000, seed 42). Liên quan = nhãn ≥ 2 (như T2). \*NDCG@10 so với **bộ đã gán nhãn** (top-10 của hai đường gộp lại), không so với toàn bộ catalogue (mục 4).

Trang mà người dùng thực sự dùng để tìm (Find) yếu hơn nhiều so với `POST /query`, chủ yếu vì **trả 0 kết quả cho 23/39 câu** (mục 3).

## 1. Hệ thống được đo (chỉ đọc)

| | |
|---|---|
| Ghi top-10 | 09/12/2026 16:43 UTC (`*_top10.meta.json`) |
| Commit đang chạy | `52c83b4` (Merge PR #65, 09/12/2026 23:16 +0700), `git -C ~/smart/Smart_Product log -1` |
| Gateway | `http://127.0.0.1:8010` trên máy GPU (cùng gateway với https://desktop-vq1fsp1.tailc5c92f.ts.net) |
| `RANKER_MODE` (env container `smartproductfinder-ranking-system`) | `faiss` |
| Database | database đang chạy |

Trang Find products (`/search`, `frontend/src/pages/SearchResults.jsx`) gọi `GET /api/search?q=<q>&sort=relevance&page=1&page_size=24`, tức tìm từ khóa/danh mục của db-search, **không qua bộ xếp hạng CatBoost**. `POST /query?q=` chỉ được kệ sách CO₂ (`BookShelf.jsx`, `limit=12`) và WebMCP (`webmcp.js`) dùng. Đã đo cả hai đường, mỗi đường gọi đúng như front end:

| Nguồn | Lệnh gọi | Số dòng top-10 | Cặp (câu, tên, giá) khác nhau |
|---|---|---|---|
| `find` | `GET /api/search?q=…&sort=relevance&page=1&page_size=24` | 88 | 66 |
| `query` | `POST /query?q=…&limit=12`, body `{}`, lấy 10 đầu | 480 | 392 |
| cả hai (bỏ trùng) | | 568 | 443 |

Ở chế độ `faiss`, `POST /query` lấy **đúng `limit` ứng viên FAISS** (ở đây 12), xếp lại bằng CatBoost 7 đặc trưng rồi gộp CO₂ bằng RRF (`ranker.py::query_ranking_system`). Không phải 50 ứng viên như trong thí nghiệm T2. Xuất lại bằng `export_candidates.py --pool 12` trên database đang chạy cho đúng thứ tự top-10 của web ở 48/48 câu.

Trong 480 ô top-10 của `POST /query` có 88 ô là bản trùng (cùng câu, cùng tên, cùng giá với một ô khác, ví dụ "Màn hình LG" 2 lần, "iPad Air M4 11 inch 5G" 2 lần).

## 2. Bộ câu và nhãn

- 48 câu = 39 câu trong phạm vi (`evaluation/queries_6cat.txt`, bộ chính của T2) + 9 câu tìm phụ kiện / hàng ngoài 6 danh mục mà T2 đã bỏ (`evaluation/queries_out_of_scope.txt`). Đây là 48 câu có trong nhãn `t2-6cat` của T2. 9 câu ngoài phạm vi được tính riêng (mục 5).
- `evaluation/eval_queries.txt` (40 câu đồ gia dụng) không dùng: ngoài 6 danh mục (T8 hoãn), T2 cũng không dùng.
- Danh mục dự định của từng câu: `evaluation/t18_query_categories.tsv`, viết từ nội dung câu trước khi gán nhãn (điện thoại 11, laptop 10, máy tính bảng 7, tai nghe 5, đồng hồ 3, màn hình 3).
- Giám khảo giống T2: `gpt-5-2025-08-07` (OpenAI Responses API), reasoning effort `medium`, prompt `v2`, thang 0–3 trong `evaluation/llm_judge.py`. Sản phẩm được đọc qua `GET /product/<id>`, gửi cùng các trường như T2 (tên, sàn, giá, rating 0–1, số đánh giá, mô tả ≤ 600 ký tự). Mỗi (câu, tên, giá) gán một lần. **Không dùng lại nhãn cũ của T2** (database 14k sản phẩm cũ).
- Phân bố 443 nhãn: 0 = 149, 1 = 44, 2 = 169, 3 = 81.

## 3. Trang Find trả 0 kết quả cho 23/39 câu

| | Câu trong phạm vi trả 0 kết quả | trả < 10 kết quả | Câu ngoài phạm vi trả 0 |
|---|---|---|---|
| Trang Find | **23/39** | 33/39 | 9/9 |
| `POST /query` | 0/39 | 0/39 | 0/9 |

Câu trả 0 kết quả theo danh mục: điện thoại 9/11, laptop 5/10, máy tính bảng 4/7, đồng hồ 2/3, màn hình 2/3, tai nghe 1/5.

Nguyên nhân, đọc từ trường `understood` mà db-search trả về:

1. **Mọi từ còn lại phải có trong tên sản phẩm.** Ví dụ "apple watch series 10" được hiểu là danh mục smartwatches + hãng Apple + hai từ "series", "10" → 0 kết quả, trong khi bỏ "10" thì có 7 sản phẩm. Tương tự: "laptop rtx 4060" (bỏ "4060" → 17), "samsung galaxy tab s9" (bỏ "s9" → 30), "budget smartphone" (bỏ "budget" → 138).
2. **Từ tiếng Việt mô tả nhu cầu không bao giờ có trong tên:** "chính hãng", "đồ họa mỏng", "dung lượng lớn", "cũ thanh lý", "chụp ảnh quay phim", "pin trâu", "cấu hình cao", "trả góp", "bản quốc tế". Các câu này cũng không có gợi ý nới điều kiện nào.
3. **Hiểu sai danh mục:** "laptop màn hình oled" → monitors, "4k monitor for macbook" → laptops.

Trang hiện nút "nới điều kiện" (`relaxations`) cho 10/23 câu. Người dùng phải tự bấm nên không tính vào top-10.

## 4. Kết quả chi tiết (39 câu trong phạm vi)

File: `data/2026-12-09/t18/results.json`, `results_table.tex`. Cách tính:

- Top-10 như hệ thống trả, giữ cả bản trùng. Ít hơn 10 kết quả thì ô thiếu tính là không liên quan (câu 0 kết quả có mọi chỉ số = 0).
- NDCG@10: gain 2^nhãn − 1. Xếp hạng lý tưởng của mỗi câu = mọi sản phẩm đã gán nhãn của câu đó ở **cả hai** đường (mỗi bản trùng tính theo số lần xuất hiện nhiều nhất trong một danh sách). Vì chỉ gán nhãn top-10, NDCG không phạt việc bỏ sót sản phẩm đúng mà không đường nào trả về. P@k và MRR không phụ thuộc vào bộ lý tưởng.

### Theo danh mục

| Danh mục (số câu) | Find: P@10 | Find: NDCG@10 | Find: 0 kết quả | `/query`: P@10 | `/query`: NDCG@10 | `/query`: MRR | `/query`: không SP đúng |
|---|---|---|---|---|---|---|---|
| Điện thoại (11) | 0,027 (0,00–0,07) | 0,097 (0,00–0,25) | 9 | 0,709 (0,55–0,86) | 0,840 (0,73–0,93) | 0,821 | 0 |
| Laptop (10) | 0,420 (0,14–0,72) | 0,474 (0,20–0,77) | 5 | 0,480 (0,26–0,71) | 0,685 (0,49–0,86) | 0,667 | 2 |
| Máy tính bảng (7) | 0,300 (0,01–0,60) | 0,342 (0,06–0,68) | 4 | 0,557 (0,14–0,86) | 0,573 (0,15–0,86) | 0,571 | 3 |
| Tai nghe (5) | 0,260 (0,08–0,44) | 0,471 (0,21–0,68) | 1 | 0,700 (0,52–0,88) | 0,787 (0,70–0,88) | 1,000 | 0 |
| Đồng hồ (3) | 0,000 | 0,033 (0,00–0,10) | 2 | 0,700 (0,60–0,80) | 0,973 (0,96–1,00) | 1,000 | 0 |
| Màn hình (3) | 0,267 (0,00–0,80) | 0,299 (0,00–0,90) | 2 | 0,767 (0,40–1,00) | 0,807 (0,65–1,00) | 0,833 | 0 |

Đồng hồ và màn hình chỉ có 3 câu mỗi loại, CI rất rộng. P@5 và MRR của từng danh mục có trong `results.json`.

### Câu tệ nhất

**`POST /query`.** 5 câu không có sản phẩm đúng nào trong top-10: "máy tính xách tay giá rẻ", "máy tính bảng học sinh", "máy tính bảng cũ thanh lý", "máy tính bảng pin trâu", "macbook air m3 16gb". Bốn câu tiếng Việt đầu nhận cùng một nhóm sản phẩm "trung tính" (CLIP đọc tiếng Việt kém, như T2 đã thấy):

| "máy tính bảng cũ thanh lý" (P@10 = 0) | nhãn | "macbook air m3 16gb" (P@10 = 0) | nhãn |
|---|---|---|---|
| 1. Vòng đeo tay thông minh Mi Band 11 viền nhôm | 0 | 1. iPad Air 13 M4 WiFi 128GB | 0 |
| 2. Đồng hồ định vị trẻ em Zobo S6 | 0 | 2. Máy tính bảng iPad Air M4 13 inch WiFi 128GB | 0 |
| 3. Màn hình Viewsonic (2,19 tr) | 0 | 3. Máy tính bảng iPad Air M4 11 inch 5G 128GB | 0 |
| 4. Màn hình ViewSonic (4,19 tr) | 0 | 4. (trùng dòng 3) | 0 |
| 5. Đồng hồ thông minh trẻ em Masstel Smart Hero Neo | 0 | 5. (trùng dòng 2) | 0 |
| 6. Đồng hồ thông minh trẻ em Tammi Watch Kid Max | 0 | 6. iPad Air 13 M3 5G 128GB | 0 |
| 7. Màn hình LG (5,99 tr) | 0 | 7. Laptop MacBook Pro 16 inch M5 Pro 24GB/1TB | 1 |
| 8. Đồng hồ thông minh trẻ em Zobo S6 | 0 | 8. (trùng dòng 7) | 1 |
| 9. Màn hình LG (4,99 tr) | 0 | 9. Laptop MacBook Pro 14 inch M5 Max 36GB/2TB | 1 |
| 10. Màn Hình Di động Cảm ứng VSP | 0 | 10. (trùng dòng 9) | 1 |

"máy tính xách tay giá rẻ" nhận gần như cùng danh sách (Zobo S6, Mi Band 11, KZ EDX Lite, Viewsonic, LG…; một nhãn 1). "điện thoại xiaomi dưới 5 triệu" (P@10 = 0,5): 5 điện thoại Xiaomi đúng loại nhưng không có máy nào dưới 5 triệu (nhãn 2), xen 4 ô iPhone 15 / 16e (nhãn 0) và một tai nghe Xiaomi.

**Trang Find.** 23 câu 0 kết quả (mục 3). "đồng hồ thông minh theo dõi giấc ngủ" trả đúng 1 sản phẩm: Garmin Index Sleep Monitor (thiết bị đeo theo dõi giấc ngủ, không phải đồng hồ, nhãn 1). "tai nghe chống ồn sony" trả 2 sản phẩm, cả hai nhãn 3.

Toàn bộ top-10 kèm nhãn từng câu: `results.json` (`per_query`) + `*_top10.jsonl` + `labels.jsonl`.

## 5. 9 câu ngoài phạm vi (phụ kiện)

Trang Find trả 0 kết quả cho cả 9 câu, đúng vì catalogue không bán các mặt hàng này. `POST /query` luôn trả 10 sản phẩm, không sản phẩm nào đạt nhãn ≥ 2 (P@10 = 0, MRR = 0; NDCG@10 0,171 chỉ đến từ vài nhãn 1).

## 6. Huấn luyện lại mô hình xếp hạng (không gọi API thêm)

**Dữ liệu:**
- Đặc trưng xuất **chỉ đọc** từ database đang chạy, chạy `evaluation/export_candidates.py --pool 12` trong một container dùng một lần từ image `ranking-system` đang chạy, gắn volume FAISS chỉ đọc. Không ghi gì vào database.
- Lấy 39 câu trong phạm vi, chỉ giữ các cặp đã gán nhãn (top-10), bỏ bản trùng theo (câu, tên, giá) → **327 dòng**.

**Cách train và đánh giá:**
- Đặc trưng: bộ hybrid (7 đặc trưng sản phẩm + 4 đặc trưng khớp truy vấn).
- `evaluation/train_ranker.py`: CatBoostRanker YetiRank, 500 vòng, lr 0,05, depth 6, seed 42. GroupKFold 5 fold theo câu.
- Trên cùng fold, chấm thêm mô hình hybrid hiện có và các thứ tự cố định.
- NDCG@10 ở bảng này chỉ tính trong các dòng đã gán nhãn của từng câu, tức chỉ đo **thứ tự lại trong top-10**. Vì thế không so trực tiếp được với mục 4.

| Thứ tự / mô hình | NDCG@10 (trung bình fold ± std) | p (hoán vị cặp theo câu, so với mô hình mới) | Mới hơn / thua / bằng (câu) |
|---|---|---|---|
| **Mô hình mới** `models/catboost_ranker_hybrid_t18.txt` | **0,851 ± 0,065** | — | — |
| Mô hình hybrid hiện có `catboost_ranker_hybrid.txt` (11 đặc trưng) | 0,842 ± 0,074 | 0,79 | 10 / 18 / 11 |
| Thứ tự web đang trả (CatBoost 7 đặc trưng + RRF CO₂) | 0,826 ± 0,093 | 0,44 | 9 / 17 / 13 |
| CatBoost 7 đặc trưng, chưa gộp CO₂ | 0,830 ± 0,093 | 0,52 | 10 / 16 / 13 |
| FAISS thuần (cosine) | 0,792 ± 0,050 | 0,047 | 16 / 13 / 10 |

Theo từng fold, mô hình mới so với mô hình hybrid hiện có: 0,808/0,760 · 0,957/0,934 · 0,766/0,763 · 0,881/0,831 · 0,841/0,920.

Đọc kết quả:
- **Mô hình mới không tốt hơn có ý nghĩa** so với mô hình hybrid hiện có (p = 0,79) hay thứ tự web đang trả (p = 0,44). Mô hình mới thua ở nhiều câu hơn thắng: chênh lệch trung bình đến từ vài câu thắng lớn.
- Mô hình mới chỉ hơn FAISS thuần ở mức biên (p = 0,047).
- 5 câu không có sản phẩm đúng nào cho NDCG = 0 với mọi thứ tự.
- Mô hình hybrid hiện có đã được train trên chính 39 câu này (ứng viên của database cũ), nên so sánh nghiêng về nó.
- **Giới hạn chính:** bộ ứng viên chỉ là top-10 web đang trả (T2 dùng 50), nên mô hình chỉ học cách sắp lại trong 10 sản phẩm đó. Mô hình không sửa được các câu mà tầng lấy ứng viên (FAISS 12) đã lấy sai.
- Train lại hai lần cho cùng số ở mọi fold. File mô hình chỉ khác nhau ở mã GUID ngẫu nhiên CatBoost ghi trong metadata; cây giống hệt.

**Chưa bật ở đâu cả.** `ranker.py` chỉ nạp `catboost_ranker_model.txt` (chế độ `faiss`) và `HYBRID_MODEL_PATH` (mặc định `catboost_ranker_hybrid.txt`, chế độ `hybrid`). Mô hình mới cần 11 đặc trưng nên không thay được mô hình 7 đặc trưng của chế độ `faiss` nếu không sửa code. Muốn dùng phải đặt `RANKER_MODE=hybrid` + `HYBRID_MODEL_PATH=models/catboost_ranker_hybrid_t18.txt`, nhưng chế độ hybrid lấy ứng viên khác (FAISS + từ khóa, 50 sản phẩm), không phải bộ ứng viên mô hình được train. Cần đo lại trước khi bật, sau khi hết thời gian đóng băng, và do người dùng quyết định. Kết quả trên không cho thấy lợi ích rõ ràng nên không khuyến nghị bật. **Trang Find không dùng bộ xếp hạng này**, nên mô hình nào cũng không đổi kết quả trang Find.

File: `data/2026-12-09/t18/train/` (`candidates.jsonl`, `train_cv.json` có NDCG từng câu, `train.log`), `query_candidates_pool12.jsonl`.

## 7. Chi phí API thực tế

| | |
|---|---|
| Model | `gpt-5-2025-08-07`, effort medium (443/443 dòng) |
| Số lần gọi | 443 (0 lỗi, không chạm mức chặn, không lỗi quota) |
| Token vào / đã cache / ra (gồm suy luận) | 173.981 / 0 / 141.808 (108.096 token suy luận) |
| Giá (truy cập 09/12/2026) | $1,25 / 1M vào, $0,125 / 1M vào đã cache, $10 / 1M ra — https://developers.openai.com/api/docs/models/gpt-5 (trang ghi `gpt-5` là *Deprecated*) |
| **Tổng** | **$1,636** (ước tính trước khi chạy $1,82; mức chặn cứng $2,50) |

Huấn luyện lại không gọi API. File: `cost_log.jsonl`, `estimate_*.json`.

Chặn chi phí trong code (`llm_judge.CostCap`, `t18_eval label`):
- Không bắt đầu nếu đã tiêu + ước tính > mức chặn.
- Trước mỗi lần gọi giữ chỗ $0,0175 (lần gọi đắt nhất của T2), sau lần gọi trừ theo token thật. Lần gọi lỗi tính như đã tiêu.
- Lỗi 429 / quota thì dừng ngay. Client tạo với `max_retries=0`.
- Khóa API chỉ nạp vào biến môi trường của tiến trình.

## 8. Giới hạn

- Nhãn liên quan (0–3) do mô hình GPT-5 gán theo hướng dẫn trong `llm_judge.py`, chưa được người kiểm tra.
- 39 câu là mẫu nhỏ: CI rộng, nhất là theo danh mục (3 câu cho đồng hồ, màn hình).
- Chỉ gán nhãn top-10: NDCG@10 so với bộ đã gán nhãn, không đo được sản phẩm đúng mà không đường nào trả về.
- Đo trên dữ liệu và commit tại thời điểm ghi (09/12/2026 16:43 UTC). Dữ liệu đổi (crawl, xóa trùng) thì phải đo lại.

## 9. LaTeX

```latex
\begin{table}[htbp]
\caption{Text search, top-10 of the deployed system (39 in-scope queries, GPT-5 labels, 95\% bootstrap CI)}
\centering
\begin{tabular}{lcccc}
\toprule
\textbf{System} & \textbf{P@5} & \textbf{P@10} & \textbf{NDCG@10} & \textbf{MRR} \\
\midrule
POST /query (FAISS + CatBoost + CO$_2$ RRF) & 0.692 (0.57--0.81) & 0.626 (0.52--0.73) & 0.753 (0.65--0.85) & 0.774 (0.65--0.89) \\
Find page (GET /api/search) & 0.272 (0.15--0.41) & 0.223 (0.11--0.35) & 0.296 (0.17--0.43) & 0.385 (0.23--0.54) \\
\bottomrule
\end{tabular}
\end{table}
```

## 10. Lệnh chạy lại

```
cd backend/services/ranking_system
O=~/smart_latest/docs/research/data/2026-12-09/t18; T2=~/smart/Smart_Product/docs/research/data/2026-12-05
Q="--queries evaluation/queries_6cat.txt --queries evaluation/queries_out_of_scope.txt"
# 1. top-10 web đang chạy (chỉ đọc, stdlib)
python3 -m evaluation.fetch_topk --source find  $Q --out $O/find_top10.jsonl
python3 -m evaluation.fetch_topk --source query $Q --out $O/query_top10.jsonl
# 2. nhãn (trả phí, có chặn) rồi tính điểm — container dùng một lần có pydantic + openai
python -m evaluation.t18_eval label --topk $O/query_top10.jsonl --topk $O/find_top10.jsonl --out $O \
    --usage-ref $T2/hybrid/labels.jsonl --paid --cap-usd 2.50 --env-file ~/smart_latest/.env
python -m evaluation.t18_eval score --topk $O/query_top10.jsonl --topk $O/find_top10.jsonl --out $O
# 3. đặc trưng (container dùng một lần từ image ranking-system, mạng smart_product_default, volume FAISS chỉ đọc)
python -m evaluation.export_candidates --queries <48 câu> --pool 12 --out $O/query_candidates_pool12.jsonl
#    giữ 39 câu trong phạm vi → $O/train/candidates.jsonl; train (cần scikit-learn, db-search trên PYTHONPATH)
python -m evaluation.train_ranker --out $O/train --labels $O/labels.jsonl --features base7+query \
    --rank-key catboost_rrf --old models/catboost_ranker_hybrid.txt \
    --baseline catboost_rrf --baseline catboost --baseline faiss --skip-human-check \
    --save $O/train/catboost_ranker_hybrid_t18.txt
```

Nhãn đã có trong `labels.jsonl` thì bước 2 không gọi API (chỉ gán cặp còn thiếu).
