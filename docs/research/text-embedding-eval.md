# Đánh giá offline các embedding chữ có sẵn cho tầng lấy ứng viên (10/12/2026)

Chỉ đánh giá, không bật gì trên dịch vụ. **Không gọi API trả phí nào** (không OpenAI, không giám khảo LLM). Không đụng web thật. Chạy trên CPU, không dùng GPU.

## 0. Kết luận ngắn (cập nhật sau khi chấm thêm nhãn, 10/12/2026)

1. **Đã chấm thêm 328/365 cặp mới của S2 (bge-m3) và S3 (bge-m3 + bge-reranker-v2-m3)** theo đúng cách T18 (mục 10). Chi phí thật: **$1,472**. Script dừng ở trần cứng $1,50 nên còn **37 cặp chưa chấm**. judged@10 giờ là S2 0,928, S3 0,913.
2. **S3 tốt hơn `/query` hiện tại ngay cả ở cận dưới** (37 cặp chưa chấm tính là không liên quan):
   - NDCG@10: 0,755 so với 0,616, chênh +0,139 (CI +0,01…+0,27, p = 0,047);
   - P@10: 0,761 so với 0,626, chênh +0,136 (CI −0,00…+0,27, p = 0,070);
   - MRR: 0,855 so với 0,774, p = 0,27.
3. **S2 một mình chưa khác biệt có ý nghĩa ở cận dưới:** P@10 0,733 (p = 0,13), NDCG@10 0,698 (p = 0,21).
4. **Bốn câu tiếng Việt thất bại được sửa:** "máy tính xách tay giá rẻ", "máy tính bảng học sinh", "máy tính bảng cũ thanh lý", "máy tính bảng pin trâu".
   - Ở S3, mỗi câu có 8–10/10 sản phẩm liên quan. `/query` có 0/10.
   - "macbook air m3 16gb" vẫn 0 vì catalogue không có MacBook Air.
   - S2/S3 có 2 câu mới bị 0: "samsung s24 ultra trả góp" (trả máy tính bảng Samsung) và "4k monitor for macbook".
5. **Khuyến nghị:** S3 là ứng viên thay tầng lấy ứng viên chữ. Trước khi bật cần:
   - chấm nốt 37 cặp (≈ $0,17);
   - đo độ trễ trên GPU (reranker trên CPU ≈ 6,7 s/câu);
   - thử ghép với CatBoost/RRF CO₂;
   - giải quyết lỗi câu điện thoại Samsung.

   Bật hay không, và lúc nào, là quyết định của người dùng, sau khi hết đóng băng.

Các mục 4–6 là kết quả **trước khi chấm**, giữ lại để đối chiếu.

## 1. Dữ liệu và hệ thống

| | |
|---|---|
| Sản phẩm | 796 sản phẩm, database **staging** (`staging-database`, project `carbonsense-staging`), đọc trong một giao dịch `READ ONLY` bằng `evaluation/text_embedding_products.sql`. sha256 của `products.jsonl` là `796336025e2696b5…` |
| Khớp với dữ liệu T18 | Cả 480 ô top-10 `/query`, 2.400 ô top-50 FAISS và 443 nhãn của T18 đều có cùng id, tên và giá trong staging (kiểm tra 10/12/2026) |
| Câu truy vấn | 39 câu trong phạm vi, `evaluation/queries_6cat.txt` (như T18) |
| Nhãn | 443 nhãn T18 (`gpt-5-2025-08-07`, prompt v2, thang 0–3), liên quan = nhãn ≥ 2. **Không thêm nhãn mới** |
| Danh mục dự định | `evaluation/t18_query_categories.tsv` (viết trước khi gán nhãn, nhánh T18), ánh xạ sang `category.name` trong database |

| Hệ thống | Mô tả |
|---|---|
| S0_query_deployed | Top-10 `/query` đã ghi trong T18 (FAISS 12 → CatBoost → RRF CO₂) |
| S0_clip_faiss50 | Top-50 FAISS (CLIP ViT-B-32 phần chữ) đã ghi trong T18 (`query_candidates_pool50_unused.jsonl`), theo thứ tự FAISS. Đây là tầng lấy ứng viên hiện tại |
| S2_bge_m3 | BAAI/bge-m3, dense, mẫu tài liệu `full` |
| S2_bge_m3_name | Như S2 nhưng mẫu `name` (chỉ tên). Thử nghiệm phụ về mẫu tài liệu |
| S2b_vietnamese_embedding | AITeamVN/Vietnamese_Embedding, mẫu `full` |
| S2c_qwen3_embedding | Qwen/Qwen3-Embedding-0.6B, mẫu `full`, câu truy vấn có prompt `query` của model |
| S3_bge_m3_rerank | BAAI/bge-reranker-v2-m3 xếp lại top-50 của S2 |

