# Ghép tầng lấy ứng viên chữ bge-m3 + bge-reranker-v2-m3 vào ranking-system (10/12/2026)

Tiếp theo [text-embedding-eval.md](text-embedding-eval.md) (S3 thắng). Mục tiêu: đưa S3 vào `ranking-system` **sau một công tắc, mặc định TẮT**, rồi đo chất lượng đầu–cuối (có RRF CO₂ thật) và độ trễ trên staging.

- **Không gọi API trả phí nào.** Không chấm nhãn mới. Ô chưa có nhãn tính là không liên quan.
- Không đụng web thật, không đổi dịch vụ staging đang chạy. Mọi phép đo chạy trong container dùng một lần (`bge-throwaway-*`) trên mạng `carbonsense-staging-net`, đọc database staging.
- Ghi chỉ mục bge cho staging vào volume `carbonsense-staging_staging-faiss` (file mới, không thay file nào). `staging-ranking-system` vẫn `RANKER_MODE=faiss`, không đọc file này.
- Dữ liệu đo (không commit): `docs/research/data/2026-12-10/text-retrieval-integration/`.

## 0. Kết luận ngắn

1. **Code:** `RANKER_MODE=bge` (mặc định vẫn `faiss`).
   - Truy vấn chỉ có chữ: bge-m3 → chỉ mục `products_bge_m3.faiss` → bge-reranker-v2-m3 xếp lại `BGE_RERANK_TOP_N` (50) ứng viên có giá đầu tiên → RRF CO₂ như cũ.
   - Ảnh, chữ + ảnh: không đổi.
   - Thiếu torch / model / chỉ mục, hoặc lỗi lúc chạy: quay về FAISS, có log.
2. **Chất lượng đầu–cuối** (39 câu T18, top-10, cận dưới, GPU float16 = cấu hình triển khai đề xuất):
   - B50 (reranker top-50 → RRF CO₂): NDCG@10 **0,744** so với 0,616 của `/query` hiện tại, chênh +0,128 (CI 95 % +0,001…+0,261), p = 0,068.
   - P@10 0,749 so với 0,626, chênh +0,123 (CI −0,013…+0,256), p = 0,097.
   - MRR 0,855 so với 0,774, p = 0,27.
   - **Không đạt p < 0,05 ở cận dưới.** Ở chỉ số condensed (bỏ ô chưa chấm), chênh P@10 +0,149 (p = 0,041), NDCG@10 +0,159 (p = 0,017); Sakai 2007 cho biết condensed có xu hướng ưu ái hệ thống mới.
3. **32 cặp (câu, sản phẩm) chưa có nhãn** trong top-10 của B50 (judged@10 = 0,900). Không chấm (tốn tiền).
4. **CatBoost không thêm giá trị đo được** trên điểm reranker (§4.3). Chọn thiết kế đơn giản: điểm reranker → RRF CO₂.
5. **Độ trễ:**
   - GPU float16, reranker top-50: p50 **112 ms**, p95 135 ms cho mã hóa + tìm + xếp lại; đầu–cuối trong `_query_bge` (cả đọc database) p50 187 ms, p95 237 ms; VRAM ≈ 2,7 GB.
   - CPU float32: 9,7 s/câu (8 luồng), 29,5 s/câu (2 luồng = giới hạn container staging hiện tại). **Không dùng được trên CPU.**
   - **Bật chế độ này cần GPU.**
6. Top-20 / top-30 nhanh hơn nhưng kém hơn rõ rệt so với top-50 (§4.2). Không khuyến nghị.

Bật hay không, và lúc nào, là quyết định của người dùng, sau khi hết đóng băng.

## 1. Thiết kế

