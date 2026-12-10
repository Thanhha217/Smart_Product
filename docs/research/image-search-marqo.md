# Tìm bằng ảnh, phương án (b): Marqo-Ecommerce-L + chỉ mục cắt nền BiRefNet

Ngày chạy: 10/12/2026, máy GPU, stack staging (`carbonsense-staging`, 796 sản phẩm / 1.111 ảnh). Nhánh `feature/image-search-marqo` (từ `main` da77d3d). **Chưa triển khai lên web thật** (web thật đang đóng băng). Không đổi container staging đang chạy, không đụng `images.faiss` của staging; mọi phép đo chạy trong container dùng một lần có tên riêng (`marqo-eval-*`), đã xóa sau khi đo.

**Kết quả chính.** Qua đúng đường `POST /query` (gateway → db-search → ranking → clip-provider), trên 81 truy vấn T17: top-1 **43,2 %** (KTC 95 % 32,1–54,3) [35/81], top-5 **71,6 %** (61,7–81,5) [58/81]. Cùng stack với `IMAGE_BACKBONE=b32` (cách đang chạy): top-1 19,8 % (11,1–28,4) [16/81], top-5 44,4 % (33,3–55,6) [36/81], đúng bằng số T17 ngày 09/12. Số offline của bản đánh giá (C4): 42,0 % / 71,6 %. Độ trễ một truy vấn ảnh (CPU, cả chuỗi): p50 **591 ms**, p95 **696 ms** (B-32: 199 / 295 ms). Vẫn rất xa mục tiêu > 90 % của đề bài, và đây là ảnh sàn, không phải ảnh người dùng chụp.

## 1. Quyết định và phạm vi

Người dùng chọn phương án (b) của [image-backbone-eval.md](image-backbone-eval.md) §7 và §9 (nhánh `feature/image-crop-index-only`, chưa merge):

- giữ nguyên tìm bằng chữ: CLIP ViT-B-32 + `products.faiss` + CatBoost + RRF CO₂;
- tìm bằng ảnh: tháp ảnh **Marqo-Ecommerce-L**, chỉ mục ảnh dựng từ ảnh catalogue **đã cắt bằng BiRefNet** (chỉ lúc dựng chỉ mục), ảnh người dùng tải lên được mã hóa **nguyên, không cắt**.

## 2. Đã làm

| Phần | File |
|---|---|
| Tháp ảnh Marqo-L trong clip-provider: `POST /encode-image-marqo`, `GET /marqo`; trọng số đọc từ thư mục chỉ đọc, revision + sha256 khóa cứng, kiểm trước khi nạp; tiền xử lý so với bản đã đo; nạp + chạy thử cả hai mô hình khi khởi động | `backend/services/clip-provider/marqo_image.py`, `open_clip_functions.py`, `main.py` |
| Cắt nền BiRefNet (chép nguyên hàm của bản đánh giá) | `backend/services/etl-worker/tools/birefnet_crop.py` |
| Công cụ dựng `images_marqo.faiss` + `images_marqo.json` | `backend/services/etl-worker/tools/build_marqo_image_index.py`, `requirements-image-index.txt`, `Dockerfile` (lớp riêng) |
| Công tắc `IMAGE_BACKBONE`, kiểm chỉ mục / meta / mô hình, quay về B-32 | `backend/services/ranking_system/marqo_search.py`, `product_searcher.py`, `ranker.py`, `main.py` |
| Cấu hình | `backend/.env.dev`, `docker-compose.dev.yml`, `docker-compose.staging.yml`, `.gitignore` (`/models/`) |
| Test | `clip-provider/tests/test_marqo.py`, `etl-worker/tests/test_build_marqo_image_index.py`, `ranking_system/test_marqo_search.py`, `scripts/tests/test_staging_compose.py` |

## 3. Thiết kế

### 3.1 clip-provider

