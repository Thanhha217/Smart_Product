# T4 — Dọn database: bỏ trùng, giá 0 → NULL, unique index (06/12/2026)

Script: `backend/services/etl-worker/tools/clean_db.py`. Mặc định **chỉ đọc** (audit). `--apply` chạy trong **một transaction** (lỗi giữa chừng thì không đổi gì) và **từ chối chạy** nếu không có bản `pg_dump` mang ngày hôm nay trong `data/backups/` (luật 12). Lệnh chạy đầy đủ nằm ở đầu file script.

## Kết quả trên database local (06/12/2026)

Database local là bản khôi phục từ `data/backups/pre_category_migration.dump` (dữ liệu cũ, toàn bộ danh mục, chưa cào lại theo T5).
Sao lưu trước khi dọn: `data/backups/2026-12-06_before_t4.dump` (7,6 MB, không commit).
Số liệu gốc: [data/2026-12-06/t4/before.json](data/2026-12-06/t4/before.json), [data/2026-12-06/t4/after.json](data/2026-12-06/t4/after.json).

| | Trước | Sau |
|---|---|---|
| Số dòng `product` | 55.409 | 14.130 |
| Dòng trùng (cùng URL + sàn) | 41.279 (74,5 %) | 0 |
| Không có giá | 23.548 (42,5 %), lưu là 0 | 6.741 (47,7 %), lưu là NULL |
| Có giá (đưa vào FAISS) | 31.861 | 7.389 |
| Mô tả rỗng | 43.726 (78,9 %) | 12.377 (87,6 %) |
| Dòng `image` | 789 | 579 |
| Sản phẩm có ảnh | 651 | 441 |
| Vector trong FAISS (`products.faiss`) | 31.861 | 7.389 |
| Unique index | — | `ux_product_url_platform`, `ux_image_product_url` |

Theo sàn (sau): CellphoneS 12.498 (6.698 không giá), Điện Máy Xanh 1.246 (27), Phong Vũ 236 (8), FPT Shop 150 (8).

Thay đổi do `--apply`: bỏ 41.279 dòng trùng; chuyển 781 ảnh từ dòng bị bỏ sang dòng giữ lại, gộp 210 ảnh giống hệt nhau; trỏ lại 13 dòng đơn thử (`test_order_item`) và 12 trang AI đã lưu (`assistant_page`) sang id giữ lại; 6.741 giá bán và 4.896 giá gốc từ 0 thành NULL.

Đọc số cho đúng:
- Tỷ lệ "không giá" và "mô tả rỗng" **tăng** sau khi dọn vì mẫu số đổi: trước đây một sản phẩm có giá bị đếm nhiều lần (cào lại nhiều lần). 6.741 là số sản phẩm thật (URL khác nhau) không có giá; gần hết ở CellphoneS (hàng sắp về/ngừng bán trong dữ liệu cũ).
- Số sản phẩm có ảnh giảm 651 → 441 vì nhiều dòng trùng của cùng một sản phẩm mỗi dòng có ảnh riêng; sau khi gộp chúng là một sản phẩm.
- Lần khử trùng tay ngày 23/11 (`docs/demo/run-local.md`) cũng ra 14.130 URL và 7.389 có giá: script cho cùng kết quả, giờ có test và audit.

## Quy tắc giữ dòng

Mỗi (product_url, platform_id) giữ **một** dòng: dòng có giá trước, rồi `scraped_at` mới nhất, rồi id lớn nhất. Lịch sử giá của các dòng bị bỏ chỉ còn trong bản sao lưu.

## Vì sao trước đây bị trùng (đã sửa trong etl-worker)

- Không có ràng buộc unique: hai lần ghi cùng lúc tạo hai dòng. Giờ có `ux_product_url_platform`; worker bắt `IntegrityError` và cập nhật dòng đã có. `create_db_and_tables` tạo index khi khởi động; nếu database còn trùng thì chỉ cảnh báo, không làm sập worker.
- Mỗi lần cào lại, worker **thêm lại vector FAISS** cho cùng id (HNSW không thay được vector) → một sản phẩm xuất hiện nhiều lần trong kết quả tìm. Giờ chỉ thêm vector khi là sản phẩm mới; tên/mô tả đổi thì lần dựng lại chỉ mục sau (`tools.backfill --keep-co2`) cập nhật.
- Mỗi lần cào lại, worker **thêm lại dòng ảnh** giống hệt. Giờ bỏ qua ảnh sản phẩm đã có (`ux_image_product_url`).
- Ranking (chế độ faiss) bỏ sản phẩm giá NULL như giá 0.

## FAISS

Dựng lại bằng `python -m tools.backfill --keep-co2` (chỉ sản phẩm `final_price > 0`, nên sản phẩm giá NULL không vào chỉ mục). Chạy local 06/12/2026 (~7 phút, 18 sp/giây): 31.861 → 7.389 vector; CO₂ giữ nguyên 7.389/7.389 (trung bình mẫu giống 4.404, mô hình loại 2.798, số của hãng 187).

## Chưa làm / lưu ý

- Chưa chạy trên máy GPU (database thật đang phục vụ web). Lệnh từng bước: [t4-gpu-runbook.md](t4-gpu-runbook.md). Thứ tự ở đó: `pg_dump` → audit (ghi số TRƯỚC) → `--apply` → `backfill --keep-co2` → khởi động lại etl-worker, db-search, ranking-system bằng `--no-deps` (rebuild etl-worker để có code loader mới) → audit lại.
- Database local còn sản phẩm ngoài 6 danh mục và dữ liệu cũ; T4 không xóa theo danh mục (không có trong yêu cầu T4).
- Trùng **giữa các sàn** (cùng một máy bán ở nhiều sàn) không phải là trùng: mỗi sàn là một dòng. Gộp hiển thị (vd. TGDĐ và ĐMX dùng chung một bộ đánh giá) là việc khác, chưa làm.
