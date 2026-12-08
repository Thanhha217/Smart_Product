# T17 — Tìm kiếm bằng ảnh (ảnh chụp / tải lên → sản phẩm)

Ngày chạy: 09/12/2026. Nhánh `feature/image-search`, chạy trên stack staging của máy GPU (compose `carbonsense-staging`, database 796 sản phẩm / 1.111 ảnh). Web thật không bị đụng tới.

**Kết quả chính.** Bộ đo có 81 ảnh truy vấn, mỗi ảnh là ảnh của một sàn, đáp án đúng là cùng model đó ở sàn khác. Qua đúng đường `POST /query` mà trang Find dùng, kết quả đúng ở vị trí 1 trong **19,8 %** truy vấn (KTC 95 %: 11,1–28,4) và nằm trong 5 kết quả đầu ở **44,4 %** (33,3–55,6). Đề bài yêu cầu > 90 %: **chưa đạt**. Số đo ghi đúng như vậy, chi tiết theo loại ở §6. Trước T17, cùng bộ đo cho 0,0 % / 2,5 %, vì tìm bằng ảnh trả về sai sản phẩm (§2).

## 1. Đã làm

| Phần | File |
|---|---|
| Sửa ánh xạ id ảnh → sản phẩm khi tìm | `backend/services/ranking_system/image_hits.py`, `product_searcher.py` |
| Truy vấn chỉ có ảnh xếp theo độ giống ảnh, vẫn gộp hạng CO₂ bằng RRF (w = 0,2) | `ranking_system/ranker.py` (`_relevance`) |
| Ảnh không đọc được trả 400 (trước là 500); ảnh quá lớn bị từ chối với 413 | `clip-provider/open_clip_functions.py`, `clip-provider/main.py`, `ranking_system/product_embeddings.py`, `ranking_system/main.py`, `db-search/main.py`, `gateway/main.py` |
| clip-provider `/encode-images-from-urls` trả đúng một phần tử cho mỗi URL (`null` khi ảnh lỗi) | `clip-provider/open_clip_functions.py` |
| Công cụ dựng lại `images.faiss` từ bảng `image` | `etl-worker/tools/rebuild_image_index.py` |
| Giao diện: nút ảnh / máy ảnh trên ô tìm, xem trước, Bỏ ảnh, "Results for your photo", báo lỗi | `frontend/src/pages/components/find/PhotoSearch.jsx`, `frontend/src/lib/imageSearch.js`, `frontend/src/pages/SearchResults.jsx`, `frontend/src/api/client.js` (`searchByImage`) |
| Script đánh giá và bộ truy vấn | `ranking_system/evaluation/image_search_eval.py`, `evaluation/image_queries/` |
| Xóa code cũ không trang nào dùng | `SearchBar.jsx`, `Header.jsx`, `ImageButton.jsx`, `ImpagePopup.jsx`, khóa `search.image.*` |

## 2. `images.faiss` ánh xạ sang sản phẩm như thế nào; lỗi đã sửa

- etl-worker ghi **mỗi ảnh một vector**, với id là **`image.id`** (`data_loader.load_image_embeddings`). Bảng `image` có cột `product_id`. Vector là ảnh CLIP ViT-B-32 `laion2b_s34b_b79k`, chuẩn hóa L2, lưu trong chỉ mục `IndexIDMap2(HNSWFlat, 32, inner product)`.
- **Lỗi:** `ranking_system/product_searcher.py` đọc id trả về từ `images.faiss` như id **sản phẩm**. Kết quả là tìm bằng ảnh trả về sản phẩm nào tình cờ có id trùng con số đó. Chế độ `both` cũng trộn id sản phẩm (chỉ mục chữ) với id ảnh. Đo trên bộ 81 truy vấn trước khi sửa: top-1 = 0/81, top-5 = 2/81 (`hits_api_before_fix.csv`).
- **Sửa:** tìm k = 4 × n ảnh gần nhất (không vượt quá số vector), đổi id ảnh sang `product_id` qua bảng `image` (ảnh không còn trong bảng thì bỏ qua), mỗi sản phẩm lấy điểm của ảnh giống nhất, sắp theo điểm đó. Chế độ `both` lấy điểm cao hơn trong hai điểm chữ / ảnh của từng sản phẩm. Hàm thuần nằm ở `image_hits.py`, có test.
- **clip-provider (ảnh tải bằng URL lúc cào):** trước đây ảnh lỗi bị bỏ khỏi danh sách trả về, nên vector của ảnh sau có thể bị gán cho dòng ảnh trước. Nếu một ảnh làm lỗi cả lô, mọi ảnh của sản phẩm đó mất vector. Nay mỗi URL có đúng một phần tử, `null` khi lỗi, và có timeout 30 s.