- Thư mục `MARQO_MODEL_DIR` (mặc định trong `.env.dev`: `/models/visual`, mount chỉ đọc) chứa ba tệp: `marqo-ecommerce-embeddings-L.safetensors` (chỉ tensor `visual.*`), `.open_clip_config.json` và `.json` (nguồn gốc: repo, revision, sha256, ghi lúc tải tháp ảnh). Không tải gì lúc chạy.
- Trước khi nạp: revision trong tệp nguồn gốc phải là `92e3b2606e34fe9a91b732229689e9fb9d422929`; sha256 của `open_clip_config.json` phải là `1a38e4ec…3eb1d`; sha256 của trọng số phải là `7404549e…d7c4e0` (cùng tệp bản đánh giá đã dùng). Sai một điều → tháp tắt, lý do trong `GET /marqo`, endpoint trả 503, các endpoint B-32 không bị ảnh hưởng.
- Dựng tháp ảnh: `open_clip.model._build_vision_tower` trên `model_cfg` của config (chính là thứ `CustomTextCLIP` dựng cho `.visual`), nạp `visual.*` với `strict=True`, transform suy luận của open_clip theo `preprocess_cfg` (256 px, bicubic, squash, mean/std 0,5). Bản đánh giá dựng cả mô hình rồi lấy `.visual`; cách này không dựng tháp chữ nên đỉnh RSS khi nạp giảm từ 4,07 GB xuống 1,68 GB (đo trong container image staging). Khi khởi động, cấu hình tiền xử lý và chuỗi transform được so với đúng giá trị ghi trong `embed.json` của bản đánh giá; khác → tháp tắt.
- Kiểm vector: 40 ảnh catalogue không cắt mã hóa bằng code production trên CPU (torch 2.15 trong image staging) so với vector `A4-none` của bản đánh giá (GPU, torch 2.13): cosine nhỏ nhất 0,9999999.
- Khởi động: một luồng nền nạp B-32 rồi chạy một lượt chữ + một lượt ảnh, sau đó nạp Marqo và chạy một lượt ảnh trắng. Đo: B-32 chạy thử 65–78 ms, Marqo nạp 2,2 s (tệp đã ở page cache) + chạy thử 462–939 ms.

### 3.2 Công cụ dựng chỉ mục

`python -m tools.build_marqo_image_index` (trong container etl-worker trên mạng của stack):

1. đọc bảng `image` theo id;
2. lấy byte ảnh như `tools.rebuild_image_index` (thư mục đệm, robots.txt, 5 s giữa hai lần tải cùng một sàn);
3. mặt nạ BiRefNet: `<mask-dir>/<sha256>.png` nếu đã có, không thì tính bằng onnxruntime CPU (tệp ONNX kiểm md5 + sha256) và lưu lại;
4. cắt theo quy tắc của bản đánh giá (ngưỡng 128, lề 4 %, < 1 % vật thể thì giữ ảnh gốc, nền trắng, vuông), gửi PNG (không mất dữ liệu) tới `/encode-image-marqo`;
5. ghi `IndexIDMap2(IndexFlatIP(1024))` (tìm chính xác như bản đánh giá), id = `image.id`, và `images_marqo.json` (mô hình, revision, sha256 trọng số, tiền xử lý, quy tắc cắt, mô hình cắt và sha256, số vector, sha256 danh sách id, thống kê, thời gian). Ghi tệp tạm rồi đổi tên.

Công cụ từ chối `--out` trùng đường dẫn hoặc trùng tên `images.faiss` / `products.faiss`. Kiểm tra trên staging:

- 2 mặt nạ tính lại bằng `MaskModel` production giống từng byte mặt nạ của bản đánh giá (7,7–13,3 s/ảnh, CPU 4 luồng).
- Chỉ mục dựng từ database staging (1.111 dòng, 983 tệp ảnh, 983 mặt nạ lấy từ cache, 983 ảnh được cắt, 524 s): 1.111 vector, tập id trùng bảng `image`; so với vector `B4-birefnet` của bản đánh giá: cosine nhỏ nhất 0,9999998.

### 3.3 Ranking

