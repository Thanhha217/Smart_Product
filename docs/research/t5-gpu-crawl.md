# T5 — lần cào thật đầu tiên trên máy GPU (07/12/2026)

Stack staging riêng (`~/smart_latest`, project `carbonsense-staging`, database và FAISS riêng). Web đang chấm thi không bị đụng: danh sách container thật trước và sau giống nhau (xem [deploy/run-staging.md](../deploy/run-staging.md)).

Số liệu gốc: [data/2026-12-07/t5-gpu/](data/2026-12-07/t5-gpu/). Bản sao lưu database staging sau khi cào: `data/backups/2026-12-07_staging_after_t5.dump` (không commit; 297 KB).

## Lệnh

```bash
CRAWL_ARGS="-s MAX_ITEMS_PER_CATEGORY=30" docker compose -f docker-compose.staging.yml --profile crawl run --rm --build crawler
```
Tối đa 30 sản phẩm khác nhau cho mỗi loại, mỗi sàn (`CategoryCapPipeline`); robots.txt và độ trễ từng sàn giữ nguyên. Bắt đầu 08:40 UTC; database đã có 72 sản phẩm của lần chạy thử 04:34 UTC (`CLOSESPIDER_ITEMCOUNT=5`), nên vài ô ra 31.

## Crawler (`2026-12-07T084028Z_summary.txt`)

| Sàn | Tin gửi | Kết thúc | Thời gian |
|---|---|---|---|
| FPT Shop | 180 | đủ 6 loại (`category_cap`) | 20 phút |
| CellphoneS | 145 | hết trang tìm (`finished`) | 5 phút |
| Điện Máy Xanh | 180 | `category_cap` | 25 phút |
| Thế Giới Di Động | 184 | `category_cap` | 2 giờ 3 phút (Crawl-delay 5 s/trang) |
| Phong Vũ | 126 | `finished` | 38 phút |

## Database staging (`counts.txt`, `images.txt`)

**789 sản phẩm** (mục tiêu 500–1.000). 32 tin bị bỏ vì sàn không ghi giá (`skipped_no_price.txt`; log `Skipped (no price on the shop page)`), không lưu giá 0. Không tin nào bị bỏ vì lỗi (`errors.txt` rỗng).

| Loại | Sản phẩm | Có ảnh | Số ảnh |
|---|---|---|---|
| Màn hình | 152 | 152 | 214 |
| Laptop | 134 | 134 | 178 |
| Tai nghe | 133 | 133 | 192 |
| Điện thoại | 131 | 131 | 173 |
| Đồng hồ | 122 | 122 | 182 |
| Máy tính bảng | 113 | 113 | 146 |
| Chưa phân loại (TGDĐ) | 4 | 4 | 4 |

| Sàn | Sản phẩm | Có giá | Có CO₂ | Có điểm đánh giá | Có mô tả |
|---|---|---|---|---|---|
| Thế Giới Di Động | 185 | 185 | 181 | 184 | 185 |
| FPT Shop | 181 | 181 | 181 | 86 | 178 |
| Điện Máy Xanh | 180 | 180 | 180 | 180 | 180 |
| CellphoneS | 126 | 126 | 126 | 58 | 126 |
| Phong Vũ | 117 | 117 | 117 | 1 | 117 |
| **Tổng** | **789** | **789 (100 %)** | **785 (99,5 %)** | **509 (64,5 %)** | **786 (99,6 %)** |

Sản phẩm chưa có điểm đánh giá lưu NULL (không phải 0 sao). FAISS: `products.faiss` 789 vector, `images.faiss` 722.

## So với database đang phục vụ web (audit chỉ đọc 07/12/2026 02:43 UTC, [data/2026-12-07/t4-gpu/before.json](data/2026-12-07/t4-gpu/before.json))

Hai bộ dữ liệu khác nhau (bản cũ cào trước 12/2026, chưa dọn; bản mới cào 07/12/2026), nên đây là so sánh chất lượng, không phải "trước/sau" trên cùng sản phẩm.

| | Database web hiện tại | Staging sau T5 |
|---|---|---|
| Sản phẩm | 14.130 | 789 |
| Không có giá | 47,7 % (giá 0) | 0 % (không có giá thì không lưu) |
| Mô tả rỗng | 87,6 % | 0,4 % |
| Không có điểm đánh giá | 88,2 % | 35,5 % |
| Có ảnh | 7 sản phẩm | 789 (100 %) |
| Có CO₂ | 7.389 | 785 |

## Chưa xong / cần xem

- **`images.faiss` 722 vector < 1.089 ảnh trong database**: etl-worker chỉ log "Error processing product images" khi CLIP không tải được ảnh rồi bỏ qua. Kiểm tra trong T6.
- **4 sản phẩm TGDĐ "chưa phân loại"**, không có CO₂: nhãn danh mục của sàn không khớp taxonomy; cần xem tên và nhãn gốc (`raw_category`).
- **Phong Vũ gần như không có điểm đánh giá (1/117)** và **CellphoneS ít laptop (14) và máy tính bảng (3)**: CellphoneS tìm theo từ khóa và hết trang trước khi đủ 30; Phong Vũ ít đồng hồ (2) và tai nghe (13). Chưa kiểm tra xem đó là sàn thật sự ít hay do bộ cào.
- Phần còn lại của T5: Airflow cào định kỳ (scheduler lỗi), dòng "cập nhật lúc …" trên giao diện, Lazada/Shopee/Tiki.
- Ảnh tải về máy (T6) và bảng thông số (T7): lần cào này chỉ có link ảnh, chưa có thông số.
