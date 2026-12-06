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

## Điểm đánh giá, số review, mô tả, lọc hàng cũ (06/12/2026)

Các trang sản phẩm đều đã chuyển sang Next.js nên selector cũ trả rỗng/0. Nguồn đọc mới (`scrapers/base/ratings.py`), kiểm tra trên trang thật lưu ngày 06/12/2026 (bản cắt gọn trong `airflow/scrapers/tests/fixtures/`):

| Sàn | Điểm + số đánh giá | Mô tả |
|---|---|---|
| CellphoneS | JSON-LD `aggregateRating` (`ratingValue`, `reviewCount`) — iPhone 16 Pro Max 4,9/370; màn hình Odyssey G4 không có khối → trống | `#content-editor` (bỏ tiêu đề; div `.cps-content-introduction` rỗng) |
| TGDĐ, ĐMX | JSON-LD `aggregateRating` (`ratingValue`, `ratingCount`) — HP 245 G10 4,9/8.213 | tab "Thông tin sản phẩm" (`#description-text-detail` trong section có tiêu đề đó; id này lặp lại ở khối bảo hành) |
| FPT Shop | đối tượng `comment` trong dữ liệu Next.js (`self.__next_f`): `rating` = số lượt chấm, `ratingItems` = phân bố sao → điểm = trung bình đúng của phân bố. **Không đọc JSON-LD**: FPT gán cứng 4,9 sao và 89 đánh giá kể cả sản phẩm chưa có đánh giá nào (tai nghe Black Shark C3: trang ghi 0 đánh giá, JSON-LD ghi 89) | `#MoTaSanPham` (không đổi) |
| Phong Vũ | `__NEXT_DATA__` → `serverProduct.rating`; bỏ đánh giá viết từ tài khoản nhân viên (`@phongvu-office.vn` — mọi đánh giá thấy được ngày 06/12 đều của `intern.seo@…`). Khi tổng số > số đánh giá nhúng trong trang, giữ điểm tổng của sàn | không đổi |

- Sản phẩm chưa có đánh giá: `product_rating` = **NULL** (không còn 0 hay 5 sao mặc định), `review_count` = 0. ETL: cột `product_rating`, `review_count` thành nullable (`ALTER ... DROP NOT NULL` khi khởi động); giá trị cũ -1 / ngoài 0..1 → NULL. Ranking: rating NULL tính như 0 review (trung bình tiên nghiệm Bayes) — y như trước; prompt giải thích ghi "no rating yet" thay vì "0.0/5". Assistant (bảng so sánh): rating NULL → trống, không còn 0 sao.
- Lưu ý chất lượng dữ liệu: số `ratingCount` của TGDĐ/ĐMX rất lớn và gần như toàn 5 sao (số lượt chấm sau mua, không phải bình luận); FPT nhiều sản phẩm 5,0. Đây là số sàn công bố, không phải đánh giá độc lập.
- **Lọc hàng cũ CellphoneS**: API tìm kiếm trả lẫn máy cũ/đã kích hoạt/trưng bày (06/12: 32/60 kết quả). Bỏ khi `product_condition` ≠ "Mới"; nếu API không có trường này thì dò tên ("cũ", "đã kích hoạt", "hàng trưng bày", "like new"…).
- Crawl thử thật (06/12, 4 sản phẩm/sàn, `ITEM_PIPELINES={}`): CellphoneS 5/6 laptop chưa có đánh giá → NULL/0, 1 máy 5,0/1; mô tả ~5.000 ký tự. FPT tai nghe: 4,99/197, 5,0/38…; mô tả ~3.000–4.000 ký tự.

- **Link ảnh** (06/12): `og:image` của CellphoneS thiếu `catalog/product/` → 6/6 link mẫu lỗi 404. Giờ lấy `thumbnail` của API rồi ảnh trong bộ sưu tập (`.swiper-product-gallery`), dạng `cdn.cellphones.com.vn/media/catalog/product/...`. FPT: bỏ đoạn `filters:format(webp):quality(75)/` (dấu ngoặc làm link bị cắt khi chia sẻ) → ảnh gốc JPEG/PNG. Crawl thử: 13/13 link ảnh của 6 sản phẩm trả HTTP 200.

## Còn thiếu / chưa làm

- **Mô tả ĐMX**: một số trang ĐMX không có tab "Thông tin sản phẩm" → để trống.
- **Bảo hành**: TGDĐ, ĐMX, CellphoneS, tai nghe FPT chưa đọc được → để trống.
- **Số ngày đổi trả**: vẫn gán cố định 30 (FPT, TGDĐ, ĐMX, CellphoneS) / 10 (Phong Vũ) theo chính sách sàn; chưa ghi nguồn chính sách (luật 5).
- CellphoneS: một số sản phẩm có giá 0 trên API (hàng sắp về) → ETL bỏ nếu cả hai giá đều 0.
- Phong Vũ: phân trang thật (API ẩn) chưa tìm — không ưu tiên.
- Airflow scheduler (unhealthy), DAG `ftp_scraper_dag` (tên gõ nhầm), Lazada/Shopee/Tiki trong README: chưa xử lý; cần chạy Airflow (image ~vài GB) — làm khi cào trên máy GPU.
- `scraped_at` hiện trên giao diện ("cập nhật lúc …"): phần frontend, chưa làm.
- Thông số kỹ thuật và ảnh đầy đủ: T6, T7.

## Test

`airflow/scrapers/tests/test_scrapers.py` — 58 test, chạy không cần mạng:

```
cd airflow/scrapers && pip install scrapy==2.16.0 scrapy-fake-useragent==1.4.4 pytest && python -m pytest -q tests
```
