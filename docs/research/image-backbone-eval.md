# Đánh giá offline các backbone ảnh có sẵn cho tìm kiếm bằng ảnh (ảnh → cùng sản phẩm)

Ngày chạy: 10/12/2026, máy GPU (RTX 5070 Ti, sm_120), chỉ offline. Không đổi dịch vụ đang chạy, không đụng `images.faiss` của web thật hay staging. Không dùng API trả phí.
Nhánh `feature/image-backbone-eval`. Khảo sát gốc: `docs/research/data/2026-12-10/pretrained-image-search-survey.md` (không commit). Báo cáo T17: [t17-image-search.md](t17-image-search.md).

**Kết quả chính.** Theo quy tắc chọn đăng ký trước (top-1 cao nhất), cấu hình tốt nhất là **B4 = Marqo-Ecommerce-L + cắt BiRefNet, gộp `max`**: top-1 **37,0 %** (KTC 95 % 27,2–46,9) và top-5 **72,8 %** (63,0–81,5), so với **21,0 %** (12,3–29,6) / **45,7 %** (34,6–56,8) của mô hình đang chạy (A0, OpenCLIP ViT-B-32). Mức tăng top-5 (+27,2 điểm, KTC cặp +13,6…+40,7, McNemar p 0,0005, Holm 0,016) **có ý nghĩa** theo quy tắc. Mức tăng top-1 (+16,0 điểm, KTC +3,7…+28,4) **không đạt** quy tắc vì p Holm = 0,44 (p thô 0,019, 38 phép so sánh). Phần lớn mức tăng đến từ **bước cắt BiRefNet**, không chỉ từ mô hình: cùng một mô hình, có cắt luôn tốt hơn không cắt ở top-5. Vẫn còn rất xa mục tiêu > 90 % của đề bài, và đây là ảnh sàn, không phải ảnh người dùng chụp.

## 1. Cách đo

- **Bộ truy vấn giữ nguyên T17:** 81 ảnh sàn → cùng model ở sàn khác, `evaluation/image_queries/catalogue_cross_shop_queries.csv` (giống từng byte với `queries.csv` của T17). Đáp án và danh sách loại trừ lấy từ CSV, không phụ thuộc embedding.
- **Chỉ mục:** mã hóa lại đủ 1.111 dòng của `rebuild_manifest.csv` T17 (983 tệp ảnh khác nhau, kiểm sha256 từng tệp) từ thư mục đệm `~/smart_latest/product_images/t17_cache/` (chỉ đọc). `IndexIDMap2(IndexFlatIP)` tìm chính xác, id = `image.id`, vector chuẩn hóa L2. Ảnh → sản phẩm lấy từ manifest. Sàn / tên sản phẩm (cho chỉ số chẩn đoán) xuất từ database staging bằng một câu `SELECT` chỉ đọc.
- **Truy vấn:** vector đã lưu của chính ảnh truy vấn, tìm trên toàn chỉ mục, gộp về sản phẩm, bỏ id bị loại, rồi tính hit@1 / hit@5. Vòng lặp này là `image_search_eval.offline_rows`, dùng chung với lệnh `offline` của T17 (nay có thêm `--image-only`).
- **Gộp ảnh của một sản phẩm:** `max` (đang dùng trong `image_hits.collapse_to_products`) và `mean`.
- **Thống kê:** `summarize()` của T17 (bootstrap phân vị 2.000 lần, seed 42), tổng và theo loại. So sánh cặp với A0-none-max trên cùng 81 truy vấn: hiệu top-k với bootstrap cặp (2.000 lần, seed 42) và McNemar chính xác hai phía; p hiệu chỉnh Holm trên toàn bộ các phép so sánh (2 × số cấu hình). Theo quy tắc đăng ký trước, một chênh lệch chỉ gọi là có ý nghĩa khi KTC của hiệu không chứa 0 **và** p Holm < 0,05.
- **Chẩn đoán:** tỉ lệ top-1 là sản phẩm **cùng sàn** với ảnh truy vấn (MW = ĐMX + TGDĐ), tỉ lệ top-1 **đúng hãng** (`brand_word`).
- **Thời gian mã hóa:** `forward` = thời gian GPU của tháp ảnh trên mỗi ảnh (batch 16–32, sau một lượt khởi động, có `cuda.synchronize`); `total` = cả đọc tệp, giải mã, tiền xử lý trên CPU. `total` phụ thuộc tải CPU của máy dùng chung (bước BiRefNet chạy trên CPU song song từ 13:50), nên chỉ `forward` so sánh được giữa các mô hình. **VRAM** = `torch.cuda.max_memory_allocated`, chỉ tháp ảnh, fp32.
- **Lưới cấu hình đăng ký trước khi chạy ứng viên nào:** `docs/research/data/2026-12-10/image-backbone-eval/PREREGISTRATION.md` (§5 bên dưới chép lại). Không dò trọng số / ngưỡng trên 81 truy vấn.

## 2. Kiểm đường ống (A0 = mô hình đang chạy)

- A0 (OpenCLIP ViT-B-32 `laion2b_s34b_b79k`) qua script mới: **top-1 21,0 % (12,3–29,6), top-5 45,7 % (34,6–56,8)**, đúng bằng số offline T17. Cả 81 truy vấn có hit@1 và hit@5 giống hệt `hits_offline.csv` T17.
- 1.111 vector A0 mã hóa trên GPU (fp32, tắt TF32) so với vector trong `images.faiss` của staging (clip-provider, CPU): cosine nhỏ nhất **1,000000**.
- Khác biệt duy nhất: thứ tự top-5 ở 35 truy vấn, chỉ giữa các sản phẩm **cùng điểm** (ảnh trùng byte ở cặp ĐMX/TGDĐ) hoặc ở hạng sâu (87 → 88). Lý do: staging dùng HNSW, script dùng tìm chính xác; thứ tự khi bằng điểm khác nhau.

## 3. Kết quả (10/12/2026, n = 81, seed 42)

