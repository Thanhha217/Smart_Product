# Tỷ lệ từng giai đoạn vòng đời theo báo cáo của hãng (12/12/2026)

## Vấn đề

Overview, sách CO₂ và thế giới CO₂ đều chia tổng CO₂ của một sản phẩm ra 4 giai đoạn: nguyên liệu & sản xuất, vận chuyển, sử dụng, thải bỏ.

**Trước 12/12/2026:**
- Mọi sản phẩm cùng loại đều chia theo một tỷ lệ cố định (`green/data/stage_shares.json`).
- Tỷ lệ này không có nguồn cụ thể. Web lại ghi "hãng chỉ công bố tổng", trong khi phần lớn báo cáo PCF/EPD của hãng có in tỷ lệ từng giai đoạn.

## Làm gì

- Đã đọc tỷ lệ giai đoạn **in trong báo cáo hãng** của các mẫu tham chiếu có PDF. Báo cáo mở từ máy, đọc từng trang.
- Biểu đồ Dell, Lenovo và một số biểu đồ Apple là hình ảnh, nên đọc trên ảnh trang.
- Mỗi dòng giữ: trang, chữ và số như in, và link báo cáo.
- Script `scripts/research/build_stage_shares.py` ghép kết quả và kiểm tra theo luật ghi trong docstring:
  - tổng in ra phải khoảng 100 %;
  - "<1 %" xử lý có giới hạn;
  - báo cáo in theo kg thì tỷ lệ = kg giai đoạn ÷ tổng, và tổng phải khớp số in;
  - loại các dòng phải đoán theo màu hoặc lấy tỷ lệ của model khác.
- Script ghi kết quả ra `etl-worker/green/data/reference_stage_shares.json`: **448 mẫu**, 40 dòng bị loại. Con số này gồm cả 10 báo cáo Dell bổ sung (xem mục bên dưới).

| Loại | Mẫu có tỷ lệ | Số báo cáo (mỗi trang tính 1 lần) |
|---|---|---|
| Laptop | 184 | 170 |
| Màn hình | 120 | 120 |
| Điện thoại | 74 | 49 |
| Máy tính bảng | 42 | 30 |
| Đồng hồ | 21 | 21 |
| Tai nghe | 7 | 6 |

Các dòng bị loại (40):

| Lý do | Số dòng |
|---|---|
| Báo cáo không in tỷ lệ cho đúng cấu hình đó | 17 |
| Báo cáo in "<1 kg" mà tổng dưới 100 kg, nên sai số có thể quá 0,5 % | 10 |
| Thiếu giai đoạn (đồng hồ Apple không in phần sử dụng; 2 máy tính bảng Lenovo không in thải bỏ) | 7 |
| File hỏng hoặc không đọc được | 3 |
| Tổng in lệch, gồm Samsung X230N và Fairphone 4 có phần thải bỏ âm | 2 |
| Biểu đồ không ghi tên giai đoạn | 1 |

## Dùng thế nào (`green/lifecycle.py`)

1. **Sản phẩm mang đúng số của hãng** (`manufacturer`) và báo cáo của mẫu đó có in tỷ lệ:
   - dùng đúng tỷ lệ đó, `basis = "manufacturer_report"`;
   - kèm link và trang;
   - hiện có **75/98** sản phẩm như vậy trên web thật (55 trước khi bổ sung Dell).
2. **Các sản phẩm còn lại:**
   - dùng trung vị các báo cáo cùng loại, `basis = "category_reports"`, nhãn "ước tính";
   - cần ít nhất 5 báo cáo;
   - mỗi trang báo cáo chỉ tính 1 lần, nên các bản dung lượng của cùng một model không bị đếm trùng.
3. **Loại có dưới 5 báo cáo:** mới dùng tỷ lệ giả định cũ (`typical_share`). Hiện không loại nào thuộc trường hợp này.

Tổng CO₂ của sản phẩm (`co2e_kg`) **không đổi**. Chỉ phần chia theo giai đoạn thay đổi.

## Trước / sau: phần "sử dụng" và "sản xuất"

