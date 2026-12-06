# T5 — Bộ cào: 6 danh mục, tôn trọng robots.txt, sửa giá FPT (06/12/2026)

Phần làm trên máy local (sửa code + cào thử vài mẫu). Cào thật một lượt đầy đủ làm trên máy GPU, sau khi BGK chấm xong.

## Ưu tiên theo độ khó (quyết định nhóm 06/12/2026)

Cào dễ trước; trang nào lỗi thì bỏ qua, không dừng cả lượt (đằng nào cũng còn bước lọc trùng ở T4).

| Sàn | Cách lấy | Độ khó | Ghi chú |
|---|---|---|---|
| FPT Shop | API danh mục (papi) + trang sản phẩm | Dễ | |
| CellphoneS | API GraphQL tìm kiếm + trang sản phẩm | Dễ | |
| Thế Giới Di Động | API `FilterProductBox` + trang sản phẩm | Dễ, chậm | robots.txt yêu cầu `Crawl-delay: 5` |
| Điện Máy Xanh | Cùng API với TGDĐ | Dễ | Trả về cùng sản phẩm, cùng ảnh với TGDĐ (cùng tập đoàn) |
| Phong Vũ | Qua FlareSolverr (Cloudflare) | Khó, không ưu tiên | Phân trang `?page=` không hoạt động → chỉ lấy được khoảng 50 sản phẩm đầu mỗi danh mục |

## Đã sửa

- **Phạm vi 6 danh mục** ở cả 5 bộ cào: bỏ máy in, PC, loa, chuột, bàn phím, sạc dự phòng, USB, tivi, máy lạnh, tủ lạnh, máy giặt… Thêm tai nghe cho FPT (slug `phu-kien/tai-nghe`; `tai-nghe` trả HTTP 400).
- **FPT:** giá bán lấy từ API (`currentPrice`, `originalPrice`); selector CSS cũ không còn khớp → mẫu cũ 0/12 có giá bán (ETL lấy giá gốc thay giá bán). Danh mục lấy theo trang đang cào, vì `productType` của API ghi "Android" cho cả điện thoại lẫn máy tính bảng. Bỏ phụ kiện (dây đeo) trong danh mục đồng hồ.
- **Phong Vũ:** danh mục lấy theo tiền tố URL sản phẩm (`/dien-thoai-…`, `/may-tinh-bang-…`), vì trang danh sách có cả sản phẩm gợi ý ngoài danh mục (mẫu cũ: "Giấy nhiệt K57x38" bị gán điện thoại; Galaxy Tab bị gán điện thoại). Dừng phân trang khi trang không có sản phẩm mới (trước đây tải cùng một trang 20 lần).
- **robots.txt:** `ROBOTSTXT_OBEY = True`. Phần lấy danh sách TGDĐ/ĐMX (gọi bằng `urllib`) và Phong Vũ (qua FlareSolverr) đi vòng qua middleware của Scrapy, nên tự kiểm tra trong `base/politeness.py` (robots.txt, `Crawl-delay`, thử lại 3 lần khi lỗi SSL).
- **Tốc độ:** TGDĐ 5 giây/lần, 1 kết nối (theo `Crawl-delay: 5`); FPT, CellphoneS, ĐMX 1 giây, tối đa 4 kết nối (trước đây CellphoneS 0 giây × 16 kết nối).
- **Không gửi số tự đặt:** CellphoneS gửi bảo hành "12" cho mọi sản phẩm (không đọc từ đâu) → bỏ, để trống. Bảo hành đổi đúng ra tháng (`warranty_months`): "Bảo hành 2 năm" trước đây thành 2 tháng; ĐMX nhân 12 cả số tháng.

## Mẫu trước / sau (giới hạn 3 sản phẩm mỗi sàn, các request đang chạy dở vẫn trả về nên số lớn hơn)

Lệnh: `scrapy crawl <sàn> -s ITEM_PIPELINES={} -s CLOSESPIDER_ITEMCOUNT=3 -O <file>.json` trong container `python:3.12-slim` (scrapy 2.16.0). Không ghi vào Kafka/database.

| | Trước (`data/2026-12-06/crawl-sample/`) | Sau (`data/2026-12-06/crawl-sample-after/`) |
|---|---|---|
| FPT | 12 mẫu: máy in 9, PC 1, phụ kiện 1, đồng hồ 1; **giá bán 0/12** | 13 mẫu: tai nghe 11, đồng hồ 1, màn hình 1; **giá bán 13/13** |
| CellphoneS | 14 mẫu: loa 14 | 13 mẫu: điện thoại 11, màn hình 2 |
| TGDĐ | 19 laptop | 19 điện thoại; gom ~1.200 link sản phẩm cho 6 danh mục |
| ĐMX | 19 laptop | 19 điện thoại |
| Phong Vũ | 5 mẫu, Galaxy Tab gán "smartphone" | 10 mẫu: màn hình 8, máy tính bảng 1 (Galaxy Tab), tai nghe 1 |

## Còn thiếu / chưa làm

- **Điểm đánh giá và số review**: TGDĐ/ĐMX trả 0, CellphoneS/Phong Vũ trống; FPT có `averageScore` nhưng không có số review (nhiều sản phẩm 5/5, chưa rõ là điểm thật hay mặc định).
- **Mô tả**: TGDĐ, ĐMX, CellphoneS vẫn rỗng.
- **Bảo hành**: TGDĐ, ĐMX, CellphoneS, tai nghe FPT chưa đọc được → để trống.
- **Số ngày đổi trả**: vẫn gán cố định 30 (FPT, TGDĐ, ĐMX, CellphoneS) / 10 (Phong Vũ) theo chính sách sàn; chưa ghi nguồn chính sách (luật 5).
- CellphoneS: một số sản phẩm có giá 0 trên API (hàng sắp về) → ETL bỏ nếu cả hai giá đều 0.
- Phong Vũ: phân trang thật (API ẩn) chưa tìm — không ưu tiên.
- Airflow scheduler (unhealthy), DAG `ftp_scraper_dag` (tên gõ nhầm), Lazada/Shopee/Tiki trong README: chưa xử lý; cần chạy Airflow (image ~vài GB) — làm khi cào trên máy GPU.
- `scraped_at` hiện trên giao diện ("cập nhật lúc …"): phần frontend, chưa làm.
- Thông số kỹ thuật và ảnh đầy đủ: T6, T7.

## Test

`airflow/scrapers/tests/test_scrapers.py` — 34 test, chạy không cần mạng:

```
cd airflow/scrapers && pip install scrapy==2.16.0 scrapy-fake-useragent==1.4.4 pytest && python -m pytest -q tests
```