| config | top-1 (95 % CI) | top-5 (95 % CI) | Δtop-1 vs baseline (95 % CI), McNemar p / Holm | Δtop-5 vs baseline (95 % CI), McNemar p / Holm | same-shop top-1 | right-brand top-1 | ms/picture GPU forward (total) | peak VRAM MiB |
|---|---|---|---|---|---|---|---|---|
| A0-none-max | 21.0 % (12.3–29.6) [17/81] | 45.7 % (34.6–56.8) [37/81] | baseline | baseline | 59/81 | 68/81 | 1.4 (11.5) | 443 |
| A0-none-mean | 24.7 % (16.0–34.6) [20/81] | 37.0 % (25.9–48.1) [30/81] | +3.7 (-4.9…+12.3), p 0.581 / 1.000 | -8.6 (-17.3…+0.0), p 0.092 / 1.000 | 53/81 | 67/81 | 1.4 (11.5) | 443 |
| A1-none-max | 23.5 % (13.6–33.3) [19/81] | 56.8 % (45.7–66.7) [46/81] | +2.5 (-7.4…+12.3), p 0.804 / 1.000 | +11.1 (+3.7…+18.5), p 0.012 / 0.293 | 57/81 | 78/81 | 20.7 (30.4) | 1697 |
| A1-none-mean | 25.9 % (16.0–35.8) [21/81] | 56.8 % (45.7–67.9) [46/81] | +4.9 (-4.9…+14.8), p 0.481 / 1.000 | +11.1 (+1.2…+21.0), p 0.064 / 1.000 | 51/81 | 75/81 | 20.7 (30.4) | 1697 |
| A2-none-max | 27.2 % (17.3–37.0) [22/81] | 69.1 % (59.3–79.0) [56/81] | +6.2 (-2.5…+14.8), p 0.267 / 1.000 | +23.5 (+13.6…+34.6), p 0.000 / 0.002 | 49/81 | 80/81 | 19.5 (110.4) | 1701 |
| A2-none-mean | 23.5 % (13.6–33.3) [19/81] | 63.0 % (53.1–72.8) [51/81] | +2.5 (-6.2…+12.3), p 0.791 / 1.000 | +17.3 (+7.4…+27.2), p 0.003 / 0.077 | 42/81 | 78/81 | 19.5 (110.4) | 1701 |
| A3-none-max | 21.0 % (12.3–30.9) [17/81] | 64.2 % (53.1–74.1) [52/81] | +0.0 (-7.4…+7.4), p 1.000 / 1.000 | +18.5 (+7.4…+29.6), p 0.003 / 0.077 | 53/81 | 78/81 | 36.3 (47.8) | 2306 |
| A3-none-mean | 27.2 % (17.3–37.0) [22/81] | 61.7 % (50.6–71.6) [50/81] | +6.2 (-2.5…+16.0), p 0.302 / 1.000 | +16.0 (+6.2…+27.2), p 0.007 / 0.194 | 42/81 | 76/81 | 36.3 (47.8) | 2306 |
| A4-none-max | 30.9 % (21.0–40.7) [25/81] | 61.7 % (50.6–71.6) [50/81] | +9.9 (+0.0…+19.8), p 0.096 / 1.000 | +16.0 (+4.9…+27.2), p 0.015 / 0.351 | 49/81 | 76/81 | 8.0 (18.6) | 1443 |
| A4-none-mean | 25.9 % (16.0–35.8) [21/81] | 64.2 % (53.1–74.1) [52/81] | +4.9 (-4.9…+14.8), p 0.454 / 1.000 | +18.5 (+6.2…+30.9), p 0.006 / 0.166 | 49/81 | 74/81 | 8.0 (18.6) | 1443 |
| B0-birefnet-max | 27.2 % (17.3–37.0) [22/81] | 61.7 % (50.6–71.6) [50/81] | +6.2 (-3.7…+17.3), p 0.359 / 1.000 | +16.0 (+4.9…+25.9), p 0.007 / 0.194 | 46/81 | 75/81 | 1.1 (16.4) | 443 |
| B0-birefnet-mean | 22.2 % (13.6–32.1) [18/81] | 53.1 % (42.0–64.2) [43/81] | +1.2 (-8.6…+11.1), p 1.000 / 1.000 | +7.4 (-3.7…+18.5), p 0.286 / 1.000 | 47/81 | 69/81 | 1.1 (16.4) | 443 |
| B1-birefnet-max | 30.9 % (21.0–42.0) [25/81] | 67.9 % (58.0–77.8) [55/81] | +9.9 (+0.0…+21.0), p 0.115 / 1.000 | +22.2 (+9.9…+34.6), p 0.001 / 0.028 | 46/81 | 81/81 | 20.7 (33.2) | 1697 |
| B1-birefnet-mean | 28.4 % (18.5–38.3) [23/81] | 60.5 % (49.4–71.6) [49/81] | +7.4 (-3.7…+18.5), p 0.286 / 1.000 | +14.8 (+3.7…+27.2), p 0.023 / 0.498 | 45/81 | 79/81 | 20.7 (33.2) | 1697 |
| B2-birefnet-max | 34.6 % (24.7–45.7) [28/81] | 72.8 % (63.0–81.5) [59/81] | +13.6 (+3.7…+24.7), p 0.027 / 0.559 | +27.2 (+16.0…+38.3), p 0.000 / 0.000 | 42/81 | 80/81 | 18.6 (32.7) | 1701 |
| B2-birefnet-mean | 24.7 % (16.0–34.6) [20/81] | 72.8 % (63.0–81.5) [59/81] | +3.7 (-7.4…+14.8), p 0.664 / 1.000 | +27.2 (+16.0…+38.3), p 0.000 / 0.001 | 45/81 | 78/81 | 18.6 (32.7) | 1701 |
| B3-birefnet-max | 32.1 % (22.2–43.2) [26/81] | 70.4 % (60.5–80.2) [57/81] | +11.1 (+1.2…+22.2), p 0.078 / 1.000 | +24.7 (+12.3…+37.0), p 0.001 / 0.017 | 44/81 | 79/81 | 36.4 (50.5) | 2306 |
| B3-birefnet-mean | 28.4 % (18.5–38.3) [23/81] | 76.5 % (67.9–85.2) [62/81] | +7.4 (-2.5…+18.5), p 0.263 / 1.000 | +30.9 (+19.8…+42.0), p 0.000 / 0.000 | 45/81 | 77/81 | 36.4 (50.5) | 2306 |
| B4-birefnet-max | 37.0 % (27.2–46.9) [30/81] | 72.8 % (63.0–81.5) [59/81] | +16.0 (+3.7…+28.4), p 0.019 / 0.441 | +27.2 (+13.6…+40.7), p 0.000 / 0.016 | 39/81 | 81/81 | 8.0 (21.2) | 1443 |
| B4-birefnet-mean | 24.7 % (14.8–34.6) [20/81] | 70.4 % (60.5–80.2) [57/81] | +3.7 (-7.4…+14.8), p 0.664 / 1.000 | +24.7 (+13.6…+35.8), p 0.000 / 0.006 | 45/81 | 79/81 | 8.0 (21.2) | 1443 |