## 3. Dựng lại chỉ mục ảnh (trước / sau)

Sao lưu trước khi đổi: `~/smart_latest/data/backups/2026-12-08_staging_faiss_before_t17/` (`images.faiss`, `products.faiss`, `SHA256SUMS`; tạo lúc 23:35 ngày 08/12/2026).

| | Trước (file của đợt cào 07/12) | Sau (`tools.rebuild_image_index`, 09/12) |
|---|---|---|
| Số vector | 986 | **1.111** |
| Vector của ảnh hiện có trong bảng `image` | 745 | 1.111 (tập id trùng đúng bảng `image`) |
| Vector của ảnh đã bị xóa (sản phẩm đã xóa) | 241 | 0 |
| Ảnh trong bảng chưa có vector | 366 | 0 |

- 745 vector cũ của ảnh còn trong bảng trùng hẳn vector mới (cosine = 1,000 cho cả 745). Như vậy trong file cũ không có vector nào bị gán sai ảnh; lỗi ở dữ liệu cũ là thiếu vector và còn sót vector của ảnh đã xóa.
- Cách dựng: đọc bảng `image` theo id. Mỗi URL chỉ tải một lần vào thư mục đệm `~/smart_latest/product_images/t17_cache/` (thư mục đã nằm trong `.gitignore`). Giữa hai lần tải cùng một sàn cách ít nhất 5 s, hai CDN `cdn.tgdd.vn` / `cdnv2.tgdd.vn` tính là một sàn. Có đọc robots.txt. Sau đó mã hóa qua `clip-provider /encode-image-from-base64`, đúng endpoint mà ảnh người dùng đi qua, nên cùng một tệp cho cùng một vector. Cuối cùng ghi file tạm rồi đổi tên đè lên `images.faiss`.
- Lần chạy thử (`--dry-run`): tải 1.001 URL (1.004 URL khác nhau, 3 URL đã tải ở lần thử `--limit 3`), 110 dòng dùng lại ảnh đã tải vì trùng URL, mất 1.741 s, 0 lỗi. Lần chạy thật lấy cả 1.111 ảnh từ thư mục đệm, mất 50 s.
- robots.txt (kiểm 08/12/2026): `cdn2.fptshop.com.vn` trả 200, chỉ cấm `/admin/ /web/ /ajax/`; `cdn.tgdd.vn` và `cdnv2.tgdd.vn` trả 204 (rỗng); `cdn.cellphones.com.vn` trả 403; `lh3.googleusercontent.com` trả 400. Theo RFC 9309 §2.3.1.3, mã 4xx nghĩa là robots.txt "không có", nên được phép truy cập (https://www.rfc-editor.org/rfc/rfc9309, truy cập 09/12/2026).
- Manifest (`image_id, product_id, image_url, sha256, bytes, status, indexed`): `docs/research/data/2026-12-09/t17/rebuild_manifest.csv`. 1.111 dòng có 983 sha256 khác nhau; 116 giá trị sha256 xuất hiện ở hơn một dòng, phần lớn là cặp trang ĐMX/TGDĐ dùng chung ảnh.
- Sau khi dựng lại, etl-worker staging đã được build lại (`up -d --no-deps --build etl-worker`). Khi khởi động, nó nạp file mới (log: `images.faiss loaded (1111 vectors)`), nên lần ghi sau không đè lại bản cũ đang giữ trong bộ nhớ.

Lệnh đã chạy (container dùng một lần, mạng staging, image `carbonsense-staging-etl-worker`, mount `backend/services/etl-worker` của worktree vào `/app`, volume faiss staging vào `/opt/faiss_index`, `~/smart_latest/product_images` vào `/cache`):

```
python -m tools.rebuild_image_index --cache-dir /cache/t17_cache --manifest /cache/t17_cache/manifest_dryrun.csv --dry-run
python -m tools.rebuild_image_index --cache-dir /cache/t17_cache --manifest /cache/t17_cache/manifest.csv
```

## 4. Bộ truy vấn (chưa có ảnh người dùng chụp)

Người dùng chưa cung cấp ảnh, nên điều phối viên chọn cách sau: **ảnh của một sàn làm truy vấn, đáp án đúng là cùng model đó ở sàn khác.**

- **Sàn:** Điện Máy Xanh và Thế Giới Di Động cùng một công ty (Mobile World), dùng chung tệp ảnh và CDN, nên tính là **một sàn ("MW")**. Không có cặp ĐMX↔TGDĐ nào trong bộ đo.
- **Quy tắc "cùng model"** (`same_model()`, tất định, có test trên đúng các dạng tên của 5 sàn). Bắt buộc cùng danh mục.
  - *Laptop, màn hình* (tên giữa các sàn khác nhau nhiều): so mã hãng. Mã là token có cả chữ lẫn số, ≥ 6 ký tự sau khi bỏ `-` `.`, nằm trước phần thông số trong ngoặc; đơn vị như `27inch`, `144hz`, `16gb` không tính là mã. Hai sản phẩm cùng model khi: cùng chữ đầu (hãng); tập mã của bên này nằm trọn trong tập mã của bên kia; các chữ dòng máy đứng trước mã cũng lồng nhau như vậy (vd. "Yoga Slim 7 14IPH11" khác "IdeaPad Slim 3 14IPH11"); nếu cả hai tên ghi đời CPU (i5/i7, Core 5, Ultra 7, Ryzen 5…) thì phải giống nhau; với laptop, nếu cả hai tên ghi RAM/ổ cứng thì phải giống nhau. Hai mã máy (part number) khác nhau thì là hai cấu hình khác nhau.
  - *Điện thoại, máy tính bảng, đồng hồ, tai nghe:* "chữ ký tên". Bỏ chữ loại sản phẩm (điện thoại, tai nghe, trẻ em, không dây chống ồn…), phần trong ngoặc, phần sau " - " (màu, mã kho của Phong Vũ), phần từ "dây" trở đi (dây đồng hồ), màu ở cuối. Bỏ "Samsung" trước "Galaxy", "Apple" trước iPhone/iPad/AirPods/Watch/MacBook, "Xiaomi" trước Redmi/Poco. Ghép phần còn lại thành một chuỗi không dấu cách (vd. "huaweiwatchgt741mm"). Hai sản phẩm cùng model khi chữ ký bằng nhau; dung lượng phải bằng nhau nếu một trong hai tên có ghi; RAM phải bằng nhau nếu cả hai tên có ghi. Bộ nhớ đọc được từ cả "8GB/256GB", "8+256GB" và "8GB 256GB".
- **Mỗi sản phẩm một truy vấn:** ảnh đầu tiên (id nhỏ nhất, chính là ảnh hiện trên thẻ Find) của mọi sản phẩm có ít nhất một sản phẩm cùng model ở **sàn khác**.
- **Loại trừ khỏi danh sách xếp hạng của từng truy vấn (leave-out):**
  1. chính sản phẩm của ảnh truy vấn;
  2. mọi sản phẩm **cùng sàn** (MW tính là một sàn) cùng model với nó, tức trang song sinh ở sàn chị em và các bản khác màu;
  3. mọi sản phẩm có ảnh **giống từng byte** với ảnh truy vấn (so sha256).

  Đáp án đúng chỉ gồm sản phẩm cùng model ở sàn khác mà không bị loại ở trên. Ảnh truy vấn vẫn nằm trong chỉ mục, nhưng sản phẩm của nó không bao giờ được tính, nên con số không thể đúng 100 % một cách hiển nhiên.
- **Số lượng:** 81 sản phẩm có cặp khác sàn → **81 truy vấn** (≥ 50, không thêm gì cho đủ số), 116 cặp truy vấn → đáp án. Theo loại: điện thoại 21, màn hình 15, laptop 15, máy tính bảng 13, tai nghe 10, đồng hồ 7. Theo sàn của ảnh truy vấn: CellphoneS 20, ĐMX 17, Phong Vũ 17, FPT 15, TGDĐ 12. Không có ảnh khác sàn nào trùng byte (0 cặp bị loại vì lý do 3). Tổng cộng 50 sản phẩm cùng sàn bị loại theo lý do 2.
- **Để người kiểm:** `evaluation/image_queries/catalogue_cross_shop_pairs.csv` có 116 dòng: tên hai bên, sàn, luật khớp (`code:…` / `name:…`), cột `identical_picture`. `catalogue_cross_shop_queries.csv` có 81 dòng: id ảnh truy vấn, sha256, đáp án, id bị loại. Tôi đã đọc cả 116 cặp và không thấy cặp nào sai. Cặp nới nhất là FPT 905 "Lenovo Gaming LOQ 15IRH11E Core 5": tên FPT không có mã máy, nên cả 3 mã máy CellphoneS của dòng 15IRH11E đều được tính là đáp án.
- **Giới hạn của bộ đo:** đây là ảnh của sàn (nền trắng, khung, logo), không phải ảnh người dùng chụp. Số đo trên ảnh chụp thật có thể cao hơn hoặc thấp hơn; chỉ biết khi nhóm thêm ảnh thật (`evaluation/image_queries/README.md`).

## 5. Cách đo, lệnh chạy lại

Chạy trong container dùng một lần trên mạng staging (image `carbonsense-staging-ranking-system`, mount worktree vào `/repo`, workdir `/repo/backend/services/ranking_system`, volume faiss chỉ đọc, thư mục đệm ảnh vào `/cache` chỉ đọc):

```
python -m evaluation.image_search_eval pairs    --manifest $R/rebuild_manifest.csv --out-dir $R
python -m evaluation.image_search_eval offline  --queries $R/queries.csv --out $R/hits_offline.csv
python -m evaluation.image_search_eval variants --queries $R/queries.csv --limit 40 --out $R/hits_variants.csv
python -m evaluation.image_search_eval api      --queries $R/queries.csv --cache-dir /cache --api http://staging-gateway:8000 --limit 40 --out $R/hits_api.csv
python -m evaluation.image_search_eval summary  $R/hits_*.csv --out $R/summary.json --run-date 2026-12-09
```
(`R=/repo/docs/research/data/2026-12-09/t17`)

- **Hit@k** = có ít nhất một đáp án trong k sản phẩm đầu, tính sau khi bỏ các id bị loại.
- **KTC 95 %**: bootstrap phân vị trên các truy vấn, 2.000 lần lấy mẫu lại, **seed 42** (`evaluation/metrics.py::bootstrap_ci`). Theo từng loại cũng tính như vậy.
- `offline`: tìm thẳng trong `images.faiss` (chế độ image) và gộp thêm `products.faiss` (chế độ both). Vector truy vấn là vector đã lưu của chính ảnh đó.
- `api`: gửi đúng tệp ảnh trong thư mục đệm tới `POST /query?limit=40` của gateway staging. Trước khi gửi, script kiểm sha256 của tệp khớp với ảnh đã index. Đây là đường mà trang Find dùng; khác duy nhất là trang Find vẽ lại ảnh ≤ 1024 px JPEG trước khi gửi.
- **Tái lập:** chạy lại `api` lần hai cho file kết quả giống hệt từng byte (`cmp hits_api.csv hits_api_rerun.csv`).

## 6. Kết quả (09/12/2026, seed 42, n = 81)

**Đường thật `POST /query` sau T17** (`hits_api.csv`):

| Loại | n | top-1 (KTC 95 %) | top-5 (KTC 95 %) |
|---|---|---|---|
| **Tất cả** | 81 | **19,8 %** (11,1–28,4) [16/81] | **44,4 %** (33,3–55,6) [36/81] |
| Tai nghe | 10 | 40,0 % (10,0–70,0) [4/10] | 60,0 % (30,0–90,0) [6/10] |
| Đồng hồ | 7 | 42,9 % (14,3–85,7) [3/7] | 57,1 % (14,3–85,7) [4/7] |
| Điện thoại | 21 | 23,8 % (4,8–42,9) [5/21] | 47,6 % (28,6–71,4) [10/21] |
| Máy tính bảng | 13 | 15,4 % (0,0–38,5) [2/13] | 23,1 % (0,0–46,2) [3/13] |
| Màn hình | 15 | 13,3 % (0,0–33,3) [2/15] | 73,3 % (53,3–93,3) [11/15] |
| Laptop | 15 | 0,0 % (0,0–0,0) [0/15] | 13,3 % (0,0–33,3) [2/15] |

Nhóm theo loại rất nhỏ (7–21 truy vấn), nên khoảng tin cậy rộng.

**So sánh (cùng 81 truy vấn):**

| Cách | top-1 | top-5 |
|---|---|---|
| `/query` **trước** T17 (id ảnh bị đọc thành id sản phẩm) | 0,0 % (0,0–0,0) | 2,5 % (0,0–6,2) |
| Ứng viên như `/query`, xếp bằng CatBoost 7 đặc trưng + RRF CO₂ (cách xếp trước T17 sau khi đã sửa id) | 3,7 % (0,0–8,6) | 22,2 % (13,6–30,9) |
| Ứng viên như `/query`, chỉ theo độ giống ảnh | 21,0 % (12,3–29,6) | 45,7 % (34,6–56,8) |
| Ứng viên như `/query`, độ giống ảnh + RRF CO₂ (w = 0,2) — **cách đang chạy** | 19,8 % (11,1–28,4) | 44,4 % (33,3–55,6) |
| Offline `index_type=image` | 21,0 % (12,3–29,6) | 45,7 % (34,6–56,8) |
| Offline `index_type=both` | 21,0 % (12,3–29,6) | 45,7 % (34,6–56,8) |

- **CatBoost với truy vấn ảnh:** mô hình được huấn luyện cho truy vấn chữ. Các đặc trưng khác (giá, điểm đánh giá, số ngày đổi trả…) lấn át độ giống ảnh: top-1 chỉ còn 3/81. Vì vậy truy vấn **chỉ có ảnh** nay lấy độ giống ảnh làm điểm liên quan, rồi vẫn gộp hạng CO₂ bằng RRF như mọi truy vấn khác (CO₂ chỉ phá thế gần hòa). So với xếp thuần theo ảnh, cách này mất 1 truy vấn ở top-1 (một màn hình), chênh lệch nằm trong sai số. Tôi giữ RRF CO₂ để nhất quán với thiết kế xếp hạng của dự án; nếu nhóm muốn bỏ thì chỉ cần sửa `_relevance`. Truy vấn có chữ (kể cả có ảnh kèm chữ) vẫn dùng CatBoost như cũ.
- **both = image:** điểm chữ–ảnh (cosine giữa vector ảnh và vector chữ CLIP) thấp hơn hẳn điểm ảnh–ảnh, nên gộp `products.faiss` không đổi thứ tự trên bộ này.
- **Vì sao thấp — phân tích 65 truy vấn trượt top-1** (`hits_api.csv` + bảng sản phẩm):
  - 59/65 lần, sản phẩm đứng đầu là **sản phẩm khác của cùng sàn với ảnh truy vấn**. Kiểu ảnh của từng sàn (nền, khung, logo, bố cục) lấn át hình dáng máy; CLIP xếp "ảnh cùng sàn" gần nhau.
  - 65/65 lần, sản phẩm đứng đầu đúng danh mục; 52/65 lần đúng hãng. Cái sai là model, không phải loại máy.
  - 7/81 truy vấn không có đáp án nào trong 40 kết quả đầu (sau khi loại).
  - Laptop kém nhất (0/15 ở top-1): ảnh laptop cùng hãng nhìn gần như giống hệt nhau, và các sàn chụp góc khác nhau.

## 7. Giao diện (đã kiểm trên staging bằng trình duyệt)

- Trang Find (`/search`): nút **ảnh** trong ô tìm, nhãn "Search with a photo" / "Tìm bằng ảnh", dùng được bằng bàn phím (là `<button>`, ô chọn tệp ẩn). Trên màn hình cảm ứng (`pointer: coarse`) có thêm nút **máy ảnh**, nhãn "Take a photo to search" / "Chụp ảnh để tìm", dùng `<input type="file" accept="image/*" capture="environment">`.
- Chọn ảnh xong: hiện ảnh xem trước, tên tệp, "24 closest products", câu giải thích cách xếp (độ giống ảnh CLIP, nhắc xem tên và cấu hình), nút **Clear photo / Bỏ ảnh**. Kết quả là thẻ Find bình thường (CO₂ book, so sánh). Nút "Inside the machine" không hiện, vì `/query` chưa trả `has_specs`. Gõ chữ rồi tìm thì bỏ ảnh.
- **Giới hạn kích thước:** tệp > 15 MB bị từ chối trước khi mở. Ảnh được vẽ lại trong trình duyệt, cạnh dài tối đa 1024 px, JPEG chất lượng 0,9; CLIP chỉ nhìn 224 × 224 px, nên không mất thông tin nó dùng. Nếu trình duyệt không vẽ lại được, tệp ≤ 1,4 MB được gửi nguyên. Gateway từ chối thân > 2.000.000 ký tự base64 (≈ 1,5 MB) với mã 413. Ảnh không đọc được cho 400. Giao diện báo "This image could not be read", còn lỗi máy chủ có nút Thử lại.
- Đo trên staging (Playwright, Chromium): ảnh PNG 750 × 750 sau khi vẽ lại gửi đi 79.576 ký tự base64; có kết quả sau 210–314 ms.
- Ảnh chụp màn hình (`docs/research/data/2026-12-09/t17/`):
  - `photo_search_bar_desktop.png`: ô tìm có nút ảnh.
  - `photo_search_results_desktop.png`: ảnh FPT "Tecno Spark 50" (truy vấn q791). Giao diện không loại gì, nên chính sản phẩm FPT 791 đứng 1; hai trang TGDĐ 19 và ĐMX 21, là đáp án trong bộ đo, đứng 2 và 3.
  - `photo_search_results_desktop_q710.png`: ảnh Phong Vũ "Lenovo LOQ 15IRX9" (q710). Trang CellphoneS 354 cùng mã máy đứng thứ 4 (thứ 3 sau khi loại chính nó), vào top-5 nhưng trượt top-1.
  - `photo_search_results_phone_vi.png`, `photo_search_results_phone_vi_q710.png`: iPhone 13, tiếng Việt, có nút máy ảnh.
  - `photo_search_bad_file.png`: chọn tệp .txt, hiện thông báo lỗi.

  Script: `playwright_photo.js`; kết quả đọc được: `playwright_q791.json`, `playwright_q710.json`.

## 8. Test

| Bộ | Trước | Sau | Mới |
|---|---|---|---|
| etl-worker (lệnh trong PROJECT_NOTES) | 115 | 122 | `test_rebuild_image_index.py` (7) |
| ranking_system | 37 | 60 | `test_image_search.py` (10: ánh xạ id, chế độ image/both/text, lỗi 400, xếp truy vấn ảnh), `test_image_eval.py` (13: quy tắc cùng model trên tên thật của 5 sàn, leave-out, phép tính hit@k và bootstrap trên số liệu giả nhỏ, không phải kết quả) |
| gateway | 5 | 8 | `test_query_image.py` (chuyển base64, 413, 400) |
| db-search | 75 | 77 | `test_query_image.py` |
| clip-provider | 2 | 5 | `test_images.py` (giữ đúng vị trí khi ảnh lỗi, base64 có tiền tố data:, ảnh hỏng → BadImage) |
| frontend `npm run test` | 99 | 115 | `PhotoSearch.test.jsx` (6: nút có nhãn trong ô tìm, nút máy ảnh chỉ trên màn cảm ứng, tệp → POST /query base64, xem trước + Bỏ ảnh, lỗi loại tệp, 413, Thử lại), `imageSearch.test.js` (10) |
| frontend `npx vitest run` | 155 | 171 | như trên |
| assistant | 59 | 59 | — |
| mcp-server | 17 | 17 | — |
| airflow/scrapers | 97 | 97 | — |
| scripts/tests (staging) | 32 | 32 | — |

Tất cả đều qua (chạy trong container dùng một lần từ image staging). `smoke_e2e.py` **không chạy**: script này tạo đơn thử và trang AI, tức là ghi vào database staging, mà nhiệm vụ này chỉ được ghi file chỉ mục ảnh.

## 9. Chưa làm / hạn chế

- **Chưa đạt > 90 %.** Kết quả thật là 19,8 % top-1 / 44,4 % top-5 trên ảnh của sàn khác. Hướng có thể thử (chưa làm, chưa đo):
  - cắt nền / khung của ảnh sàn trước khi mã hóa;
  - mô hình ảnh lớn hơn hoặc tinh chỉnh cho ảnh sản phẩm;
  - cho người dùng gõ thêm chữ cùng ảnh (đường ảnh + chữ đã có trong `/query`);
  - gom các trang cùng model thành một thẻ.
- **Chưa có ảnh người dùng chụp:** bộ đo hiện chỉ dùng ảnh của sàn. Thư mục và CSV cho ảnh của nhóm đã sẵn (`evaluation/image_queries/README.md`, `team_queries.csv` còn trống).
- Kết quả ảnh trên giao diện không có nút "Inside the machine" (`/query` chưa trả `has_specs`).
- `/query` không cho lọc theo danh mục / giá khi tìm bằng ảnh; khi đang ở chế độ ảnh, giao diện ẩn chip và menu sắp xếp.
- Nguồn: mô hình OpenCLIP ViT-B-32 `laion2b_s34b_b79k` (https://github.com/mlfoundations/open_clip, truy cập 09/12/2026) là mô hình dự án đã dùng từ trước; T17 không thêm hệ số hay tham số nào cần nguồn khác, ngoài RFC 9309 ở §3.