S2–S3 chỉ là **tầng lấy ứng viên (+ reranker)**. Chưa qua CatBoost và RRF CO₂ như S0_query_deployed. Vì vậy so với S0_clip_faiss50 mới là so cùng tầng.

**Kiểm tra lại S0.**
- `text_embed_run.py clip` mã hóa câu bằng OpenCLIP ViT-B-32 `laion2b_s34b_b79k` (như clip-provider) rồi tìm trong bản sao chỉ đọc của `products.faiss` staging (sha256 `6d684ed4…`, 796 vector).
- Kết quả cho **cùng tập 50 sản phẩm** với bản T18 ở 39/39 câu. Mọi khác biệt thứ tự chỉ nằm giữa các sản phẩm có điểm bằng nhau tuyệt đối (bản trùng).
- Mọi chỉ số giống hệt S0_clip_faiss50, nên bảng chỉ giữ S0_clip_faiss50.
- Chấm lại top-10 `/query` bằng code mới với bộ lý tưởng của T18 cho đúng P@10 0,626, NDCG@10 0,753, MRR 0,774. Trùng số trong báo cáo T18 (`sanity_t18_query_with_t18_pool` trong `results.json`).

## 2. Mẫu tài liệu (cố định trước khi xem kết quả)

Code: `evaluation/text_embedding_eval.py::build_document`.
- **`full`:** gồm các dòng sau.
  - tên sản phẩm;
  - `display_name` nếu khác tên;
  - `Danh mục: <category.name> (<tên tiếng Việt>)`. Tên tiếng Việt lấy theo 6 danh mục crawl của dự án: Laptop, Màn hình, Máy tính bảng, Điện thoại, Đồng hồ, Tai nghe;
  - `Giá: <final_price> đồng`;
  - tối đa 10 thông số, theo thứ tự cố định của `KEY_SPECS` (CPU, RAM, ổ cứng, card, màn hình, tần số quét, pin, hệ điều hành…). Lấy giá trị đầu tiên của mỗi khóa, cắt 80 ký tự. Trường trống thì bỏ.
- **`name`:** chỉ tên sản phẩm.
- Không dùng mô tả (`description`), vì là văn bản quảng cáo của sàn và dài.

## 3. Cách tính (không cần nhãn mới)