Ký hiệu: A = ảnh gốc, B = cắt BiRefNet; `-max` / `-mean` = cách gộp ảnh của một sản phẩm. [đúng/tổng]. ms/ảnh: thời gian GPU của tháp ảnh (trong ngoặc: tổng gồm đọc tệp, cắt, tiền xử lý CPU; máy dùng chung nên chỉ để tham khảo). VRAM: `max_memory_allocated`, chỉ tháp ảnh, fp32, batch 16 (B-32: 32). Holm trên 38 phép so sánh.

### Theo loại: laptop và máy tính bảng

| config | category | n | top-1 (95 % CI) | top-5 (95 % CI) |
|---|---|---|---|---|
| A0-none-max | laptops | 15 | 0.0 % (0.0–0.0) [0/15] | 13.3 % (0.0–33.3) [2/15] |
| A0-none-max | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 23.1 % (0.0–46.2) [3/13] |
| A0-none-mean | laptops | 15 | 6.7 % (0.0–20.0) [1/15] | 13.3 % (0.0–33.3) [2/15] |
| A0-none-mean | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 15.4 % (0.0–38.5) [2/13] |
| A1-none-max | laptops | 15 | 13.3 % (0.0–33.3) [2/15] | 26.7 % (6.7–53.3) [4/15] |
| A1-none-max | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 46.2 % (23.1–76.9) [6/13] |
| A1-none-mean | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 46.7 % (20.0–73.3) [7/15] |
| A1-none-mean | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 23.1 % (0.0–46.2) [3/13] |
| A2-none-max | laptops | 15 | 6.7 % (0.0–20.0) [1/15] | 53.3 % (26.7–80.0) [8/15] |
| A2-none-max | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 46.2 % (23.1–76.9) [6/13] |
| A2-none-mean | laptops | 15 | 13.3 % (0.0–33.3) [2/15] | 40.0 % (13.3–66.7) [6/15] |
| A2-none-mean | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 53.8 % (30.8–76.9) [7/13] |
| A3-none-max | laptops | 15 | 0.0 % (0.0–0.0) [0/15] | 33.3 % (6.7–60.0) [5/15] |
| A3-none-max | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 53.8 % (30.8–76.9) [7/13] |
| A3-none-mean | laptops | 15 | 6.7 % (0.0–20.0) [1/15] | 40.0 % (13.3–66.7) [6/15] |
| A3-none-mean | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 61.5 % (30.8–84.6) [8/13] |
| A4-none-max | laptops | 15 | 6.7 % (0.0–20.0) [1/15] | 13.3 % (0.0–33.3) [2/15] |
| A4-none-max | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 38.5 % (15.4–61.5) [5/13] |
| A4-none-mean | laptops | 15 | 13.3 % (0.0–33.3) [2/15] | 46.7 % (20.0–73.3) [7/15] |
| A4-none-mean | tablets | 13 | 7.7 % (0.0–23.1) [1/13] | 38.5 % (15.4–61.5) [5/13] |
| B0-birefnet-max | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 80.0 % (60.0–100.0) [12/15] |
| B0-birefnet-max | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 23.1 % (0.0–46.2) [3/13] |
| B0-birefnet-mean | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 80.0 % (60.0–100.0) [12/15] |
| B0-birefnet-mean | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 7.7 % (0.0–23.1) [1/13] |
| B1-birefnet-max | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 80.0 % (60.0–100.0) [12/15] |
| B1-birefnet-max | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 30.8 % (7.7–53.8) [4/13] |
| B1-birefnet-mean | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 80.0 % (60.0–100.0) [12/15] |
| B1-birefnet-mean | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 15.4 % (0.0–38.5) [2/13] |
| B2-birefnet-max | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 80.0 % (60.0–100.0) [12/15] |
| B2-birefnet-max | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 46.2 % (23.1–76.9) [6/13] |
| B2-birefnet-mean | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 80.0 % (60.0–100.0) [12/15] |
| B2-birefnet-mean | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 38.5 % (15.4–61.5) [5/13] |
| B3-birefnet-max | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 86.7 % (66.7–100.0) [13/15] |
| B3-birefnet-max | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 76.9 % (53.8–100.0) [10/13] |
| B3-birefnet-mean | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 86.7 % (66.7–100.0) [13/15] |
| B3-birefnet-mean | tablets | 13 | 15.4 % (0.0–38.5) [2/13] | 69.2 % (46.2–92.3) [9/13] |
| B4-birefnet-max | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 66.7 % (46.7–93.3) [10/15] |
| B4-birefnet-max | tablets | 13 | 0.0 % (0.0–0.0) [0/13] | 38.5 % (15.4–61.5) [5/13] |
| B4-birefnet-mean | laptops | 15 | 20.0 % (0.0–40.0) [3/15] | 66.7 % (46.7–93.3) [10/15] |
| B4-birefnet-mean | tablets | 13 | 7.7 % (0.0–23.1) [1/13] | 23.1 % (0.0–46.2) [3/13] |

Bảng theo cả 6 loại: `allcat/compare.md` trong thư mục dữ liệu (chạy với `--all-categories`).

## 4. Đọc kết quả

