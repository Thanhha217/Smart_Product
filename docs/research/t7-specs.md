# T7 — thông số kỹ thuật thật (phần 1: cào và lưu)

Ngày: 08/12/2026. Nhánh `feature/product-specs`.

## Đã làm

1. **Crawler đọc bảng thông số** của từng trang sản phẩm (`airflow/scrapers/scrapers/base/specs.py`) và gửi kèm tin Kafka: `specs: [{group, key, value}]`. Chỉ đọc dữ liệu có cấu trúc mà sàn đặt sẵn trong trang (không bóc chữ giao diện, không thêm request).
2. **Bảng `product_spec`** (etl-worker tạo và ghi): `product_id`, `group_name`, `spec_key`, `spec_value` (đúng chữ của sàn), `source_url` (trang lấy về), `scraped_at`. Cào lại thì thay bộ thông số của sản phẩm đó; tin không kèm thông số (crawler cũ) giữ bộ cũ.

Chưa làm (phần 2): chuẩn hóa (kg, inch, GB, mAh, năm), API `GET /api/products/{id}/specs`, hộp "Inside the machine" đọc từ API, xóa `frontend/src/lib/teardown.js`.

## Nguồn thông số theo sàn

Kiểm tra trên 28 trang mẫu do máy GPU lấy từ database staging (1 trang mỗi sàn × loại, 07/12/2026; 2 trang tai nghe ĐMX/TGDĐ lấy về rỗng). Trang mẫu không commit; 5 trang đã cắt gọn làm fixture trong `airflow/scrapers/tests/fixtures/specs_*.html`.

| Sàn | Lấy từ | Số thông số mỗi trang (mẫu) | Có nhóm |
|---|---|---|---|
| Thế Giới Di Động, Điện Máy Xanh | dữ liệu Next.js `specificationTemplate` + các dòng JSON-LD `additionalProperty` chưa có | 31–51 | có ("Bộ xử lý", "Kích thước - Khối lượng - Pin"…) |
| CellphoneS | dữ liệu Next.js `specification.full_by_group` (dự phòng: `basic`, rồi JSON-LD) | 17–29 (trang "laptop" mẫu là miếng dán màn hình, 3 dòng, không tính) | có |
| Phong Vũ | JSON-LD `additionalProperty` | 10–28 | không |
| FPT Shop | JSON-LD `additionalProperty` + `productAttributeHighlight` (giá trị đang chọn) | 2–5 | không |

### Khối lượng và xuất xứ (cần cho giai đoạn 3)

| | Khối lượng có trong trang mẫu | Xuất xứ ("Sản xuất tại") |
|---|---|---|
| TGDĐ / ĐMX | 10/10 trang (laptop "Khối lượng máy", điện thoại/máy tính bảng trong "Kích thước, khối lượng") | chỉ đồng hồ (2/10: "Trung Quốc") |
| Phong Vũ | 4/6 | 0/6 |
| CellphoneS | 2/6 ("Trọng lượng") | 0/6 — "Hãng sản xuất" là **thương hiệu**, không phải nơi sản xuất |
| FPT Shop | 0/6 | 0/6 |

**Xuất xứ gần như không có trên trang của các sàn.** Chặng vận chuyển trong CO₂ vẫn phải giữ nhãn giả định cho đa số sản phẩm; không điền xuất xứ khi trang không ghi.

## Chỗ còn thiếu

- **FPT Shop chỉ có 2–5 thông số chính**: bảng đầy đủ được trình duyệt tải sau từ một API của FPT không có trong HTML (`"productAttribute": null` trong dữ liệu trang). Muốn có cần tìm API đó trong file JavaScript của trang (một request đọc file JS từ máy GPU) — chưa làm, không đoán địa chỉ API.
- Giá trị gộp nhiều thông số trong một ô ("Dài 324 mm - Rộng 215 mm - Dày 17.9 mm - Nặng 1.36 kg") được lưu nguyên; tách ra là việc của bộ chuẩn hóa (phần 2).
- Một số khóa trùng nghĩa giữa nhóm và JSON-LD ("Công nghệ CPU" / "Loại CPU") vẫn được lưu cả hai, vì đều là chữ của sàn.

## Đưa vào staging

Sau khi merge: rebuild `etl-worker` và `crawler`, cào lại (`MAX_ITEMS_PER_CATEGORY=30`) để các sản phẩm đã có nhận thông số (mỗi URL cập nhật dòng cũ). Lệnh: [deploy/run-staging.md](../deploy/run-staging.md).
