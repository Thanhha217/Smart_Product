# T7 — thông số kỹ thuật thật (phần 1: cào và lưu)

Ngày: 08/12/2026. Nhánh `feature/product-specs`.

## Đã làm

1. **Crawler đọc bảng thông số** của từng trang sản phẩm (`airflow/scrapers/scrapers/base/specs.py`) và gửi kèm tin Kafka: `specs: [{group, key, value}]`. Chỉ đọc dữ liệu có cấu trúc mà sàn đặt sẵn trong trang (không bóc chữ giao diện, không thêm request).
2. **Bảng `product_spec`** (etl-worker tạo và ghi): `product_id`, `group_name`, `spec_key`, `spec_value` (đúng chữ của sàn), `source_url` (trang lấy về), `scraped_at`. Cào lại thì thay bộ thông số của sản phẩm đó; tin không kèm thông số (crawler cũ) giữ bộ cũ.

Phần 2 (chuẩn hóa, API, hộp "Inside the machine"): xem mục [Phần 2](#phần-2-chuẩn-hóa-api-hộp-inside-the-machine) cuối trang.

## Nguồn thông số theo sàn

Kiểm tra trên 28 trang mẫu do máy GPU lấy từ database staging (1 trang mỗi sàn × loại, 07/12/2026; 2 trang tai nghe ĐMX/TGDĐ lấy về rỗng). Trang mẫu không commit; 5 trang đã cắt gọn làm fixture trong `airflow/scrapers/tests/fixtures/specs_*.html`.

| Sàn | Lấy từ | Số thông số mỗi trang (mẫu) | Có nhóm |
|---|---|---|---|
| Thế Giới Di Động, Điện Máy Xanh | dữ liệu Next.js `specificationTemplate` + các dòng JSON-LD `additionalProperty` chưa có | 31–51 | có ("Bộ xử lý", "Kích thước - Khối lượng - Pin"…) |
| CellphoneS | dữ liệu Next.js `specification.full_by_group` (dự phòng: `basic`, rồi JSON-LD) | 17–29 (trang "laptop" mẫu là miếng dán màn hình, 3 dòng, không tính) | có |
| Phong Vũ | JSON-LD `additionalProperty` | 10–28 | không |
| FPT Shop | API thông số của FPT (bảng "Xem tất cả thông số", từ 08/12/2026) + các dòng chính trong trang (JSON-LD, `productAttributeHighlight`) mà API không có | 20 dòng có giá trị trên 39 thuộc tính (mẫu đồng hồ Amazfit); trước đó 2–5 | có |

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

## Phần 2: chuẩn hóa, API, hộp "Inside the machine"

Nhánh `feature/specs-api`, 08/12/2026.

### Chuẩn hóa (`backend/services/db-search/spec_normalize.py`)

Đọc số từ đúng dòng của sàn; mỗi số trả kèm dòng gốc (`from_key`, `from_value`) để giao diện hiện được chữ của sàn bên cạnh.

| Trường | Đọc từ khóa (so không dấu, nguyên khóa) | Ví dụ thật |
|---|---|---|
| `weight_kg` | Khối lượng có chân đế (màn hình ĐMX, ưu tiên vì máy bán ra kèm chân đế), Khối lượng (máy), Trọng lượng, Cân nặng, Khối lượng (không chân đế); nếu không có thì phần "Nặng …" trong ô gộp "Kích thước(, khối lượng)" | "Nặng 1.36 kg" → 1.36; "… - Nặng 50.3g" → 0.0503; "295 g" → 0.295 |
| `screen_inch` | Kích thước màn hình, Màn hình, Kích thước mặt đồng hồ — chỉ khi có đơn vị inch / `"` | "14 inch", `14" ( 1920 x 1200 )`, "8.8 inches"; "44 mm" → không có số |
| `ram_gb`, `storage_gb` | RAM / Dung lượng RAM; Ổ cứng, Lưu trữ, Bộ nhớ (trong) | "1 x 8GB DDR5" → 8; "2 × 16 GB" → 32; "128 MB" → 0.125; "1 TB" → 1024 |
| `battery_mah`, `battery_wh` | Pin, Dung lượng pin, Thông tin Pin | "6500 mAh"; "3-cell Li-ion, 41 Wh" → 41 |
| `release_year` | Thời điểm / Thời gian ra mắt | "05/2026" → 2026 |
| `origin` | Sản xuất tại, Xuất xứ, Nơi sản xuất (CellphoneS) (**không** "Hãng sản xuất" — đó là thương hiệu) | "Trung Quốc"; "Đang cập nhật" → không có |

Chỉ có hai phép tính, đều trên số ghi trong dòng: nhân "N x M GB" và đổi đơn vị (g→kg, MB/TB→GB). Không có dòng hoặc dòng không có số đúng đơn vị thì trường đó vắng mặt. Công suất W, kWh/năm và số sao nhãn năng lượng (nêu trong T7) chỉ có ở đồ gia dụng (T8, đang hoãn); chưa thấy trên trang mẫu của 6 danh mục nên chưa đọc.

Bộ phận (`parts`): mỗi dòng xếp vào màn hình / vi xử lý & đồ họa / bộ nhớ / camera / âm thanh / cổng & kết nối / pin & thân máy / ra mắt & nơi sản xuất / tính năng khác / thông tin chung, theo tên khóa của sàn (tên nhóm của sàn dùng khi khóa không đủ rõ). Trang TGDĐ/ĐMX ghi một số thông số hai lần (bảng nhóm + JSON-LD); dòng JSON-LD đã nằm trong một dòng của bảng nhóm thì không hiện lại trong hộp (vẫn có trong `specs`).

### API

`GET /api/products/{id}/specs` (gateway → db-search). Trả `specs` (đúng chữ sàn), `normalized`, `parts`, `source_url`, `scraped_at`, `count`. Database tạo trước T7 không có bảng `product_spec` → `count: 0`, không lỗi (database web thật đang đóng băng vẫn chạy được với db-search mới). Thẻ của `GET /api/search` có `has_specs`; `?has_specs=true` lọc (việc T1 để lại).

### Giao diện

- Nút "Inside the machine" trên thẻ Find hiện cho **mọi** sản phẩm có `has_specs`, không còn theo danh sách id.
- Hộp tải thông số khi mở; ghi "Thông số lấy từ trang của sàn" (tiếng Anh: "Specs from the shop's page"; chế độ tiếng Anh hiện bản dịch, xem mục dịch bên dưới), link trang nguồn, ngày lấy; nói rõ không chia CO₂ theo bộ phận. Trang không có bảng thông số / API lỗi → báo đúng như vậy.
- Mọi loại (`PartsExplorer.jsx`): **ảnh thật** của sản phẩm (ảnh sàn, `image_url`, như trên thẻ) + một nút cho mỗi bộ phận; dưới tên nút là số API đọc được (vd. `14"`, `8 GB · 512 GB`, `41 Wh · 1,36 kg`). Bấm nút → các dòng của bộ phận đó. Không đặt vùng bấm lên ảnh: ảnh của sàn khác góc chụp, hay có chữ quảng cáo, tọa độ đo trên một ảnh sẽ sai ở ảnh khác. Tự tìm vùng trên ảnh bằng mô hình (cần bộ ảnh người khoanh tay để kiểm định) không làm. Sản phẩm không có ảnh: hiện biểu tượng của loại, không mượn ảnh máy khác.
- Đã bỏ hình vẽ chung `IsoMachine`/`MachineExplorer` và cuốn sách `TeardownBook` (thay bằng giao diện trên).
- Đã xóa `frontend/src/lib/teardown.js` (5 laptop gõ tay) và `PhotoMachine.jsx` (tọa độ đo tay trên ảnh của một máy). Ghi chú "theo dòng máy" (`approx`) bỏ theo: thông số lấy từ trang sản phẩm của sàn, là của đúng mã máy đó.

### Chưa xong

- **Test đối chiếu 5 máy demo cũ**: giá trị gõ tay cũ đã lưu ở `airflow/scrapers/tests/fixtures/teardown_typed_2026-11-24.json` (kèm 5 link Phong Vũ). Cần 5 trang Phong Vũ đó (máy GPU tải, như các trang mẫu phần 1) để so. Lưu ý: bản gõ tay lấy một phần từ trang hãng (dòng `approx`), trang Phong Vũ có thể không có các dòng đó — sẽ ghi rõ dòng nào khớp, dòng nào trang không có.
- Tỷ lệ sản phẩm có thông số theo danh mục: chờ số liệu cào lại trên staging.

## FPT Shop: bảng thông số đầy đủ (08/12/2026, nhánh `feature/fpt-full-specs`)

Bảng "Xem tất cả thông số" của FPT không có trong HTML; trình duyệt tải nó từ API công khai (máy GPU bắt được request ngày 08/12/2026):

`GET https://papi.fptshop.com.vn/gw/v1/public/bff-before-order/product/attribute?slug=<đường dẫn trang>%3Fsku%3D<sku>`, header `order-channel: 1`, `referer: https://fptshop.com.vn/`, `accept: application/json`, `accept-language: vi-VN`. Không cần đăng nhập hay token.

- Crawler FPT gọi API này sau mỗi trang sản phẩm (thêm 1 request / sản phẩm, cùng giới hạn tốc độ). `sku` lấy từ JSON-LD `Product.sku` của trang; không có thì gọi không kèm sku (API trả biến thể mặc định).
- `data.attributeItem[]` → dòng `product_spec`: `groupName` → nhóm, `displayName` → khóa. Giá trị có 5 dạng (chuỗi; danh sách chuỗi; danh sách hoặc một object `{displayValue, value}`; số kèm `unit`) → một dòng chữ; thuộc tính không có giá trị (sàn để trống) bỏ qua.
- API lỗi hoặc trả không phải JSON → giữ các dòng chính trong trang như trước.
- Bộ chuẩn hóa thêm khóa "Trọng lượng sản phẩm" (khối lượng) và "Dung lượng (ROM)" (bộ nhớ); "Xuất xứ" đã có.
- Mẫu kiểm tra: phản hồi thật của API cho đồng hồ Amazfit Cheetah Square (sku 00911654), lấy 08/12/2026 từ laptop (1 request), lưu ở `airflow/scrapers/tests/fixtures/fpt_attribute_watch.json`: 39 thuộc tính, 20 có giá trị; đọc ra khối lượng 37 g, màn hình 1,75 inch, xuất xứ Trung Quốc, năm 2023.
- Số liệu cho toàn bộ FPT: chờ máy GPU cào lại riêng FPT.

## Thông số bằng tiếng Anh (08/12/2026, nhánh `feature/specs-english`)

Chế độ tiếng Anh của hộp "Inside the machine" gọi `GET /api/products/{id}/specs?lang=en`; db-search trả nhóm, tên dòng và giá trị bằng tiếng Anh. Chế độ tiếng Việt giữ nguyên chữ của sàn.

- **Bảng dịch commit trong repo**: `backend/services/db-search/spec_translations_vi_en.json` (phiên bản `2026-12-08.1`, 3.161 mục), dịch máy một lần từ dữ liệu staging (796 sản phẩm, 23.813 dòng, 7.395 chuỗi khác nhau, trong đó 3.991 cần dịch: có chữ tiếng Việt hoặc từ tiếng Việt viết không dấu như "Jack tai nghe", "Cao 511 mm"). Lúc chạy không gọi dịch vụ nào, không cần khóa API.
- **Số không qua bản dịch** (quy tắc 3): mọi cụm có chữ số ("8GB", "1,36", "i5-1235U") được thay bằng ⟦0⟧, ⟦1⟧… trước khi dịch; bảng ánh xạ câu tiếng Việt có placeholder → câu tiếng Anh có đúng các placeholder đó; lúc hiển thị đặt lại cụm gốc. Nhờ vậy một giá trị mới có cùng cách viết nhưng số khác ("Nặng 2,1 kg") vẫn dịch được.
- Giá trị chưa có nguyên câu trong bảng → dịch từng mảnh tách bởi `,` `;` `|` và xuống dòng (bảng chứa mọi mảnh của dữ liệu hiện tại).
- `normalized` (số đọc ra) và việc chia bộ phận (`part_of`) tính trên bản tiếng Việt trước khi dịch; chỉ phần chữ bên cạnh (`from_key`, `from_value`, nơi sản xuất) được dịch.
- **Kiểm tra** (`spec_translate_tools.py`): `check` — mỗi mục: mỗi placeholder xuất hiện đúng một lần, không có chữ số nào ngoài placeholder, không còn chữ tiếng Việt / từ không dấu → 0 lỗi. `missing` — mọi chuỗi trong DB: số trong bản tiếng Anh trùng (đa tập) với bản tiếng Việt, không còn tiếng Việt, liệt kê chuỗi chưa dịch → 0 chuỗi thiếu trên dữ liệu 08/12/2026. Sau mỗi lần cào: chạy `docker exec <db-search> python spec_translate_tools.py missing --templates`, dịch các mảnh in ra, thêm vào bảng (tăng `version`), chạy `check` lại.
- Chú thích trong hộp đổi từ "chép nguyên văn từ trang của sàn" thành "Thông số lấy từ trang của sàn (link), lấy ngày …" / "Specs from the shop's page (link), read on …", vì bản tiếng Anh không còn là nguyên văn. Không có nhãn "dịch máy" (quyết định của người dùng).
- Giới hạn: vài chuỗi của sàn bị cắt giữa chừng ("Tính lư", "Dự báo thời ti") được dịch thành mảnh cắt tương ứng; mảnh "Mà" (không rõ chữ gốc) hiện "(cut off on the shop page)". Tên sản phẩm (`display_name`) không thuộc bảng này.