- `IMAGE_BACKBONE=marqo`, truy vấn **chỉ có ảnh**: vector Marqo của ảnh nguyên → `images_marqo.faiss` (k = 4 × số sản phẩm cần, như B-32) → bảng `image` đổi id ảnh sang sản phẩm, mỗi sản phẩm lấy ảnh giống nhất → bỏ sản phẩm không có giá → độ giống ảnh làm điểm liên quan → RRF CO₂ (w = 0,2) như T17. CO₂ chỉ lấy từ `product.co2e_kg` của dòng database; đường Marqo không tính gì về CO₂.
- **Truy vấn chữ:** không đổi (B-32 + `products.faiss` + CatBoost). Đã kiểm: 6 câu chữ cho danh sách 24 sản phẩm giống hệt nhau giữa stack `marqo` và stack `b32`.
- **Chữ + ảnh: giữ đường B-32 cũ** (trung bình vector chữ và ảnh B-32 trên `images.faiss`, CatBoost). Lý do: vector Marqo (1024 chiều) và vector chữ B-32 (512 chiều) ở hai không gian khác nhau, không cộng được; gộp điểm hai mô hình (vd. RRF ảnh Marqo với chữ B-32) chưa được đo trên bộ nào, và bản đánh giá đã ghi "cộng điểm hai mô hình" là ngoài lưới. Giữ nguyên nghĩa là không có hành vi mới chưa đo. Giao diện hiện tại không gửi chữ + ảnh cùng lúc (gõ chữ thì bỏ ảnh), nên trường hợp này chỉ đến từ API.
- **Quay về B-32:** chỉ mục hoặc meta thiếu / không đọc được, meta không phải Marqo, sai chiều, số vector khác meta, chỉ mục rỗng, revision hoặc sha256 trọng số của clip-provider khác meta, clip-provider không có tháp (503) hoặc không trả lời, mọi lỗi khác → log `IMAGE_BACKBONE=marqo fallback to ViT-B-32: …` và trả lời bằng `images.faiss`. Ảnh không đọc được vẫn là 400 (cùng ảnh cũng hỏng với B-32). Đã kiểm trên staging: ranking không có chỉ mục Marqo trả `image_backbone: "b32"`, HTTP 200, có log.
- Chỉ mục được đọc lúc khởi động và đọc lại khi tệp đổi (mtime, kích thước). `/query` của ranking trả thêm `image_backbone` (`marqo` / `b32` / null).
- **Mặc định `marqo` trong `.env.dev`** theo yêu cầu. Triển khai mà chưa có chỉ mục vẫn chạy (quay về B-32, mỗi truy vấn ảnh một dòng log). Rủi ro còn lại: sản phẩm cào sau lần dựng chỉ mục không có trong `images_marqo.faiss` (không tìm được bằng ảnh) cho tới khi chạy lại công cụ; mặt nạ cũ được dùng lại nên chỉ ảnh mới phải tính BiRefNet.

## 4. Kết quả qua `POST /query` (10/12/2026, n = 81, bootstrap 2.000, seed 42)

Stack đo: `marqo-eval-clip-provider` (code nhánh, image staging, 4 CPU, 4 GB), `marqo-eval-ranking-{marqo,b32}` (2 CPU), `marqo-eval-db-search-*`, `marqo-eval-gateway-*` trên mạng `carbonsense-staging-net`; database staging (chỉ đọc), `products.faiss` / `images.faiss` của staging mount chỉ đọc, `images_marqo.faiss` ở thư mục riêng `~/smart_latest/data/marqo_eval/index/`. Script `evaluation/image_search_eval.py api` (kiểm sha256 ảnh truy vấn trước khi gửi), `--limit 40` như T17.

| Loại | n | Marqo top-1 | Marqo top-5 | B-32 top-1 | B-32 top-5 |
|---|---|---|---|---|---|
| **Tất cả** | 81 | **43,2 %** (32,1–54,3) [35] | **71,6 %** (61,7–81,5) [58] | 19,8 % (11,1–28,4) [16] | 44,4 % (33,3–55,6) [36] |
| Điện thoại | 21 | 52,4 % (33,3–71,4) [11] | 85,7 % (66,7–100) [18] | 23,8 % [5] | 47,6 % [10] |
| Màn hình | 15 | 53,3 % (26,7–80,0) [8] | 80,0 % (60,0–100) [12] | 13,3 % [2] | 73,3 % [11] |
| Laptop | 15 | 33,3 % (13,3–60,0) [5] | 53,3 % (26,7–80,0) [8] | 0,0 % [0] | 13,3 % [2] |
| Máy tính bảng | 13 | 15,4 % (0,0–38,5) [2] | 38,5 % (15,4–61,5) [5] | 15,4 % [2] | 23,1 % [3] |
| Tai nghe | 10 | 30,0 % (0,0–60,0) [3] | 80,0 % (50,0–100) [8] | 40,0 % [4] | 60,0 % [6] |
| Đồng hồ | 7 | 85,7 % (57,1–100) [6] | 100 % (100–100) [7] | 42,9 % [3] | 57,1 % [4] |

Nhóm theo loại nhỏ (7–21), khoảng tin cậy rộng. Tai nghe top-1 giảm 4 → 3 (trong sai số); máy tính bảng top-1 bằng B-32.

**So với offline (C4 của bản đánh giá: 42,0 % / 71,6 %).** hit@5 giống hệt ở cả 81 truy vấn. hit@1 khác ở 7 truy vấn (Marqo qua API được 4, mất 3, ròng +1): ở cả 7, tập 5 sản phẩm đầu gần như giống nhau, chỉ thứ tự đổi. Khác biệt giữa hai cách đo: đường thật gộp hạng CO₂ bằng RRF (w = 0,2), CO₂ phá thế gần hòa giữa các sản phẩm có độ giống sát nhau, và chỉ giữ sản phẩm có giá; offline xếp thuần theo độ giống ảnh. Vector chỉ mục và vector truy vấn giống bản offline (cosine ≥ 0,9999998), nên khác biệt không đến từ mô hình hay bước cắt.