- **Bước cắt BiRefNet là thay đổi lớn nhất.** Top-5 (gộp `max`) không cắt → có cắt: B-32 45,7 → 61,7 %; PE-Core-L 56,8 → 67,9 %; SigLIP2-L 69,1 → 72,8 %; SO400M 64,2 → 70,4 %; Marqo-L 61,7 → 72,8 %. Cắt bỏ nền, khung khuyến mãi, logo sàn — đúng thứ T17 thấy làm top-1 bị kéo về sản phẩm cùng sàn. Tỉ lệ top-1 cùng sàn giảm theo: A0 59/81 → B4 39/81.
- **Laptop:** top-5 0–53 % không cắt → 67–87 % có cắt (B-32 + cắt: 12/15). Top-1 laptop dừng ở 3/15 cho **mọi** cấu hình có cắt: các truy vấn trượt thường trả về một laptop cùng dòng (đúng hãng ở 79–81/81 truy vấn với các mô hình mới), khác cấu hình; ảnh không phân biệt được cấu hình RAM / CPU.
- **Máy tính bảng là loại khó nhất:** top-1 0–15 % ở mọi cấu hình (n = 13). Chỉ SO400M + cắt đưa top-5 lên 10/13 (76,9 %); B4 chỉ 5/13. Cấu hình thắng chung **không** thắng ở tablet.
- **Các mô hình mới khác nhau ít hơn độ rộng khoảng tin cậy.** B1–B4 có top-1 30,9–37,0 % và top-5 67,9–72,8 % (gộp max); khoảng tin cậy chồng lên nhau gần hết. Với n = 81, thứ hạng giữa SigLIP2-L, SO400M, Marqo-L **chưa phân định được**; chỉ khẳng định được "mô hình mới + cắt > B-32 không cắt" ở top-5.
- **`mean` không tốt hơn `max`** ở hầu hết cấu hình (ngoại lệ: B3 top-5 76,5 % với mean so với 70,4 % với max; A3 / A0 / A1 top-1). Không đổi mặc định `max`.
- **Đúng hãng:** 74–81/81 với mọi mô hình mới (A0: 68/81). Sai chủ yếu là đúng hãng, sai model.
- Toàn bộ 6 loại: `allcat/compare.md` trong thư mục dữ liệu (ví dụ B4: điện thoại top-1 10/21, đồng hồ 7/7, màn hình 9/15, tai nghe 1/10).

## 5. Lưới đăng ký trước và những gì đã chạy

| ID | Mô hình | none | birefnet | Ghi chú |
|---|---|---|---|---|
| A0 | OpenCLIP ViT-B-32 `laion2b_s34b_b79k` | chạy | chạy (B0) | baseline |
| A1 | PE-Core-L-14-336 `meta` | chạy | chạy (B1) | |
| A2 | ViT-L-16-SigLIP2-384 `webli` | chạy | chạy (B2) | |
| A3 | ViT-SO400M-14-SigLIP2-378 `webli` | chạy | chạy (B3) | tải chậm có giới hạn (70 phút) |
| A4 | Marqo-Ecommerce-L | chạy | chạy (B4) | dựng từ `open_clip_config.json` của repo (cùng revision) qua `--config-json`, không sửa code open_clip; chỉ tải tháp ảnh nên không đi qua chuỗi `hf-hub:` |

Cả 10 cấu hình × 2 cách gộp đều chạy, không bỏ ô nào của lưới. Mặt nạ BiRefNet: 983/983 ảnh có vùng vật thể ≥ 1 %, nên không ảnh nào phải dùng lại ảnh gốc (`cropped_pictures` = 983 ở mọi cấu hình B).

Ngoài lưới (đã ghi từ trước là không làm): OWLv2, LightGlue, cộng điểm hai mô hình, αQE, DINOv2/DINOv3 (DINOv3: người dùng chưa đồng ý giấy phép), Apple DFN và SuperPoint (giấy phép phi thương mại), phạt cùng sàn, OCR tên model (lý do trong khảo sát §3–4: ưu tiên thủ công, và đáp án in sẵn trên ảnh sàn).

## 6. Tái lập

- Mỗi cấu hình chạy **hai lần** vào hai thư mục; `cmp` cho thấy `vectors.npy` và file hits giống từng byte ở mọi cấu hình (§8).
- fp32, `torch.backends.cuda.matmul.allow_tf32 = cudnn.allow_tf32 = False`, `torch.use_deterministic_algorithms(True)`, `CUBLAS_WORKSPACE_CONFIG=:4096:8`, seed 42.
- Môi trường: Python 3.12.16 (venv dùng một lần), torch 2.13.0+cu130, open_clip_torch 3.3.0, faiss-cpu (phiên bản trong `embed.json`), onnxruntime 1.32.0 (CPU), Pillow 13.0.0, numpy 2.4.6.
- Tiền xử lý: đúng transform open_clip đăng ký cho (mô hình, tag) — ghi nguyên văn trong `embed.json` (`open_clip_transform`, `preprocess_cfg`). Kiến trúc dựng không trọng số, rồi nạp tensor `visual.*` với `strict=True` (thiếu / thừa một tensor là dừng).
- **Trọng số, khóa theo commit HF:**

| Cấu hình | Repo HF @ revision | Tệp | Byte tháp ảnh | sha256 tệp dùng | Giấy phép |
|---|---|---|---|---|---|
| A0/B0 | `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` (tệp đầy đủ từ cache clip-provider staging) | `open_clip_model.safetensors` | cả tệp 605.143.316 | `ac4f8c4b88af6d963118cbf40ad93176d092abbedfcb752601ae1866352656e6` | MIT |
| A1/B1 | `timm/PE-Core-L-14-336` @ `8eff41b3f687e50a323662c2dda5eb3588c6dd35` | `open_clip_model.safetensors` (chỉ `visual.*`) | 1.268.609.024 | `ee6eb94a05d07072b422fef5ebd07b8a9db03d5a9ae96ab3fd7a8d60d76862bd` | Apache-2.0 |
| A2/B2 | `timm/ViT-L-16-SigLIP2-384` @ `31b4df0bbf802888308ad91850c388b2870ef922` | idem | 1.265.135.616 | `78641ebc8fb6ef152da76fe1dbed33ae48fc8a6b7cebcae916fdd3a143bb3cc3` | Apache-2.0 |
| A3/B3 | `timm/ViT-SO400M-14-SigLIP2-378` @ `93e0e6ad1063507a7777d0b570292a29a3d94c5f` | idem | 1.712.902.400 | `63a68dfe22441a9dc76a5e337f4428b9f6bc36354575162b42f63c0549100fba` | Apache-2.0 |
| A4/B4 | `Marqo/marqo-ecommerce-embeddings-L` @ `92e3b2606e34fe9a91b732229689e9fb9d422929` | idem + `open_clip_config.json` | 1.263.824.896 | `7404549ee3bf8f0f5591af6db09736580d3349e524fb4a6e707ead6814d7c4e0` | Apache-2.0 |
| Mặt nạ | rembg release `v0.0.0` `BiRefNet-general-epoch_244.onnx` | — | 972 MB | md5 `7a35a0141cbbc80de11d9c9a28f52697`, sha256 `58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c` | MIT (BiRefNet) |