- **judged@10:** tỷ lệ ô top-10 đã có nhãn T18. Khóa nhãn là (câu, tên, giá), như `llm_judge.py`. Giá được đưa về số thực để `4990000` và `4990000.0` cho cùng khóa.
- **Cận dưới (lb_):** ô chưa có nhãn tính là không liên quan.
- **Condensed (cond_):**
  - bỏ mọi sản phẩm chưa có nhãn khỏi danh sách top-50 của hệ thống, rồi tính trên 10 sản phẩm có nhãn đầu tiên (Sakai 2007, *Alternatives to Bpref*, SIGIR '07, https://doi.org/10.1145/1277741.1277756, truy cập 10/12/2026);
  - Sakai cho thấy cách này có xu hướng **ưu ái** hệ thống mới;
  - với S0_query_deployed chỉ có top-10 nên condensed = cận dưới.
- **NDCG@10:** gain 2^nhãn − 1. Bộ lý tưởng chung cho mọi hệ thống gồm mọi sản phẩm đã có nhãn xuất hiện trong top-10 của bất kỳ danh sách nào (hai đường T18 + mọi hệ thống). Mỗi bản trùng tính theo số lần xuất hiện nhiều nhất trong một danh sách (quy tắc T18).
- **Độ đúng danh mục @10:** tỷ lệ ô top-10 có `category.name` đúng danh mục dự định của câu. Ô trống tính là sai.
- **budget@10:** tỷ lệ ô top-10 có giá ≤ mức giá câu nêu. Mức giá đọc bằng regex `dưới N triệu` từ chính câu. Chỉ 2 câu có số: "điện thoại xiaomi dưới 5 triệu", "tai nghe bluetooth nhét tai dưới 1 triệu". Các ràng buộc thông số ("16gb", "144Hz", "rtx 4060") **không đo** vì cần luật viết tay cho từng câu.
- **Thống kê:**
  - CI 95 % bootstrap theo câu, 2.000 lần lấy mẫu, seed 42 (`metrics.bootstrap_ci`);
  - so cặp với S0: chênh trung bình, CI bootstrap của chênh, kiểm định hoán vị cặp 10.000 lần, seed 42 (`metrics.paired_randomization_test`).

## 4. Kết quả (39 câu)

Nguồn: `docs/research/data/2026-12-10/text-embedding-eval/score_run1/results.json` và `results.md` (không commit). Số trong ngoặc là CI 95 %.

| Hệ thống | judged@10 | LB P@10 | LB NDCG@10 | LB MRR | Cond P@10 | Cond NDCG@10 | Cond MRR | Đúng danh mục @10 | Câu 0 SP đúng đã biết |
|---|---|---|---|---|---|---|---|---|---|
| S0_query_deployed | 1,000 | 0,626 (0,52–0,73) | 0,753 (0,65–0,85) | 0,774 (0,65–0,89) | 0,626 (0,52–0,73) | 0,753 (0,65–0,85) | 0,774 (0,65–0,89) | 0,739 (0,63–0,84) | 5 |
| S0_clip_faiss50 | 0,859 (0,84–0,88) | 0,544 (0,45–0,64) | 0,635 (0,54–0,73) | 0,656 (0,53–0,78) | 0,626 (0,52–0,73) | 0,717 (0,62–0,81) | 0,689 (0,57–0,81) | 0,728 (0,62–0,83) | 5 |
| S2_bge_m3 | 0,349 (0,25–0,45) | 0,292 (0,20–0,38) | 0,345 (0,24–0,45) | 0,382 (0,26–0,51) | 0,497 (0,38–0,62) | 0,643 (0,53–0,76) | 0,747 (0,62–0,86) | 0,859 (0,78–0,93) | 14 |
| S2_bge_m3_name | 0,295 (0,20–0,39) | 0,264 (0,17–0,37) | 0,300 (0,20–0,41) | 0,345 (0,22–0,48) | 0,482 (0,37–0,59) | 0,637 (0,52–0,74) | 0,808 (0,68–0,91) | 0,841 (0,76–0,91) | 17 |
| S2b_vietnamese_embedding | 0,341 (0,25–0,44) | 0,285 (0,19–0,38) | 0,352 (0,25–0,46) | 0,456 (0,32–0,60) | 0,477 (0,37–0,59) | 0,639 (0,53–0,75) | 0,782 (0,65–0,90) | 0,839 (0,75–0,92) | 15 |
| S2c_qwen3_embedding | 0,331 (0,24–0,43) | 0,274 (0,18–0,37) | 0,353 (0,25–0,47) | 0,456 (0,32–0,60) | 0,497 (0,38–0,61) | 0,668 (0,56–0,77) | 0,773 (0,65–0,89) | 0,869 (0,78–0,94) | 14 |
| S3_bge_m3_rerank | 0,359 (0,26–0,46) | 0,308 (0,21–0,41) | 0,402 (0,29–0,52) | 0,505 (0,35–0,66) | 0,495 (0,38–0,61) | 0,661 (0,54–0,78) | 0,786 (0,65–0,90) | **0,905 (0,83–0,96)** | 15 |

"Câu 0 SP đúng đã biết" của S2–S3 cao chủ yếu vì top-10 chưa được chấm, không có nghĩa là có 14–15 câu sai.

**So cặp với S0_query_deployed** (chênh, CI 95 %, p hoán vị). Đầy đủ mọi cặp trong `results.md`.

| Hệ thống | LB NDCG@10 | Cond P@10 | Cond NDCG@10 | Cond MRR | Đúng danh mục @10 |
|---|---|---|---|---|---|
| S2_bge_m3 | −0,408 (−0,53…−0,29), p 0,0001 | −0,128 (−0,23…−0,03), p 0,015 | −0,110 (−0,21…−0,01), p 0,040 | −0,027, p 0,62 | +0,120 (−0,01…+0,24), p 0,083 |
| S2b_vietnamese_embedding | −0,401, p 0,0001 | −0,149, p 0,004 | −0,114, p 0,049 | +0,008, p 0,91 | +0,100 (−0,02…+0,21), p 0,129 |
| S2c_qwen3_embedding | −0,400, p 0,0001 | −0,128, p 0,009 | −0,086, p 0,085 | −0,002, p 0,97 | +0,131 (+0,01…+0,25), p 0,051 |
| S3_bge_m3_rerank | −0,351, p 0,0002 | −0,131, p 0,013 | −0,092, p 0,104 | +0,011, p 0,86 | **+0,167 (+0,05…+0,29), p 0,012** |

So với S0_clip_faiss50 (cùng tầng lấy ứng viên), đúng danh mục @10:
- S3: +0,177 (+0,06…+0,31), p 0,009;
- S2c: +0,141, p 0,041;
- S2: +0,131, p 0,057;
- S2b: +0,110, p 0,083.

**Đúng danh mục theo loại câu:**

| Hệ thống | Laptop (10) | Điện thoại (11) | Máy tính bảng (7) | Tai nghe (5) | Đồng hồ (3) | Màn hình (3) |
|---|---|---|---|---|---|---|
| S0_query_deployed | 0,62 | 0,85 | 0,57 | 0,88 | 0,77 | 0,87 |
| S2_bge_m3 | 0,83 | 0,75 | 0,94 | 1,00 | 1,00 | 0,80 |
| S2c_qwen3_embedding | 0,79 | 0,78 | 1,00 | 1,00 | 1,00 | 0,80 |
| S3_bge_m3_rerank | 0,85 | 0,85 | 1,00 | 1,00 | 1,00 | 0,80 |

Embedding mới lợi nhất ở laptop và máy tính bảng. Ở điện thoại, các embedding một mình kém hơn S0, ví dụ:
- "samsung s24 ultra trả góp" → bge-m3 trả máy tính bảng Samsung;
- "điện thoại samsung chính hãng" → đồng hồ Samsung.

Reranker kéo điện thoại về ngang S0.

**Ràng buộc giá:**

| | "tai nghe … dưới 1 triệu": giá đạt / đạt cả giá lẫn danh mục | "điện thoại xiaomi dưới 5 triệu": giá đạt / đạt cả hai |
|---|---|---|
| S0_query_deployed | 0,8 / 0,8 | 0,1 / 0,0 |
| S2_bge_m3 | 0,6 / 0,6 | 0,0 / 0,0 |
| S3_bge_m3_rerank | 0,6 / 0,6 | 0,2 / 0,2 |

Catalogue staging có 2 điện thoại Xiaomi dưới 5 triệu và 71 tai nghe dưới 1 triệu. Không mô hình ngữ nghĩa nào xử lý tốt ràng buộc số: cần lọc giá có cấu trúc.

## 5. Năm câu `/query` thất bại trong T18

Ô bảng: số sản phẩm đúng danh mục trong top-10 · trong top-50 · hạng của sản phẩm đúng danh mục đầu tiên.

| Câu | S0_query_deployed | S0_clip_faiss50 | S2_bge_m3 | S2b | S2c (Qwen3) | S3 (bge-m3 + reranker) |
|---|---|---|---|---|---|---|
| máy tính xách tay giá rẻ | 0/10 · 0 · – | 0/10 · 1 · #50 | 10/10 · 41 · #1 | 10/10 · 45 · #1 | **0/10 · 0 · –** | 8/10 · 41 · #1 |
| máy tính bảng học sinh | 0/10 · 0 · – | 0/10 · 0 · – | 9/10 · 45 · #1 | 9/10 · 35 · #1 | 10/10 · 50 · #1 | 10/10 · 45 · #1 |
| máy tính bảng cũ thanh lý | 0/10 · 0 · – | 0/10 · 1 · #49 | 10/10 · 46 · #1 | 4/10 · 22 · #1 | 10/10 · 50 · #1 | 10/10 · 46 · #1 |
| máy tính bảng pin trâu | 0/10 · 0 · – | 0/10 · 2 · #42 | 7/10 · 35 · #1 | 5/10 · 28 · #1 | 10/10 · 50 · #1 | 10/10 · 35 · #1 |
| macbook air m3 16gb | 4/10 · 4 · #7 | 6/10 · 12 · #1 | 4/10 · 20 · #1 | 4/10 · 24 · #1 | 4/10 · 14 · #1 | 6/10 · 20 · #1 |

- Sản phẩm đã có nhãn ≥ 2 chỉ xuất hiện ở một câu: "máy tính bảng học sinh", hạng 13 ở S2 và hạng 5 ở S3. Các sản phẩm đúng loại khác **chưa được chấm**.
- Qwen3-Embedding hiểu "máy tính xách tay" thành máy tính bảng: top-10 toàn Lenovo Idea Tab.
- **"macbook air m3 16gb":** truy vấn staging `name ILIKE '%macbook air%'` trả 0 dòng. Catalogue không có sản phẩm nào đúng, nên mọi hệ thống chỉ có thể trả MacBook Pro hoặc iPad Air.
- **"máy tính bảng cũ thanh lý":** không có máy tính bảng nào có "cũ", "thanh lý", "refurb" hay "like new" trong tên. Trình crawl đã lọc hàng cũ, nên câu này có thể không có sản phẩm đúng hoàn toàn.

## 6. Số cặp cần chấm thêm (chưa chấm, chưa gọi API)

Đếm cặp (câu, tên, giá) khác nhau trong top-10 mà chưa có nhãn T18. Danh sách từng cặp: `pairs_to_label_<hệ thống>.jsonl`. Chi phí ước tính = số cặp × $0,00369 (T18: $1,636 cho 443 nhãn GPT-5). Đây là phép tính, không phải số đo.

| Phạm vi | Cặp mới | Chi phí ước tính |
|---|---|---|
| S0_clip_faiss50 | 52 | $0,19 |
| S2_bge_m3 | 225 | $0,83 |
| S2_bge_m3_name | 245 | $0,90 |
| S2b_vietnamese_embedding | 233 | $0,86 |
| S2c_qwen3_embedding | 222 | $0,82 |
| S3_bge_m3_rerank | 221 | $0,82 |
| **S2 + S3 (đề xuất)** | **365** | **$1,35** |
| S2 + S2b + S2c + S3 | 579 | $2,14 |
| Mọi hệ thống mới, kể cả S2_bge_m3_name | 685 | $2,53 |
| Toàn bộ top-50 của S2 (mọi reranker trên pool này sẽ được chấm đủ) | 1.483 | $5,48 |

Lệnh đếm hai dòng cuối: đoạn Python ngắn gọi `text_embedding_eval.pairs_to_label(..., k=50)` trên `run1/`, chạy 10/12/2026. Nên dùng cùng giám khảo và prompt v2 như T18 (`gpt-5-2025-08-07` đã được ghi là *Deprecated*, xem khảo sát). Nếu phải đổi giám khảo thì phải chấm lại toàn bộ.

## 7. Tái lập

- Container dùng một lần: image `carbonsense-textemb-eval:local` (`sha256:e4a8aefd…`), dựng từ `carbonsense-staging-clip-provider` + `transformers 4.57.6`, `sentence-transformers 5.7.0`, `faiss-cpu`.
- Môi trường: `torch 2.15.0+cpu`, Python 3.12.16, **CPU, float32**, 8 luồng, `torch.use_deterministic_algorithms(True)`, seed 42.
- Mạng và dữ liệu: `HF_HUB_OFFLINE=1`, cache `/home/gigabyte/hf_cache_carbonsense` gắn chỉ đọc.
- Tìm kiếm: cosine chính xác, hòa điểm thì xếp theo id sản phẩm nhỏ hơn.

| Mô hình | Link (truy cập 10/12/2026) | Commit HF | max_length | Prompt câu | Thời gian mã hóa 796 tài liệu (CPU) |
|---|---|---|---|---|---|
| OpenCLIP ViT-B-32 `laion2b_s34b_b79k` | https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K | lấy từ cache clip-provider staging | 77 | – | (chỉ mã hóa câu) |
| BAAI/bge-m3 | https://huggingface.co/BAAI/bge-m3 | `5617a9f61b028005a4858fdac845db406aefb181` | 512 | – | 87 s |
| AITeamVN/Vietnamese_Embedding | https://huggingface.co/AITeamVN/Vietnamese_Embedding | `dea33aa1ab339f38d66ae0a40e6c40e0a9249568` | 512 | – | 84 s |
| Qwen/Qwen3-Embedding-0.6B | https://huggingface.co/Qwen/Qwen3-Embedding-0.6B | `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` | 512 | `Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:` (prompt `query` của model) | 205 s |
| BAAI/bge-reranker-v2-m3 | https://huggingface.co/BAAI/bge-reranker-v2-m3 | `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` | 512 | – | 261 s cho 39 × 50 cặp (≈ 6,7 s/câu trên CPU) |

- **Chạy hai lần:** `run1/` và `run2/` cho cả 7 file run, rồi chạy chấm điểm hai lần (`score_run1/`, `score_run2/`). `cmp` cho kết quả **giống hệt từng byte** ở mọi file run và ở `results.json`.
- **Trọng số:**
  - Trọng số bge-m3 được sao từ cache HF sẵn có trên máy (`~/.cache/huggingface`), đúng commit trên, sha256 khớp hash LFS.
  - Ba mô hình còn lại tải bằng HTTP range song song, rồi kiểm sha256 với hash LFS trên Hub. Cả ba khớp.
  - **Lưu ý:** việc tải song song này đã làm nghẽn đường mạng dùng chung với web thật. Lần sau phải tải một kết nối, giới hạn khoảng 400 KB/s, không chạy song song với việc khác.
- **Lệnh** (chạy từ `backend/services/ranking_system`, thư mục dữ liệu gắn vào `/data`):

```
docker exec -i staging-database psql -U postgres -d smart_product_finder -At -v ON_ERROR_STOP=1 \
  < evaluation/text_embedding_products.sql | grep '^{' > products.jsonl
python -m evaluation.text_embed_run clip   --system S0_clip_recomputed --faiss products.faiss --products products.jsonl --out run_S0_clip_recomputed.jsonl
python -m evaluation.text_embed_run embed  --system S2_bge_m3 --model BAAI/bge-m3 --revision 5617a9f6… --template full --products products.jsonl --out run_S2_bge_m3.jsonl
python -m evaluation.text_embed_run embed  --system S2c_qwen3_embedding --model Qwen/Qwen3-Embedding-0.6B --revision 97b0c614… --query-prompt-name query ...
python -m evaluation.text_embed_run rerank --system S3_bge_m3_rerank --model BAAI/bge-reranker-v2-m3 --revision 953dc6f6… --base run_S2_bge_m3.jsonl ...
python -m evaluation.text_embedding_eval --products products.jsonl --t18 <t18 dir> --run S2_bge_m3=run_S2_bge_m3.jsonl ... --out score_run1
```

## 8. Giới hạn và việc chưa làm

- **Không có nhãn mới**, nên chưa có P@10, NDCG@10 thật cho S2–S3 (mục 0, 6).
- **Độ trễ:** mới có thời gian chạy trên CPU (bảng mục 7). Chưa đo trên GPU vì GPU dùng chung. Reranker trên CPU (≈ 6,7 s/câu cho 50 ứng viên, 8 luồng) là quá chậm cho web. Nếu bật thì phải đo p50/p95 trên GPU.
- **Không thử:**
  - phần sparse/ColBERT của bge-m3;
  - Qwen3-Reranker-0.6B (cần mã riêng đọc logit yes/no);
  - kết hợp với CatBoost/RRF CO₂.
- **Mẫu tài liệu:** mới thử 2 mẫu (`full`, `name`) cho bge-m3. `full` hơn `name` một chút ở judged@10 và đúng danh mục, nhưng nằm trong CI.
- Chỉ đo 2 câu có ràng buộc giá. Ràng buộc thông số không đo (mục 3).
- Không kiểm tra 9 câu ngoài phạm vi.

## 9. Code và test

- Code:
  - `evaluation/text_embed_run.py`: chạy mô hình offline và ghi file run kèm `.meta.json`;
  - `evaluation/text_embedding_eval.py`: chỉ số không cần nhãn, so cặp, đếm cặp cần chấm, xuất `results.md`;
  - `evaluation/text_embedding_products.sql`: xuất catalogue chỉ đọc.
- Test: `test_text_embedding_eval.py`, 28 test, dữ liệu giả nhỏ, không cần mạng hay mô hình. Kiểm tra judged@10, cận dưới, condensed, bộ lý tưởng, đúng danh mục, đọc mức giá, budget, đếm cặp, so cặp, mẫu tài liệu, top-n hòa điểm, khóa giá int/float, bảng markdown, dòng gửi giám khảo và gộp nhãn.
- `evaluation/text_embedding_judge_rows.py` + `text_embedding_judge_details.sql`: dựng dòng cho giám khảo T18 từ danh sách cặp chưa chấm, gộp file nhãn (mục 10).
- Nhánh có merge `origin/feature/t18-text-search-eval`, để dùng `llm_judge.py` (khóa nhãn prompt v2) và `t18_query_categories.tsv`.

## 10. Kết quả sau khi chấm thêm nhãn

**Giám khảo:**
- Giống hệt T18: `evaluation/llm_judge.py`, prompt `v2`, `gpt-5-2025-08-07` (OpenAI Responses API), reasoning effort `medium`, thang 0–3.
- Giám khảo nhận đúng các trường như T18: tên, sàn, giá, rating, số đánh giá, mô tả ≤ 600 ký tự. Các trường lấy từ staging (`evaluation/text_embedding_judge_details.sql`) và giống từng ký tự với 480 dòng T18 đã ghi.
- Nhãn đến từ cùng giám khảo tự động như T18 và chưa được người kiểm tra.

**Lệnh** (container dùng một lần từ image `carbonsense-staging-assistant`, có gói `openai`; khóa chỉ đọc vào biến môi trường qua `--env-file`, không in, không ghi file):

```
python -m evaluation.text_embedding_judge_rows --pairs pairs_to_label_S2_bge_m3.jsonl --pairs pairs_to_label_S3_bge_m3_rerank.jsonl \
    --details judge_details.jsonl --out judge/new_pairs_top10.jsonl          # 365 cặp
python -m evaluation.t18_eval label --topk judge/new_pairs_top10.jsonl --out judge --usage-ref <t18>/labels.jsonl \
    --paid --cap-usd 1.50 --env-file <.env>
python -m evaluation.text_embedding_judge_rows merge --labels <t18>/labels.jsonl --labels judge/labels.jsonl --out judge/labels_merged.jsonl
python -m evaluation.text_embedding_eval ... --labels judge/labels_merged.jsonl --run S2_bge_m3=... --run S3_bge_m3_rerank=... --out score_labelled_run1
```

**Chi phí** (`judge/label_run.log`, `judge/cost_log.jsonl`, chạy 10/12/2026 08:42–08:53 UTC):
- 328 lần gọi, 0 lỗi.
- Token tính tiền: input 133.712 (cached 0), output 130.512, trong đó reasoning 104.896.
- **$1,472** theo giá trong `llm_judge.PRICE_PER_TOKEN` (giá gpt-5 như báo cáo T18), trung bình $0,00449/cặp.
- Ước tính trước khi chạy là $0,00369/cặp theo T18, tức $1,35. Thực tế cao hơn do model suy luận nhiều hơn, nên chạm trần $1,50 và dừng (`CapReached`) khi còn 37 cặp.
- Danh sách cặp còn thiếu: `score_labelled_run1/pairs_to_label_S2_bge_m3.jsonl` (22) và `..._S3_bge_m3_rerank.jsonl` (27). Hợp lại là 37 cặp, ≈ $0,17.
- Phân bố 328 nhãn mới: 0 = 42, 1 = 27, 2 = 181, 3 = 78.

**File:**
- Nhãn gộp: `judge/labels_merged.jsonl`, 771 nhãn = 443 T18 + 328 mới.
- File nhãn T18 gốc không bị sửa (sha256 `9803b15b…`).

**Cách tính:**
- Bộ lý tưởng NDCG dựng lại từ hợp toàn bộ nhãn: mọi sản phẩm có nhãn trong top-10 của bất kỳ danh sách nào.
- **S0 được chấm lại theo bộ lý tưởng mới**, nên NDCG@10 của `/query` giảm từ 0,753 xuống 0,616. P@10 và MRR không phụ thuộc bộ lý tưởng nên không đổi.
- Chấm hai lần (`score_labelled_run1/`, `score_labelled_run2/`), `cmp` cho kết quả giống hệt.

| Hệ thống | judged@10 | P@10 (cận dưới) | NDCG@10 (cận dưới) | MRR (cận dưới) | P@10 condensed | NDCG@10 condensed | Đúng danh mục @10 | Câu 0 SP liên quan |
|---|---|---|---|---|---|---|---|---|
| S0 `/query` hiện tại | 1,000 | 0,626 (0,52–0,73) | 0,616 (0,52–0,71) | 0,774 (0,65–0,89) | 0,626 | 0,616 | 0,739 (0,63–0,84) | 5 |
| S0 CLIP FAISS top-50 | 0,885 | 0,564 (0,46–0,67) | 0,556 (0,46–0,65) | 0,686 (0,56–0,81) | 0,636 | 0,606 | 0,728 (0,62–0,83) | 5 |
| S2 bge-m3 | 0,928 | 0,733 (0,64–0,82) | 0,698 (0,61–0,78) | 0,787 (0,68–0,89) | 0,785 | 0,751 | 0,859 (0,78–0,93) | 3 |
| S3 bge-m3 + reranker | 0,913 | **0,761 (0,66–0,85)** | **0,755 (0,68–0,83)** | **0,855 (0,75–0,95)** | 0,826 | 0,817 | 0,905 (0,83–0,96) | 3 |

Cận trên đơn giản (mọi ô chưa chấm đều liên quan): P@10 S2 ≤ 0,805, S3 ≤ 0,848.

**So cặp** (chênh trung bình, CI 95 % bootstrap 2000 lần seed 42, p hoán vị cặp 10.000 lần, thắng/thua/hòa theo câu):

| So sánh | P@10 (cận dưới) | NDCG@10 (cận dưới) | MRR (cận dưới) |
|---|---|---|---|
| S2 − S0 `/query` | +0,108 (−0,03…+0,24), p 0,129, 17/13/9 | +0,082 (−0,04…+0,21), p 0,214 | +0,013, p 0,885 |
| S3 − S0 `/query` | +0,136 (−0,00…+0,27), p 0,070, 18/12/9 | **+0,139 (+0,01…+0,27), p 0,047**, 24/13/2 | +0,081, p 0,272 |
| S2 − S0 CLIP top-50 | **+0,169 (+0,04…+0,30), p 0,014** | **+0,142 (+0,03…+0,26), p 0,026** | +0,101, p 0,181 |
| S3 − S0 CLIP top-50 | **+0,197 (+0,06…+0,33), p 0,007** | **+0,199 (+0,07…+0,33), p 0,004** | **+0,169 (+0,04…+0,30), p 0,021** |

Ở chỉ số condensed (bỏ 37 ô chưa chấm), S3 − S0 `/query` đạt P@10 +0,200 (p 0,003) và NDCG@10 +0,201 (p 0,002).

**Năm câu thất bại** (số sản phẩm liên quan, nhãn ≥ 2, trong top-10, S0 / S2 / S3):
- máy tính xách tay giá rẻ: 0 / 10 / 8
- máy tính bảng học sinh: 0 / 9 / 10
- máy tính bảng cũ thanh lý: 0 / 9 / 9
- máy tính bảng pin trâu: 0 / 7 / 10
- macbook air m3 16gb: 0 / 0 / 0 (không có trong catalogue)

Với "máy tính bảng cũ thanh lý", giám khảo vẫn cho nhãn ≥ 2 với máy tính bảng mới (prompt v2: nhãn 2 = đúng loại nhưng thiếu một ràng buộc phụ).

**Câu S2/S3 kém hơn S0:**
- "samsung s24 ultra trả góp": P@10 0,4 ở S0, 0 ở S3. S3 trả máy tính bảng Galaxy Tab vì catalogue không có S24 Ultra.
- "4k monitor for macbook": 0,4 ở S0, 0 ở S3. Top-4 của S3 là màn hình MSI chưa chấm, rồi đến MacBook Pro (nhãn 0).
- Các câu còn ô chưa chấm nhiều nhất: "samsung galaxy tab s9" (S3 9/10 ô chưa chấm) và "ipad pro m4" (5/10). Số cận dưới của hai câu này vì vậy rất thấp so với thực tế có thể.