**Tái lập.** Mỗi stack chạy hai lần: `cmp hits_api_marqo.run1.csv hits_api_marqo.run2.csv` và cặp `b32` giống từng byte (`cmp.txt`). Chỉ mục chỉ dựng một lần (9 phút); tính tất định của nó được kiểm gián tiếp bằng cosine với vector offline.

## 5. Độ trễ và bộ nhớ (CPU, máy GPU dùng chung, load 1 phút 1,9–4,0 khi đo)

Đo từ một container trên mạng staging, 81 ảnh truy vấn, mỗi ảnh một lần, `limit=24` (như trang Find), sau một lần gọi khởi động. Tính cả gateway → db-search → ranking → clip-provider → FAISS → database.

| | p50 | p95 | trung bình | lớn nhất |
|---|---|---|---|---|
| Marqo (clip-provider 4 CPU, `TORCH_NUM_THREADS=4`) | 591 ms | 696 ms | 586 ms | 810 ms |
| B-32 (cùng stack) | 199 ms | 295 ms | 184 ms | 301 ms |

- **Lần gọi đầu sau khi khởi động clip-provider:** gửi ngay khi cổng mở (1,8 s sau `docker run`): 3,26 s, vì phải chờ nạp + chạy thử hai mô hình; gửi sau khi chạy thử xong (5,3 s sau `docker run`): **524 ms**, tức bằng lúc đã ấm. Trước đây lần đầu sau khởi động lại mất 4,7 s (số người dùng cung cấp, không đo lại).
- **Ranking mới khởi động:** lần đầu 630 ms, lần hai 491 ms (chỉ mục đọc lúc khởi động).
- Thêm khoảng 0,4 s mỗi truy vấn ảnh so với B-32, gần như toàn bộ là tháp ảnh Marqo trên CPU. Bản đánh giá đo 268–282 ms/ảnh với 8 luồng so với 491–496 ms với 4 luồng (chưa đo lại qua `/query`); nếu cần nhanh hơn: `TORCH_NUM_THREADS=8` + `cpus: 8` cho clip-provider.
- **Bộ nhớ clip-provider (cả hai mô hình):** `memory.peak` của cgroup 2,24 GB (gồm page cache khi đọc tệp trọng số để tính sha256), RSS ổn định khoảng 1,0 GB sau khi chạy (`docker stats`). Giới hạn đặt **4 GB** trong cả hai compose (staging trước đây 3 GB). Container ranking dùng 113–177 MB.
- Dựng chỉ mục (mặt nạ đã có): 524 s cho 1.111 dòng / 983 ảnh, khoảng 0,5 s/ảnh. Mặt nạ mới: 7,8 s/ảnh trên CPU (bản đánh giá), tức khoảng 2 giờ 8 phút cho 983 ảnh.

## 6. Test

| Bộ | Trước | Sau | Mới |
|---|---|---|---|
| clip-provider | 5 | 22 (21 + 1 bỏ qua khi không có trọng số) | `test_marqo.py` (17): kiểm tệp (đủ tệp, sha256 trọng số, sha256 config, revision, sha256 trong tệp nguồn gốc), hằng số khóa cứng, tắt khi thiếu `MARQO_MODEL_DIR`, không nạp tệp chưa kiểm, vector 1024 chuẩn hóa L2, endpoint trả model / revision / sha256, 503, 400, ảnh truy vấn không bị cắt, khởi động chạy thử cả hai mô hình, chạy thử B-32 gồm chữ + ảnh, trọng số thật (chạy với `MARQO_MODEL_DIR`: 22 pass). `test_preload.py` sửa theo hàm khởi động mới |
| etl-worker (lệnh PROJECT_NOTES) | 122 | 133 | `test_build_marqo_image_index.py` (11): tham số cắt đăng ký trước, hộp cắt + lề + cắt ở biên, < 1 % giữ ảnh gốc, nền trắng vuông, từ chối tệp ONNX khác, mỗi ảnh một mặt nạ / một lần mã hóa, id ảnh, lỗi được liệt kê, mặt nạ cache được dùng lại, không ghi đè `images.faiss` / `products.faiss`, chỉ mục + meta (id, chiều, số vector) |
| ranking_system | 104 | 126 | `test_marqo_search.py` (22): công tắc, đường dẫn mặc định, meta sai (mô hình / chiều / số vector / revision), chỉ mục 512 chiều, khác revision / sha256, cache đọc lại khi tệp đổi, lỗi clip-provider (400 / 503 / sai chiều / không kết nối), gửi ảnh nguyên tới `/encode-image-marqo`, id ảnh → sản phẩm, chỉ ảnh dùng Marqo, `b32` dùng B-32, 3 kiểu lỗi → quay về B-32 có log, ảnh hỏng vẫn 400, truy vấn chữ không đổi, chữ + ảnh giữ B-32, CO₂ chỉ từ dòng database (NULL → hạng giữa), bỏ sản phẩm không giá |
| gateway | 8 | 8 | — |
| db-search | 103 | 103 | — (ranking trả thêm `image_backbone`, db-search bỏ qua) |
| scripts/tests (staging) | 32 | 33 | thư mục trọng số mount chỉ đọc `./models:/models:ro` |