- **Chỉ tải tháp ảnh.** Đường mạng của máy GPU chậm và chung với web thật. `fetch-visual` đọc header safetensors rồi tải đúng khối byte `visual.*` bằng HTTP Range (tháp chữ không cần để mã hóa ảnh). sha256 của tệp tháp ảnh ghi trong `<tên>.json` cạnh tệp và trong `embed.json`. B-32 lấy nguyên tệp từ cache của clip-provider staging (sha256 `ac4f8c4b…56e6`, trùng LFS oid trên HF).
- **Giới hạn băng thông:** lúc đầu tải song song 16 kết nối làm Wi-Fi của máy bão hòa (ping 8.8.8.8 trung bình 2,6 s, web thật chậm). Từ 12:40 mọi lần tải chạy **một tệp một lúc, 2 kết nối, ≤ 400 KiB/s** (`--workers 2 --max-kbps 400`, có test); sau mỗi lần tải, `ping -c 10 1.1.1.1` trung bình 35–56 ms (sau SO400M 15:58: 39 ms; sau Marqo-L 16:51: 39 ms). SO400M (1,71 GB) mất 70 phút, Marqo-L (1,26 GB) 52 phút.

Lệnh (venv dùng một lần, thư mục `backend/services/ranking_system`, `D=docs/research/data/2026-12-10/image-backbone-eval`, `H=/home/gigabyte/hf_cache_carbonsense`):

```
python -m evaluation.image_backbone_eval fetch-visual --repo timm/PE-Core-L-14-336 --revision 8eff41b3f687e50a323662c2dda5eb3588c6dd35 --out $H/visual/PE-Core-L-14-336.safetensors --workers 2 --max-kbps 400
python -m evaluation.image_backbone_eval fetch --url https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-epoch_244.onnx --out $H/u2net/birefnet-general.onnx --workers 2 --chunk-mib 16 --max-kbps 400
python -m evaluation.image_backbone_eval fetch-visual --repo Marqo/marqo-ecommerce-embeddings-L --revision 92e3b2606e34fe9a91b732229689e9fb9d422929 --out $H/visual/marqo-ecommerce-embeddings-L.safetensors --workers 2 --max-kbps 400   # + open_clip_config.json cùng revision
python -m evaluation.image_backbone_eval masks --manifest $D/inputs/rebuild_manifest.csv --cache-dir ~/smart_latest/product_images/t17_cache --model-file $H/u2net/birefnet-general.onnx --providers CPUExecutionProvider --out-dir $D/masks
python -m evaluation.image_backbone_eval embed --manifest $D/inputs/rebuild_manifest.csv --cache-dir ~/smart_latest/product_images/t17_cache --model PE-Core-L-14-336 --pretrained meta --weights $H/visual/PE-Core-L-14-336.safetensors [--preprocess birefnet --mask-dir $D/masks] --out-dir $D/emb/A1-none/run1
#   Marqo-L: --model marqo-ecommerce-embeddings-L --weights $H/visual/marqo-ecommerce-embeddings-L.safetensors --config-json $H/visual/marqo-ecommerce-embeddings-L.open_clip_config.json
python -m evaluation.image_backbone_eval search --manifest $D/inputs/rebuild_manifest.csv --embeddings A1-none=$D/emb/A1-none/run1 --out $D/hits/A1-none.run1.csv
python -m evaluation.image_backbone_eval compare $D/hits/*.run1.csv --baseline A0-none-max --products $D/inputs/products.csv --embeddings A0-none=$D/emb/A0-none/run1 ... --out $D/compare.json
```

## 7. Đề xuất triển khai (chưa làm; chỉ là đánh giá)

Chưa triển khai: web thật đang đóng băng (07/12/2026) và mức tăng top-1 chưa đạt quy tắc ý nghĩa. Nếu sau này chọn triển khai cấu hình thắng (hoặc SigLIP2-L + cắt, gần bằng, có tháp chữ đa ngôn ngữ), cần:

1. (Xem §9: chỉ cần cắt phía chỉ mục.) **clip-provider** (`open_clip_functions.py`): đổi `create_model_and_transforms('ViT-B-32', 'laion2b_s34b_b79k')` sang mô hình mới, tải **cả tệp** (cả tháp chữ; Marqo-L dùng `hf-hub:Marqo/marqo-ecommerce-embeddings-L`), khóa revision. Thêm bước cắt BiRefNet trước `_preprocess` cho **cả** ảnh lúc dựng chỉ mục **và** ảnh truy vấn (cắt một phía thì vector không còn cùng phân phối).
2. **Chi phí bước cắt:** BiRefNet-general 1024 × 1024 mất **7,8 s/ảnh trên CPU** ở đây (máy dùng chung, tải ~33 trên 32 luồng), quá chậm cho một truy vấn trực tiếp. Cần onnxruntime-gpu (tải thêm thư viện CUDA 12) hoặc một mô hình mặt nạ nhỏ hơn, và phải đo lại; chưa đo.
3. **Mã hóa ảnh:** tháp ảnh Marqo-L 8,0 ms/ảnh GPU fp32, 1,4 GB VRAM (B-32: 1,4 ms, 0,4 GB). clip-provider hiện chạy CPU; thời gian CPU của tháp mới **chưa đo**.
4. **Chiều vector 512 → 1024** (SO400M: 1152): `EMBED_DIM` ghi cứng trong `etl-worker/data/process/data_loader.py` và `tools/rebuild_image_index.py`. Dựng lại `images.faiss` bằng `rebuild_image_index.py` (sao lưu trước, quy tắc 12), rồi chạy lại `image_search_eval.py api` qua `POST /query`.
5. **Tháp chữ và `products.faiss`:** `ranking_system/product_searcher.py` dùng **một** vector truy vấn cho cả hai chỉ mục (chế độ `both`, và truy vấn chữ cũng tìm trong `images.faiss`). Đổi tháp ảnh nghĩa là phải chọn:
   - (a) đổi luôn tháp chữ của cùng mô hình và mã hóa lại toàn bộ `products.faiss` → tìm bằng chữ thay đổi, phải đo lại bộ đánh giá chữ (CatBoost / RRF đã học trên điểm B-32); hoặc
   - (b) lai: giữ B-32 cho chữ và `products.faiss`, dùng mô hình mới chỉ cho tìm bằng ảnh với một chỉ mục ảnh riêng → cần sửa code (truy vấn ảnh chỉ tìm chỉ mục mới; bỏ hoặc giữ một `images.faiss` B-32 cho truy vấn chữ → ảnh). Không còn chế độ `both` chéo giữa ảnh mới và chữ cũ.
