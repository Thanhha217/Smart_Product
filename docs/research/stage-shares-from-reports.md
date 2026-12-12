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
- Script ghi kết quả ra `etl-worker/green/data/reference_stage_shares.json`: **438 mẫu**, 40 dòng bị loại.

| Loại | Mẫu có tỷ lệ | Số báo cáo (mỗi trang tính 1 lần) |
|---|---|---|
| Laptop | 178 | 164 |
| Màn hình | 116 | 116 |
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
   - hiện có **55/98** sản phẩm như vậy trên web thật.
2. **Các sản phẩm còn lại:**
   - dùng trung vị các báo cáo cùng loại, `basis = "category_reports"`, nhãn "ước tính";
   - cần ít nhất 5 báo cáo;
   - mỗi trang báo cáo chỉ tính 1 lần, nên các bản dung lượng của cùng một model không bị đếm trùng.
3. **Loại có dưới 5 báo cáo:** mới dùng tỷ lệ giả định cũ (`typical_share`). Hiện không loại nào thuộc trường hợp này.

Tổng CO₂ của sản phẩm (`co2e_kg`) **không đổi**. Chỉ phần chia theo giai đoạn thay đổi.

## Trước / sau: phần "sử dụng" và "sản xuất"

| Loại | Giả định cũ: sản xuất / sử dụng | Trung vị báo cáo hãng: sản xuất / vận chuyển / sử dụng / thải bỏ |
|---|---|---|
| Laptop | 75 / 19 | 76,9 / 5,0 / 17,9 / 0,2 |
| Màn hình | 40 / **57** | 66,0 / 6,0 / **27,5** / 0,5 |
| Điện thoại | 80 / 16 | 79,0 / 3,0 / 17,0 / 1,0 |
| Máy tính bảng | 80 / 15 | 80,2 / 5,9 / 12,9 / 1,0 |
| Đồng hồ | 85 / 9 | 77,2 / 10,9 / 10,9 / 1,0 |
| Tai nghe | 85 / 8 | 65,9 / 16,1 / 10,4 / 7,6 |

## Còn thiếu

**Chưa có tỷ lệ theo báo cáo cho 43/98 sản phẩm "số hãng"** (các sản phẩm này đang dùng trung vị của loại):
- 10 báo cáo Dell mới trên `delltechnologies.com/asset`, ứng với 21 sản phẩm. Dell chặn tải tự động (403); cần tải bằng trình duyệt.
- Báo cáo Apple đời mới in kg, với tổng dưới 100 kg mà có giai đoạn "<1 kg": AirPods 5, Watch Series 12, Watch Ultra 4, iPad mini.
- Cấu hình không có tỷ lệ riêng: MacBook Pro M5 Max, iPad Air 11", iPad Pro 2TB, HONOR 600 Lite 8GB.
- Apple Watch SE 3 và Series 11 không in phần sử dụng.

**Phần "sử dụng" trong báo cáo hãng** tính theo lưới điện và số năm dùng của hãng (EU, Mỹ hoặc toàn cầu), không theo lưới điện Việt Nam. Tính lại phần dùng điện theo 0,6187 là bước 3 và chưa làm.

## Tái lập

- Dữ liệu đọc thô (JSONL), hướng dẫn đọc và báo cáo ghép nằm ở `docs/research/data/2026-12-12/stage-shares/` (không commit).
- Lệnh ghép:

  ```
  python scripts/research/build_stage_shares.py --date "đọc 12/12/2026" \
    --read docs/research/data/2026-12-12/stage-shares/out \
    --out backend/services/etl-worker/green/data/reference_stage_shares.json
  ```