| | |
|---|---|
| Công tắc | `RANKER_MODE=bge` (`hybrid_retrieval.MODES`). Giá trị lạ → `faiss`. `.env.dev` vẫn `faiss` (có test) |
| Mô hình | BAAI/bge-m3 (https://huggingface.co/BAAI/bge-m3, MIT, commit `5617a9f61b028005a4858fdac845db406aefb181`) và BAAI/bge-reranker-v2-m3 (https://huggingface.co/BAAI/bge-reranker-v2-m3, Apache-2.0, commit `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`). Giấy phép đọc trên thẻ model ngày 10/12/2026. Revision ghim trong `bge_retrieval.py`, giống báo cáo đánh giá |
| Tải model | Chỉ từ cache Hugging Face cục bộ (`BGE_LOCAL_FILES_ONLY=1` mặc định): không bao giờ tải trong lúc phục vụ |
| Chỉ mục | `tools/build_bge_index.py`: mỗi sản phẩm một vector bge-m3 (chuẩn hóa) theo mẫu tài liệu `full` của đánh giá (`evaluation/text_embedding_eval.build_document`), faiss `IndexIDMap2(IndexFlatIP)` (chính xác, id = id sản phẩm). File `<index>.meta.json` ghi model, revision, dtype, thiết bị, mẫu, max_length, số sản phẩm, sha256 tài liệu, phiên bản thư viện. Ghi file tạm rồi đổi tên |
| Kiểm tra lúc khởi động | meta khác model / revision / mẫu → từ chối, chạy FAISS. Ranker đọc lại chỉ mục khi file đổi (so `mtime`) |
| Lấy ứng viên | cosine chính xác, hòa điểm thì id nhỏ trước (như `text_embed_run.top_n`). Lấy 2 × pool, bỏ sản phẩm giá 0 / NULL (như đường FAISS), giữ pool = max(limit, top-N) |
| Xếp lại | top-N ứng viên đầu tiên, một batch, tài liệu dựng lại **từ database mỗi câu** (giá mới nhất), hòa điểm thì id nhỏ trước |
| Gộp CO₂ | `limit` ứng viên đầu tiên theo thứ tự reranker → `rrf._rrf_fuse` (k = 60, w = 0,2), CO₂ đọc từ `product.co2e_kg` của các dòng `get_products_from_ids`. Giống đường FAISS: RRF trên `limit` ứng viên đầu tiên của tầng liên quan. Tài liệu đưa vào reranker không chứa số CO₂ (có test) |
| Lỗi | Lỗi lúc khởi động → `RANKER_MODE=faiss`, in lý do. Lỗi ở một câu → đường FAISS cho câu đó, in lý do |
| Thiết bị | `BGE_DEVICE=auto` (GPU nếu torch thấy, ngược lại CPU), `BGE_DTYPE=auto` (float16 trên GPU, float32 trên CPU) |

Biến môi trường: `RANKER_MODE`, `BGE_INDEX_PATH` (mặc định `/opt/faiss_index/products_bge_m3.faiss`), `BGE_RERANK_TOP_N` (50), `BGE_DEVICE`, `BGE_DTYPE`, `BGE_LOCAL_FILES_ONLY`, `BGE_EMBED_REVISION`, `BGE_RERANK_REVISION`, cùng `HF_HOME` / `HF_HUB_OFFLINE` của Hugging Face.

Image: `Dockerfile` có `ARG WITH_BGE=0`. Mặc định không cài thêm gì. `WITH_BGE=1` cài torch (`TORCH_INDEX_URL`, `TORCH_VERSION`) + `requirements-bge.txt` (transformers 4.57.6, sentence-transformers 5.7.0). **Chưa build thử image `WITH_BGE=1`**, vì sẽ phải tải torch qua đường mạng dùng chung với web thật. Build mặc định với `--network=none` cũng không chạy được, vì lớp `apt-get` không có sẵn trong cache. Các phép đo dưới đây dùng đúng các phiên bản thư viện đó, chép từ image có sẵn (§6).

## 2. Kiểm tra chỉ mục staging

- Dựng ngày 10/12/2026 10:20 UTC từ database staging (796 sản phẩm, đều có giá và `co2e_kg`), CPU float32, 138 s. Log: `build_index_staging.log`.
- sha256 `ada670780f345c87…`, `documents_sha256` `e0a4678c5832e97c…`.
- Bản xuất catalogue lúc đo có cùng sha256 với `products.jsonl` của báo cáo đánh giá (`796336025e2696b5…`): catalogue không đổi.
- Tìm top-50 bằng chỉ mục này và mã hóa câu CPU float32 cho **cùng thứ tự top-50 với S2 offline ở 39/39 câu** (torch 2.13 so với 2.15 ở bản đánh giá).

## 3. Độ trễ (39 câu, sau 3 câu khởi động)

Lệnh: `python -m evaluation.bge_latency --index … --products products.jsonl --device {cuda,cpu} --dtype … [--threads N]`. Tài liệu lấy từ bản xuất, không đọc database. Thời gian tính bằng ms, theo dạng p50 / p95. Chạy 10/12/2026.

| Cấu hình | Mã hóa câu | Tìm (796) | Xếp lại top-20 | top-30 | top-50 | Tổng top-20 | Tổng top-30 | **Tổng top-50** | Bộ nhớ |
|---|---|---|---|---|---|---|---|---|---|
| GPU float16 | 7,7 / 9,1 | 5,9 / 8,8 | 58 / 75 | 61 / 73 | 99 / 120 | 72 / 87 | 74 / 86 | **112 / 135** | VRAM: cấp phát tối đa 2.479 MB, dùng trên thiết bị 2.732 MB |
| GPU float32 | 7,7 / 9,2 | 6,1 / 7,9 | 139 / 184 | 180 / 230 | 311 / 379 | 152 / 198 | 193 / 245 | **324 / 394** | VRAM: cấp phát 4.922 MB, dùng 5.806 MB |
| CPU float32, 8 luồng | 60 / 71 | 7,2 / 15 | 3.090 / 4.370 | 4.922 / 6.568 | 9.642 / 12.277 | 3.160 / 4.445 | 5.003 / 6.635 | **9.694 / 12.344** | RSS tối đa 4.453 MB |
| CPU float32, 2 luồng | 99 / 122 | 6,6 / 19 | 9.564 / 13.435 | 15.968 / 21.382 | 29.335 / 36.576 | 9.662 / 13.554 | 16.077 / 21.569 | **29.454 / 36.703** | RSS tối đa 4.453 MB |

- GPU: RTX 5070 Ti (sm_120), torch 2.13.0+cu130. Lúc đo GPU còn 760 MB do tiến trình khác dùng.
- **GPU float32 vượt ngưỡng ~5 GB VRAM** đặt cho máy dùng chung. Lần đo này ngắn (khoảng 1 phút). Không khuyến nghị float32 trên GPU này.
- Lần đo CPU 2 luồng có lúc chạy song song với việc dựng chỉ mục staging (CPU 8 luồng, khoảng 2,3 phút) và hai lần chạy đầu–cuối trên GPU. Số 2 luồng có thể hơi cao hơn khi máy rảnh.
- Lần đo CPU 8 luồng chạy với `nice 19`.
- RSS của tiến trình GPU: 4.698 MB (float16), 3.525 MB (float32), vì tiến trình nạp thư viện CUDA.
- Thứ tự top-10 sau xếp lại: GPU float32 = CPU float32 ở 39/39 câu. GPU float16 = float32 ở 31/39 câu theo thứ tự, 37/39 câu theo tập.

**Đầu–cuối trong ranker** (gồm đọc database staging, gộp RRF, lý do theo luật; `evaluation/bge_e2e_run.py`, `timings.json`, GPU float16, container giới hạn 8 CPU):

| | p50 | p95 |
|---|---|---|
| F0: `/query` hiện tại (CLIP qua clip-provider staging + CatBoost + RRF) | 33 ms | 57 ms |
| B50 (đề xuất) | 187 ms | 237 ms |
| B30 | 149 ms | 183 ms |
| B20 | 116 ms | 183 ms |
| B50 + CatBoost | 194 ms | 236 ms |
| D: bge-m3 + CatBoost, không reranker | 91 ms | 108 ms |

## 4. Chất lượng đầu–cuối trên staging

**Cách làm:**
- `evaluation/bge_e2e_run.py` gọi thẳng code ranker (`ranker.query_ranking_system`, `ranker._query_bge`) với `limit = 12`, như lúc ghi `/query` cho T18.
- Chấm top-10 bằng `evaluation.text_embedding_eval` với 771 nhãn gộp (`labels_merged.jsonl`, 443 T18 + 328 đã chấm ở báo cáo trước), liên quan = nhãn ≥ 2.
- Bộ lý tưởng NDCG dựng từ mọi danh sách (T18 + S2 + S3 + các biến thể ở đây). S0 `/query` vẫn ra đúng P@10 0,626 / NDCG@10 0,616 / MRR 0,774 như báo cáo trước.
- Bootstrap 2.000 lần, seed 42. So cặp bằng kiểm định hoán vị 10.000 lần, seed 42.
- **Chạy hai lần** (`e2e_gpu16_run1/`, `e2e_gpu16_run2/`): `cmp` cho cả 7 file run và `run_meta.json` giống hệt từng byte. Chấm hai lần (`score_gpu16_1/`, `score_gpu16_2/`): `results.json` giống hệt.

**Kiểm tra harness:**
- F0 (đường FAISS hiện tại qua harness) cho cùng P@10 / NDCG@10 / MRR với top-10 `/query` đã ghi ở T18 trên cả 39 câu. Chênh 0, 39 câu hòa.
- Thứ tự giống hệt ở 15/39 câu, cùng tập top-10 ở 37/39 câu. Phần lớn khác biệt là đổi chỗ giữa các bản trùng có điểm bằng nhau (ví dụ id 359/517).
- Hai câu khác tập: "ipad pro m4" và "4k monitor for macbook". `products.faiss` là HNSW (gần đúng), và T18 được ghi qua web thật.
- B50 không có RRF CO₂ (`B50_no_co2`) cho cùng tập top-10 với S3 offline ở 37/39 câu. Thứ tự giống ở 29/39 câu (khác biệt do float16).

### 4.1 Kết quả (cận dưới: ô chưa chấm = không liên quan; CI 95 % trong ngoặc)

| Hệ thống | judged@10 | P@10 | NDCG@10 | MRR | Đúng danh mục @10 | Cặp chưa chấm |
|---|---|---|---|---|---|---|
| S0 `/query` hiện tại (T18) | 1,000 | 0,626 (0,52–0,73) | 0,616 (0,52–0,71) | 0,774 (0,65–0,89) | 0,739 | 0 |
| F0 harness, đường FAISS | 1,000 | 0,626 (0,52–0,73) | 0,616 (0,52–0,71) | 0,774 (0,65–0,89) | 0,739 | 0 |
| **B50: bge-m3 → reranker top-50 → RRF CO₂** | 0,900 | **0,749 (0,65–0,84)** | **0,744 (0,67–0,82)** | **0,855 (0,75–0,95)** | 0,905 | **32** |
| B30 | 0,808 | 0,674 (0,58–0,76) | 0,689 (0,60–0,78) | 0,827 (0,72–0,93) | 0,903 | 64 |
| B20 | 0,803 | 0,651 (0,56–0,74) | 0,676 (0,60–0,76) | 0,849 (0,75–0,94) | 0,879 | 65 |
| B50 không RRF CO₂ | 0,913 | 0,761 (0,66–0,85) | 0,756 (0,68–0,83) | 0,855 (0,75–0,95) | 0,905 | 27 |
| B50 + CatBoost (điểm reranker làm đặc trưng similarity) | 0,864 | 0,723 (0,63–0,81) | 0,716 (0,63–0,80) | 0,846 (0,74–0,94) | 0,892 | 44 |
| D: bge-m3 dense + CatBoost, không reranker | 0,867 | 0,695 (0,61–0,78) | 0,665 (0,58–0,75) | 0,797 (0,68–0,90) | 0,869 | 44 |

Hợp mọi cặp chưa chấm của các hệ thống mới (S2, S3 và 6 biến thể): 135 cặp. Không chấm.

**So cặp với S0 `/query`** (chênh trung bình, CI 95 %, p hoán vị, thắng/thua/hòa theo câu):

| Hệ thống | P@10 | NDCG@10 | MRR | P@10 condensed | NDCG@10 condensed |
|---|---|---|---|---|---|
| B50 | +0,123 (−0,01…+0,26), p 0,097, 17/12/10 | +0,128 (+0,00…+0,26), p 0,068, 24/13/2 | +0,081 (−0,05…+0,22), p 0,27 | +0,149 (+0,02…+0,28), p 0,041 | +0,159 (+0,04…+0,28), p 0,017 |
| B30 | +0,049, p 0,49 | +0,073, p 0,29 | +0,053, p 0,47 | +0,092, p 0,17 | +0,121, p 0,063 |
| B20 | +0,026, p 0,73 | +0,060, p 0,36 | +0,074, p 0,32 | +0,074, p 0,29 | +0,110, p 0,084 |
| B50 không RRF CO₂ | +0,136 (−0,00…+0,27), p 0,070 | +0,140 (+0,01…+0,27), p 0,046 | +0,081, p 0,27 | +0,149, p 0,041 | +0,164, p 0,013 |
| B50 + CatBoost | +0,097, p 0,18 | +0,100, p 0,14 | +0,072, p 0,29 | +0,146, p 0,046 | +0,151, p 0,022 |
| D (bge-m3 + CatBoost) | +0,069, p 0,31 | +0,049, p 0,45 | +0,022, p 0,77 | +0,128, p 0,068 | +0,108, p 0,080 |

**Cái giá của RRF CO₂:** so với B50 không RRF, B50 giảm P@10 −0,013 (p 0,064) và NDCG@10 −0,012 (p 0,0008). Nguyên nhân: sản phẩm hạng 11–12 theo reranker, có CO₂ thấp hơn, được đưa vào top-10. Đây là đánh đổi có chủ đích của RRF (w = 0,2), giống đường hiện tại.

### 4.2 Top-N của reranker

B50 hơn B30 và B20 ở cận dưới:
- so với B30: P@10 +0,074 (p 0,0001), NDCG@10 +0,055 (p 0,0001);
- so với B20: P@10 +0,097 (p 0,0001), NDCG@10 +0,068 (p 0,0001).

Ở condensed, B50 vẫn hơn: P@10 +0,056 so với B30 (p 0,0003), +0,074 so với B20 (p 0,0001). Phần chênh vì vậy không chỉ do ô chưa chấm.

Trên GPU, top-50 chỉ thêm khoảng 40 ms ở p50 so với top-20 (§3). **Giữ mặc định 50.**

### 4.3 CatBoost có còn thêm giá trị không?

- Thử được mà không cần huấn luyện lại: dùng **model CatBoost hiện tại**, thay đặc trưng similarity bằng điểm reranker (đã ở [0, 1], sigmoid), cộng điểm khớp tên, rồi RRF CO₂ (B50 + CatBoost).
- So với B50: B50 hơn P@10 +0,026 (CI +0,003…+0,049, p 0,048) và NDCG@10 +0,028 (p 0,091) ở cận dưới.
- Ở condensed, hai bên gần như bằng nhau: P@10 +0,003 (p 1,0), NDCG@10 +0,008 (p 0,60).
- Vậy CatBoost **không thêm giá trị đo được**. Phần thua ở cận dưới chủ yếu đến từ việc CatBoost kéo lên các sản phẩm chưa chấm (44 so với 32 cặp).
- Model CatBoost học trên similarity của CLIP. Điểm reranker có phân bố khác, nên dùng nó làm đặc trưng là lệch phân bố. Huấn luyện lại cần nhãn mới, tức tốn tiền, nên không làm.
- D (bge-m3 + CatBoost, không reranker) kém B50: NDCG@10 −0,079 (p 0,020) ở cận dưới.
- **Chọn: điểm reranker → RRF CO₂.** Đơn giản hơn, không phụ thuộc model học trên đặc trưng CLIP.

### 4.4 Chạy lại trên CPU float32

Biến thể B50 và B50 không RRF chạy trong container CPU float32 (`e2e_cpu32_run1/`).

Chấm chung với các danh sách trên (`score_with_cpu/`). Thêm hai danh sách này không đổi số của các hệ thống khác.

| | judged@10 | P@10 | NDCG@10 | MRR | Cặp chưa chấm | so với S0: NDCG@10 | so với S0: P@10 |
|---|---|---|---|---|---|---|---|
| B50, CPU float32 | 0,903 | 0,751 (0,65–0,84) | 0,743 (0,66–0,82) | 0,842 (0,74–0,94) | 31 | +0,127 (−0,00…+0,26), p 0,074 | +0,126, p 0,090 |
| B50 không RRF, CPU float32 | 0,913 | 0,761 | 0,755 | 0,855 | 27 | +0,139, p 0,047 | +0,136, p 0,070 |

- B50 không RRF trên CPU cho **đúng các chỉ số của S3 offline**. Thứ tự top-10 giống ở 36/39 câu; bản offline xếp lại theo batch 16, ở đây một batch 50.
- B50 trên CPU so với GPU float16: cùng tập top-10 ở 37/39 câu, cùng thứ tự ở 32/39 câu.
- float16 không làm đổi kết luận.
- Đầu–cuối trên CPU (container 8 CPU, `nice 19`): B50 p50 12,7 s, p95 15,7 s.

## 5. Giới hạn

- **Không đạt p < 0,05 ở cận dưới cho B50 so với `/query`** (NDCG@10 p 0,068, P@10 p 0,097). Còn 32 cặp chưa chấm. Chấm nốt sẽ tốn tiền: khoảng $0,12 theo đơn giá T18, hoặc khoảng $0,14 theo đơn giá thực tế $0,00449/cặp của đợt trước. Đây là phép tính, không phải số đo. Không làm theo yêu cầu.
- Nhãn đến từ giám khảo GPT-5 tự động, chưa được người kiểm tra.
- Hai câu thua S0 vẫn thua: "samsung s24 ultra trả góp" (0,4 → 0) và "4k monitor for macbook" (0,4 → 0, 4/10 ô chưa chấm).
- Ràng buộc giá ("dưới 5 triệu") và thông số không được xử lý riêng. Cần lọc có cấu trúc.
- 39 câu, một catalogue staging 796 sản phẩm. Chưa thử câu ngoài phạm vi.
- Chưa build image `WITH_BGE=1` (cần tải torch). Chưa chạy dịch vụ thật với `RANKER_MODE=bge`: theo yêu cầu, không đổi container staging đang chạy. Đường code được chạy thật qua harness (cùng hàm `_query_bge`) và qua test.
- Nhu cầu bộ nhớ đo được (RSS 3,5–4,7 GB) vượt giới hạn 2 GB của `staging-ranking-system` hiện tại.
- **Chỉ mục bge không tự cập nhật.** etl-worker chỉ ghi `products.faiss`. Sản phẩm crawl sau lần dựng sẽ không được tầng bge tìm thấy cho đến khi chạy lại `tools.build_bge_index`. Ranker tự đọc lại file mới, không cần khởi động lại.

## 6. Triển khai sau này (chưa làm)

Bước chi tiết nằm trong mô tả PR. Tóm tắt:
- image build với `WITH_BGE=1` và wheel torch CUDA ≥ 12.8 (sm_120);
- `RANKER_MODE=bge`;
- cache HF gắn chỉ đọc, `HF_HUB_OFFLINE=1`;
- GPU cho container: `deploy.resources.reservations.devices` driver `nvidia`. Đã kiểm tra `docker run --gpus all` chạy được trên máy này (Docker Desktop WSL2, runtime `nvidia`). Hiện chưa container nào của staging hay web thật dùng GPU: `DeviceRequests` = null ở clip-provider và ranking-system;
- giới hạn bộ nhớ ≥ RSS đo được (≈ 4,7 GB);
- dựng chỉ mục bằng `tools.build_bge_index`.

Quay lại: `RANKER_MODE=faiss`, rồi `up -d --no-deps ranking-system`.

## 7. Tái lập

- **Môi trường:**
  - Python 3.12.16, torch 2.13.0+cu130 (venv có sẵn của lần đánh giá ảnh);
  - transformers 4.57.6, sentence-transformers 5.7.0, tokenizers 0.22.2, huggingface_hub 0.36.2, chép từ image `carbonsense-textemb-eval:local`;
  - catboost 1.2.10, SQLAlchemy / sqlmodel, psycopg2 chép từ image `carbonsense-staging-ranking-system`;
  - container `docker run --gpus all` trên `carbonsense-staging-net`;
  - `HF_HUB_OFFLINE=1`, cache `/home/gigabyte/hf_cache_carbonsense` gắn chỉ đọc. **Không tải gì qua mạng.**
- **Lệnh** (từ `backend/services/ranking_system`):

```
python -m tools.build_bge_index --device cpu --dtype float32          # BGE_INDEX_PATH=/opt/faiss_index/products_bge_m3.faiss
python -m evaluation.bge_latency --index <idx> --products products.jsonl --device cuda --dtype float16 --out latency/cuda_float16.json
python -m evaluation.bge_e2e_run --out e2e_gpu16_run1 --limit 12        # BGE_DEVICE=cuda BGE_DTYPE=float16, RANKER_MODE=faiss
python -m evaluation.text_embedding_eval --products products.jsonl --t18 <t18> --labels labels_merged.jsonl \
    --run S2_bge_m3=… --run S3_bge_m3_rerank=… --run E_F0_faiss=e2e_gpu16_run1/run_F0_faiss.jsonl --run E_B50=… --out score_gpu16_1
```

So cặp giữa các biến thể (B50 với B50 + CatBoost, B30, B20, …): `score_gpu16_1/paired_extra.json`, dùng `text_embedding_eval.paired`.

## 8. Test

- `test_bge_retrieval.py`: 19 test, không cần torch, catboost, database hay model. Kiểm tra:
  - công tắc chế độ, `.env.dev` vẫn `faiss`, cấu hình từ biến môi trường, chọn thiết bị và dtype;
  - kiểm tra meta chỉ mục;
  - hòa điểm theo id; thứ tự xếp lại (đầu danh sách theo reranker, phần sau theo dense);
  - lọc giá, cắt theo `limit`, thiếu tài liệu thì báo lỗi;
  - **RRF lấy CO₂ từ `co2e_kg` của dòng database** (đổi số → thứ tự đổi theo); tài liệu reranker không chứa số CO₂;
  - khởi động lỗi → FAISS; lỗi từng câu → FAISS;
  - **truy vấn ảnh và chữ + ảnh không chạm tầng bge**;
  - chỉ mục dựng ra đọc lại được; meta sai bị từ chối.
- Bộ test ranking: 123 test đạt (104 cũ + 19 mới), chạy trong image `carbonsense-textemb-eval:ranktest`.