6. Trước khi triển khai nên có **ảnh chụp thật** (`team_queries.csv`) để đo lại; số ở đây là ảnh sàn.

## 8. Kết quả thô, test, giới hạn

- Thư mục dữ liệu (không commit): `docs/research/data/2026-12-10/image-backbone-eval/` — `PREREGISTRATION.md`, `inputs/` (bản sao T17 + `products.csv`, `SHA256SUMS`), `masks/` (+ `masks.json`), `emb/<cấu hình>/run{1,2}/` (`vectors.npy`, `ids.npy`, `index.faiss`, `embed.json`), `hits/*.run{1,2}.csv`, `compare.json` / `compare.md` (laptop + tablet), `allcat/compare.{json,md}` (6 loại), `cmp.txt` (40/40 tệp giống từng byte giữa run1 và run2; `compare` chạy trên file run2 cho JSON y hệt).
- Test mới: `backend/services/ranking_system/test_image_backbone_eval.py` (24 test; 7 test của §9: vector truy vấn lấy từ bộ khác, cùng bộ hai phía = đối xứng, báo lỗi rõ khi lệch id / thứ tự / chiều / mô hình / id trong `index.faiss`, CLI `--query-emb/--index-emb/--label`, phần mức tăng còn giữ, `compare-pairs` Holm theo họ. 17 test cũ: `offline_rows` có / không `products.faiss`, cờ `--image-only`, gộp mean, hộp cắt BiRefNet, nền trắng vuông, McNemar, Holm, bootstrap cặp, chẩn đoán cùng sàn / đúng hãng, `compare`, tách khối `visual.*` khỏi header safetensors, tải theo đoạn có nối lại khi rớt mạng, giới hạn tốc độ, cột thời gian GPU trong bảng Markdown). Bộ `ranking_system`: 77 test pass (trong image `carbonsense-staging-ranking-system`, trước đây 60). Sau §9 (10/12/2026): 128 pass (121 trước đó), lệnh ở `PROJECT_NOTES.md` §9, image staging + pytest / scikit-learn chép từ venv vào một thư mục mount riêng (image không có sẵn; không tải).
- **Giới hạn:**
  - n = 81, mỗi loại 7–21 truy vấn: khoảng tin cậy rộng.
  - Ảnh truy vấn là **ảnh sàn**, không phải ảnh người dùng chụp. Bước cắt và mô hình mới có thể cho kết quả khác trên ảnh chụp thật; cần `team_queries.csv` (vẫn trống).
  - Số đo offline: chưa đo qua `POST /query` (trang Find vẽ lại ảnh ≤ 1024 px JPEG).
  - BiRefNet chạy trên CPU (onnxruntime GPU cho CUDA 13 cần tải thêm thư viện CUDA 12 lớn; không tải vì băng thông). Mặt nạ: **7,8 s/ảnh** trên CPU (983 ảnh trong 2 giờ 8 phút, `masks.json`, máy dùng chung), tính trước một lần nên **không** nằm trong cột ms/ảnh của §3; cột đó chỉ gồm việc dán nền trắng và cắt.

## 9. Cắt nền chỉ phía chỉ mục (Option 1): ảnh truy vấn không cắt

Câu hỏi: BiRefNet mất 7,8 s/ảnh trên CPU, quá chậm cho ảnh người dùng tải lên. Nếu chỉ cắt ảnh **catalogue** (một lần, lúc dựng chỉ mục) và để ảnh truy vấn **nguyên**, giữ được bao nhiêu mức tăng?

**Cách đo (10/12/2026, chỉ offline, CPU, không tải gì, không mã hóa lại, không tính mặt nạ mới).** Đăng ký trước khi tính số nào: `PREREGISTRATION-asymmetric.md` cạnh `PREREGISTRATION.md`. Dùng lại vector đã có của §3: vector truy vấn lấy từ bộ `A{m}-none/run1`, chỉ mục từ bộ `B{m}-birefnet/run1` của **cùng** mô hình (cùng không gian vector). Cấu hình **C{m}** = truy vấn không cắt, chỉ mục cắt (Option 1); **D{m}** = ngược lại (truy vấn cắt, chỉ mục không cắt), chỉ để đủ bảng. Gộp `max`. Vòng truy vấn, đáp án, loại trừ không đổi (`offline_rows`). Script kiểm trước khi tìm: `ids.npy` hai bộ giống hệt (cùng id, cùng thứ tự, không trùng), id trong `index.faiss` khớp `ids.npy`, cùng chiều, `embed.json` cùng mô hình / tag / sha256 trọng số; sai một điều là dừng. Kiểm đường ống: chạy đường bất đối xứng với cùng một bộ hai phía (A0/A0, B4/B4) cho ra file hits giống hệt §3.

Thống kê: `summarize()` (bootstrap 2.000, seed 42); họ chính (Holm trên 40 phép): C{m}, D{m} so với A0-none-max và với B{m}-birefnet-max; họ phụ (Holm trên 10): C{m} so với A{m}-none-max (cùng mô hình, không cắt gì). Quy tắc ý nghĩa như §3. Option 1 "giữ được mức tăng" cho một mô hình nếu C{m} so với A0 có ý nghĩa ở top-5. Không đọc "khác biệt không có ý nghĩa" so với B{m} là "tương đương" (n = 81).

### Kết quả (n = 81)