| Loại | Giả định cũ: sản xuất / sử dụng | Trung vị báo cáo hãng: sản xuất / vận chuyển / sử dụng / thải bỏ |
|---|---|---|
| Laptop | 75 / 19 | 77,1 / 5,0 / 17,7 / 0,2 |
| Màn hình | 40 / **57** | 65,6 / 6,3 / **27,6** / 0,5 |
| Điện thoại | 80 / 16 | 79,0 / 3,0 / 17,0 / 1,0 |
| Máy tính bảng | 80 / 15 | 80,2 / 5,9 / 12,9 / 1,0 |
| Đồng hồ | 85 / 9 | 77,2 / 10,9 / 10,9 / 1,0 |
| Tai nghe | 85 / 8 | 65,9 / 16,1 / 10,4 / 7,6 |

## Còn thiếu

**Chưa có tỷ lệ theo báo cáo cho 23/98 sản phẩm "số hãng"** (các sản phẩm này đang dùng trung vị của loại):
- Báo cáo Apple đời mới in kg, với tổng dưới 100 kg mà có giai đoạn "<1 kg": AirPods 5, Watch Series 12, Watch Ultra 4, iPad mini.
- Cấu hình không có tỷ lệ riêng: MacBook Pro M5 Max, iPad Air 11", iPad Pro 2TB, HONOR 600 Lite 8GB.
- Apple Watch SE 3 và Series 11 không in phần sử dụng.

**Phần "sử dụng" trong báo cáo hãng** tính theo lưới điện và số năm dùng của hãng (EU, Mỹ hoặc toàn cầu), không theo lưới điện Việt Nam. Tính lại phần dùng điện theo 0,6187 là bước 3 và chưa làm.

## Bổ sung 10 báo cáo Dell (12/12/2026)

- **Nguồn file:**
  - Dell chặn tải tự động 10 báo cáo trên `delltechnologies.com/asset` (lỗi 403).
  - Các file được tải bằng trình duyệt và đẩy lên nhánh `docs/dell-co2_stages`.
- **Kiểm tra từng file:**
  - đúng model;
  - tổng kg khớp kho mẫu;
  - 4 giai đoạn cộng lại khoảng 100 %;
  - phần sử dụng khớp số partner đã ghi.
- **Cách đọc:** tỷ lệ đọc trên biểu đồ tròn, dựa vào chú thích màu in sẵn.
- **Dữ liệu cho bước 3:** mỗi báo cáo còn in điện năng tiêu thụ một năm (Yearly TEC, kWh) và số năm dùng. Ví dụ Dell 15 DC15250: 14,7 kWh/năm trong 4 năm. Bước 3 sẽ cần các số này.

| Mẫu | Sản xuất | Vận chuyển | Sử dụng | Thải bỏ | Điện năng/năm (kWh) |
|---|---|---|---|---|---|
| Dell 15 DC15250 | 84,6 | 2,3 | 12,1 | 1 | 14,7 |
| Dell 14 DC14250 | 83,7 | 2 | 13,4 | 0,9 | 14,7 |
| Dell 14 DC14255 | 76,1 | 3 | 19,6 | 1,3 | 14,4 |
| Dell Pro 14 Essential PV14250 | 82,5 | 3 | 13,2 | 1,3 | 14,7 |
| Dell Pro 15 Essential PV15250 | 83,9 | 2,9 | 12 | 1,3 | 14,7 |
| Inspiron 14 5441 | 77,7 | 3,4 | 17,5 | 1,5 | 17,6 |
| E2225HSM | 48,9 | 8,1 | 41,2 | 1,8 | 34,2 |
| P2725D | 44,3 | 7,7 | 43,9 | 4,1 | 55,8 |
| P2725H | 47,6 | 8,2 | 39,9 | 4,3 | 47 |
| U3225QE | 44,3 | 6,9 | 41,3 | 7,5 | 90,5 |

## Tái lập

- Dữ liệu đọc thô (JSONL), hướng dẫn đọc và báo cáo ghép nằm ở `docs/research/data/2026-12-12/stage-shares/` (không commit).
- Lệnh ghép:

  ```
  python scripts/research/build_stage_shares.py --date "đọc 12/12/2026" \
    --read docs/research/data/2026-12-12/stage-shares/out \
    --out backend/services/etl-worker/green/data/reference_stage_shares.json
  ```