Tất cả pass, chạy trong container dùng một lần từ image staging (pytest, Pillow, onnxruntime chép từ venv sẵn có vào một thư mục mount; gateway / db-search cần httpx: tải `httpx`, `httpcore`, `h11`, tổng < 300 KB). `smoke_e2e.py` không chạy (ghi vào database staging).

## 7. Triển khai sau này (khi bỏ đóng băng)

Các bước, lệnh, thời gian ước tính và cách quay lại: mô tả PR (`PR_image-search-marqo.md`). Tóm tắt: chép thư mục trọng số (`visual/marqo-ecommerce-embeddings-L.*`, `u2net/birefnet-general.onnx`) lên máy chủ, đặt `CARBONSENSE_MODELS_DIR`, build lại clip-provider + etl-worker + ranking, dựng chỉ mục bằng `docker compose run --rm --no-deps backend-etl-worker python -m tools.build_marqo_image_index …`, rồi `up -d --no-deps` ba dịch vụ. Quay lại: `IMAGE_BACKBONE=b32` rồi `up -d --no-deps ranking-system`.

## 8. Hạn chế

- Ảnh truy vấn là **ảnh sàn**, không phải ảnh người dùng chụp; `team_queries.csv` vẫn trống. Ảnh chụp thật để nguyên nền có thể cho kết quả khác.
- n = 81; theo loại 7–21 truy vấn. Máy tính bảng vẫn kém (top-1 2/13).
- Chỉ mục không tự cập nhật khi cào thêm: phải chạy lại công cụ (mặt nạ cũ dùng lại).
- Độ trễ đo trên máy dùng chung; con số trên máy chủ thật có thể khác.
- Không đo trên GPU (production chạy CPU).

## 9. Dữ liệu (không commit)

`docs/research/data/2026-12-10/image-search-marqo/` (trong `~/smart_latest`): `hits_api_{marqo,b32}.run{1,2}.csv`, `summary.json` / `summary.md`, `cmp.txt`, `latency_warm_{marqo,b32}.json`, `latency_cold_{immediate,after_warm,ranking}.json`, `fallback_no_index.{json,log}`, `text_queries_unchanged.json`, `images_marqo.json` (meta chỉ mục), `manifest.csv`, và các script đo (`latency.py`, `cold.py`, `cold_rank.py`, `cmp_index.py`, `cmp_vec.py`, `mask_chk.py`). Chỉ mục: `~/smart_latest/data/marqo_eval/index/images_marqo.faiss` (sha256 `5662d232…b09d`).

## Nguồn (truy cập 10/12/2026)

- Marqo-Ecommerce-L: https://huggingface.co/Marqo/marqo-ecommerce-embeddings-L — giấy phép **Apache-2.0** (HF API `cardData.license = "apache-2.0"`, tag `license:apache-2.0`, `gated: false`, commit mới nhất `92e3b2606e34fe9a91b732229689e9fb9d422929` = revision đang khóa); https://github.com/marqo-ai/marqo-ecommerce-embeddings.
- BiRefNet: https://github.com/ZhengPeng7/BiRefNet — **MIT** ("Copyright (c) 2024 ZhengPeng", tệp LICENSE).
- Tệp ONNX `birefnet-general`: https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-epoch_244.onnx ; rembg https://github.com/danielgatis/rembg — **MIT** ("Copyright (c) 2020 Daniel Gatis").
- OpenCLIP (dựng tháp ảnh, transform): https://github.com/mlfoundations/open_clip (MIT).
- Bản đánh giá đã chọn cấu hình: [image-backbone-eval.md](image-backbone-eval.md) (nhánh `feature/image-crop-index-only`).