| Mô hình | truy vấn / chỉ mục | top-1 (95 % CI) | top-5 (95 % CI) | Δtop-5 vs A0, p Holm | Δtop-1 vs A0, p Holm | cùng sàn top-1 |
|---|---|---|---|---|---|---|
| B-32 | gốc / gốc (A0) | 21,0 % (12,3–29,6) | 45,7 % (34,6–56,8) | baseline | baseline | 59/81 |
| B-32 | cắt / cắt (B0) | 27,2 % (17,3–37,0) | 61,7 % (50,6–71,6) | +16,0 (+4,9…+25,9), 0,194 ¹ | +6,2, 1,000 ¹ | 46/81 |
| B-32 | **gốc / cắt (C0)** | 30,9 % (21,0–40,7) | 61,7 % (50,6–71,6) | +16,0 (+6,2…+25,9), 0,128 | +9,9 (+0,0…+21,0), 1,000 | 40/81 |
| B-32 | cắt / gốc (D0) | 34,6 % (24,7–45,7) | 56,8 % (45,7–67,9) | +11,1 (+2,5…+19,8), 0,773 | +13,6 (+3,7…+23,5), 0,318 | 38/81 |
| PE-Core-L | gốc / cắt (C1) | 37,0 % (25,9–48,1) | 61,7 % (51,9–72,8) | +16,0 (+6,2…+25,9), 0,128 | +16,0 (+6,2…+25,9), 0,128 | 43/81 |
| PE-Core-L | cắt / cắt (B1) | 30,9 % (21,0–42,0) | 67,9 % (58,0–77,8) | | | 46/81 |
| SigLIP2-L | **gốc / cắt (C2)** | 34,6 % (24,7–45,7) | 75,3 % (65,4–84,0) | **+29,6 (+19,8…+40,7), 0,000** | +13,6 (+4,9…+23,5), 0,318 | 38/81 |
| SigLIP2-L | cắt / cắt (B2) | 34,6 % (24,7–45,7) | 72,8 % (63,0–81,5) | | | 42/81 |
| SO400M | **gốc / cắt (C3)** | 42,0 % (32,1–53,1) | 74,1 % (64,2–82,7) | **+28,4 (+17,3…+39,5), 0,001** | **+21,0 (+11,1…+32,1), 0,016** | 38/81 |
| SO400M | cắt / cắt (B3) | 32,1 % (22,2–43,2) | 70,4 % (60,5–80,2) | | | 44/81 |
| Marqo-L | gốc / gốc (A4) | 30,9 % (21,0–40,7) | 61,7 % (50,6–71,6) | | | 49/81 |
| Marqo-L | cắt / cắt (B4) | 37,0 % (27,2–46,9) | 72,8 % (63,0–81,5) | +27,2, 0,016 ¹ | +16,0, 0,441 ¹ | 39/81 |
| Marqo-L | **gốc / cắt (C4)** | 42,0 % (32,1–53,1) | 71,6 % (61,7–81,5) | **+25,9 (+13,6…+37,0), 0,004** | **+21,0 (+11,1…+32,1), 0,016** | 35/81 |
| Marqo-L | cắt / gốc (D4) | 43,2 % (32,1–53,1) | 72,8 % (61,7–81,5) | +27,2 (+13,6…+40,7), 0,007 | +22,2 (+9,9…+33,3), 0,027 | 25/81 |

¹ p Holm của lưới §3 (38 phép), không thuộc họ mới. Đầy đủ (D1–D3, các cặp so với B{m}, họ phụ, cả 6 loại): `asym/compare.run1.md`, `asym/compare_allcat.run1.md` trong thư mục dữ liệu.

**So với đối xứng cùng mô hình (C{m} − B{m}):** top-1 B-32 +3,7, PE-Core +6,2, SigLIP2-L 0,0, SO400M +9,9, Marqo-L +4,9; top-5 0,0 / −6,2 / +2,5 / +3,7 / −1,2 điểm. **Không** cặp nào có ý nghĩa (p Holm 0,49–1,00), theo cả hai chiều.

**Phần mức tăng đối xứng còn giữ** = (C − A gốc) / (B − A gốc), cùng mô hình: top-5 B-32 100 %, PE-Core 44 %, SigLIP2-L 167 % (khoảng cách chỉ 3 truy vấn, không ổn định), SO400M 160 %, Marqo-L 89 %; top-1 100–189 % (C cao hơn hoặc bằng B ở cả 5 mô hình). Marqo-L so với A0: top-5 95 %, top-1 131 %.

**Theo loại (C, top-1 / top-5):** laptop B-32 7/15 / 12/15 (B0: 3/15 / 12/15), Marqo-L 4/15 / 8/15 (B4: 3/15 / 10/15), SO400M 3/15 / 10/15 (B3: 3/15 / 13/15); tablet B-32 0/13 / 3/13, Marqo-L 0/13 / 5/13 (= B4), SO400M 4/13 / 10/13 (B3: 2/13 / 10/13), SigLIP2-L 2/13 / 8/13 (B2: 2/13 / 6/13).

**Đọc kết quả.**
- Option 1 **giữ gần hết hoặc toàn bộ** mức tăng top-5 của cắt đối xứng ở 4/5 mô hình (ngoại lệ PE-Core-L: 44 %), và top-1 **không giảm** ở mô hình nào. Theo quy tắc đăng ký trước, Option 1 "giữ được mức tăng" với SigLIP2-L, SO400M và Marqo-L (top-5 so với A0 có ý nghĩa). Với B-32, top-5 bằng đúng cắt đối xứng (61,7 %), KTC cặp không chứa 0 nhưng p Holm 0,128 (40 phép) nên không đạt quy tắc trong họ chính (trong họ phụ C0 vs A0: p Holm 0,035); B0 đối xứng cũng không đạt ở §3 (0,194).
- Lần đầu có **mức tăng top-1 đạt quy tắc**: C3 và C4 +21,0 điểm so với A0 (KTC +11,1…+32,1, p Holm 0,016). Cần thận trọng: đây là phép so sánh mới thêm sau khi đã thấy kết quả §3, dù đã đăng ký trước khi tính.
- Vì sao bất đối xứng không thua (đôi khi hơn) đối xứng ở top-1: **chưa kiểm**. Một giả thuyết: khi cả hai phía đều cắt nền trắng, ảnh của các sản phẩm cùng dòng (khác cấu hình) giống nhau hơn; và khung / băng rôn của sàn trên ảnh truy vấn không còn khớp với ảnh cùng sàn trong chỉ mục đã cắt (top-1 cùng sàn giảm thêm: C4 35/81, B4 39/81, A0 59/81).
- **Giới hạn quan trọng:** ảnh truy vấn ở đây là **ảnh sàn** (có băng rôn, logo sàn), không phải ảnh người dùng chụp (nền thật, ánh sáng, góc chụp). Ảnh chụp thật để nguyên nền có thể cho kết quả khác; cần `team_queries.csv` (vẫn trống) trước khi kết luận cho người dùng thật.

**Tái lập.** Mỗi cấu hình C/D chạy hai lần; `asym/cmp.txt`: 10/10 file hits và 2/2 JSON so sánh giống từng byte giữa run1 và run2. Lệnh (cùng `D`, thư mục `backend/services/ranking_system`):

```
python -m evaluation.image_backbone_eval search --manifest $D/inputs/rebuild_manifest.csv --queries $D/inputs/queries.csv --query-emb $D/emb/A4-none/run1 --index-emb $D/emb/B4-birefnet/run1 --label C4-qnone-ibiref --aggregations max --out $D/asym/hits/C4.run1.csv
python -m evaluation.image_backbone_eval compare-pairs $D/hits/A*.run1.csv $D/hits/B*.run1.csv $D/asym/hits/*.run1.csv --queries $D/inputs/queries.csv --products $D/inputs/products.csv --family "primary=C4-qnone-ibiref-max:A0-none-max,C4-qnone-ibiref-max:B4-birefnet-max,..." --family "secondary=C4-qnone-ibiref-max:A4-none-max,..." --retention C4-qnone-ibiref-max:A4-none-max:B4-birefnet-max ... --out $D/asym/compare.run1.json
```

### Thời gian mã hóa ảnh truy vấn trên CPU (đường không cắt)

Đo 10/12/2026 ~17:28–17:40, máy GPU dùng chung (AMD Ryzen 9 9950X3D, 32 luồng; `uptime` load 1 phút 6,5–9,4 trong lúc đo), **không** dùng GPU (`CUDA_VISIBLE_DEVICES=""`), torch 2.13.0 fp32, trọng số cục bộ đã có. Mỗi ảnh: mở tệp + transform open_clip + tháp ảnh + chuẩn hóa L2, batch 1, 81 ảnh truy vấn, 3 lượt sau khởi động. Script và JSON: `asym/latency/` trong thư mục dữ liệu. Chỉ là phần mã hóa; chưa gồm mạng, giải base64, FAISS, CSDL.

| Tháp ảnh | luồng torch | trung vị ms/ảnh (3 lượt) | p90 ms/ảnh | lần gọi đầu sau khi nạp (ms) | nạp trọng số (s) |
|---|---|---|---|---|---|
| B-32 | 4 (mặc định clip-provider `TORCH_NUM_THREADS`) | 46,6 / 46,0 / 47,2 | 61–62 | 48–126 | 1,9–2,0 |
| B-32 | 8 | 37,1 / 35,8 / 35,7 | 53–56 | 41 | 1,9 |
| Marqo-L (256 px) | 4 | 491,2 / 495,5 / 492,9 | 519–523 | 484–506 | 5,5–5,6 |
| Marqo-L (256 px) | 8 | 280,8 / 267,4 / 281,5 | 316–329 | 285 | 5,3 |

So với đường đang chạy: tìm bằng ảnh B-32 trên web thật 0,11 s khi đã ấm (cả chuỗi), 4,7 s ở lần gọi đầu sau khởi động lại (số do người dùng cung cấp, không đo lại ở đây). Marqo-L trên CPU thêm khoảng 0,45 s (4 luồng) hoặc 0,24 s (8 luồng) mỗi truy vấn so với B-32; vẫn nhỏ hơn rất nhiều so với 7,8 s của BiRefNet. Chưa đo trên GPU (GPU đang dùng cho đo khác).

### Đề xuất

- Nếu triển khai cắt nền: **chỉ cắt phía chỉ mục** (mặt nạ BiRefNet tính một lần khi dựng `images.faiss`, ~2 giờ CPU cho 983 ảnh), ảnh người dùng để nguyên → không thêm độ trễ lúc truy vấn. Điều này thay cho mục 1–2 của §7 (cắt cả hai phía).
- Bước rẻ nhất: **B-32 + chỉ mục cắt (C0)**: top-5 61,7 % như cắt đối xứng, không đổi mô hình / chiều vector / `products.faiss`, độ trễ truy vấn không đổi. Chỉ cần dựng lại `images.faiss` với ảnh đã cắt.
- Bước tốt hơn: Marqo-L (hoặc SO400M / SigLIP2-L, khác nhau trong KTC) + chỉ mục cắt: top-1 42,0 %, top-5 71,6 %, nhưng thêm ~0,25–0,5 s CPU mỗi truy vấn và các thay đổi của §7 mục 3–5.
- Cả hai chỉ làm sau khi bỏ đóng băng, và nên đo lại trên ảnh chụp thật trước.

## Nguồn (truy cập 10/12/2026)

- OpenCLIP: https://github.com/mlfoundations/open_clip (MIT; `src/open_clip/pretrained.py`, `model_configs/`).
- OpenCLIP ViT-B-32 laion2B: https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K (MIT).
- Perception Encoder: https://huggingface.co/facebook/PE-Core-L14-336 ; https://huggingface.co/timm/PE-Core-L-14-336 ; https://github.com/facebookresearch/perception_models (Apache-2.0).
- SigLIP 2: https://huggingface.co/timm/ViT-L-16-SigLIP2-384 ; https://huggingface.co/timm/ViT-SO400M-14-SigLIP2-378 ; https://huggingface.co/google/siglip2-so400m-patch14-384 (Apache-2.0).
- Marqo-Ecommerce-L: https://huggingface.co/Marqo/marqo-ecommerce-embeddings-L (Apache-2.0, HF API `cardData.license = apache-2.0`, không gated) ; https://github.com/marqo-ai/marqo-ecommerce-embeddings.
- BiRefNet: https://github.com/ZhengPeng7/BiRefNet (MIT). Tệp ONNX: https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-epoch_244.onnx ; rembg https://github.com/danielgatis/rembg (MIT; mô hình mặc định `bria-rmbg` cần hợp đồng thương mại nên không dùng).
- Khảo sát chọn ứng viên (ILIAS, Visual Product Search Benchmark, UnED…): `docs/research/data/2026-12-10/pretrained-image-search-survey.md` (không commit) — ILIAS https://arxiv.org/abs/2502.11748 ; https://arxiv.org/html/2603.17186v1.
