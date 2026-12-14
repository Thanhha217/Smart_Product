# Sổ tín chỉ carbon mô phỏng (13/12/2026)

## Mục đích

Nối tính năng "bù carbon" của đơn thử với bối cảnh thị trường carbon Việt Nam (Trung tâm tài chính quốc tế
tại Đà Nẵng, sàn carbon thí điểm). Cách làm không phá quy tắc 1 và 4 (không bịa số, không thanh toán thật):

- Không làm sàn mua bán thật, không đặt lệnh, không có giá.
- Mỗi đơn thử có chọn bù carbon, **khi người dùng xác nhận trên web**, thêm một dòng vào sổ mô phỏng. Dòng sổ
  gồm số kg CO₂e của đơn (`covered_co2e_kg`, chỉ lấy số vòng đời từ `product.co2e_kg`, giữ nguyên, không làm
  tròn thành "đơn vị"), số sê-ri `SIM-VN-000001…`, và SHA-256 của nội dung dòng nối với hash của dòng trước.
- `GET /api/carbon-registry` kiểm tra lại toàn bộ chuỗi (`verify`). Sửa hay xóa một dòng cũ thì chuỗi đứt từ
  dòng đó.

Trên giao diện, sổ luôn được ghi là **MÔ PHỎNG**: không phát hành, mua, bán hay hủy tín chỉ thật, không có giá,
không có giá trị pháp lý.

## Mã nguồn

| Phần | Tệp |
|---|---|
| Chuỗi hash, sê-ri, kiểm tra | `backend/services/assistant/carbon_registry.py` |
| Lưu trữ (bảng `carbon_registry_sim`, khóa `pg_advisory_xact_lock` khi ghi) | `backend/services/assistant/store.py` |
| Ghi sổ khi xác nhận đơn | `backend/services/assistant/orders.py` (`confirm_order`) |
| API | `GET /api/carbon-registry?limit=`, `GET /api/carbon-registry/{serial}` (`assistant/main.py`) |
| Trang web | `/carbon-registry`, `/carbon-registry/:serial` (`frontend/src/pages/CarbonRegistry.jsx`) |
| Nguồn pháp lý hiển thị | `frontend/src/lib/carbonMarketSources.js` |

Phần tiền (đóng góp VND) tách riêng: chỉ hiện khi có giá tín chỉ **và** tỷ giá, mỗi số kèm nguồn và ngày
(`CARBON_OFFSET_*`).

**Giá tín chỉ (từ 14/12/2026): 6,34 USD/tCO₂e.**
- Nguồn: Forest Trends' Ecosystem Marketplace. 2025. *State of the Voluntary Carbon Market 2025*. Washington DC: Forest Trends Association. Bảng 1, trang 6 ("Annual Total Voluntary Carbon Market Transaction Volume, Value, and Price per tCO2e for All Credits, 2023-2024"): năm 2024 giao dịch 84,4 MtCO₂e, 535,1 triệu USD, giá 6,34 USD/tCO₂e (2023: 112,4 MtCO₂e, 754,5 triệu USD, 6,71 USD). PDF: https://3298623.fs1.hubspotusercontent-na1.net/hubfs/3298623/SOVCM%202025/Ecosystem%20Marketplace%20State%20of%20the%20Voluntary%20Carbon%20Market%202025.pdf (truy cập 14/12/2026, đọc bằng `pdftotext`).
- Ý nghĩa: giá bình quân theo khối lượng của mọi tín chỉ tự nguyện do 82 đơn vị báo cho Ecosystem Marketplace trong năm 2024, lấy từ giao dịch thật. Báo cáo tự nhận khối lượng và giá trị là "cận dưới" của thị trường.
- Đây là **giá tham khảo**, không phải giá của một tín chỉ cụ thể mua cho đơn hàng; trang đơn ghi rõ điều này.
- Báo cáo tự lệch nhẹ: phần tóm tắt ghi "$6.37", bảng ghi $6.34. Dùng số trong bảng.
- Phương án khác đã cân nhắc: giá tín chỉ có nguồn gốc châu Á năm 2024 là 5,74 USD/tCO₂e (cùng báo cáo). Không chọn vì người bù carbon mua trên thị trường toàn cầu.
- Đã loại: 11,2 USD/tín chỉ "theo thống kê của Đại học Adelaide" trong bài VnExpress 14/10/2024 (https://vnexpress.net/ly-do-gia-tin-chi-carbon-nhay-mua-4785877.html) vì không tìm được số liệu gốc; Gold Standard Marketplace trả HTTP 429 mọi lần thử (13/12/2026).
- Ghi chú cũ ngày 13/12/2026 nói báo cáo này "chỉ có % thay đổi, không có USD/tấn" là sai: lần đó chỉ đọc trang giới thiệu, chưa đọc file PDF.

Ví dụ: laptop 300 kg CO₂e → 0,3 × 6,34 × 26.250 = 49.927,5 → **49.928 đ**.

## Căn cứ pháp lý (chỉ những câu đã đọc nguyên văn, truy cập 13/12/2026)

1. **Nghị định 323/2025/NĐ-CP (18/12/2025)**, bản tiếng Anh trên LuatVietnam:
   https://english.luatvietnam.vn/decree-no-323-2025-nd-cp-dated-december-18-2025-of-the-government-on-the-establishment-of-an-international-financial-center-in-vietnam-421966-doc1.html
   - Điều 3.1: "The International Financial Center is a unified legal entity operating in two locations: Ho Chi Minh City and Da Nang city."
   - Điều 3.4a: "green financial services"; Điều 3.4b: "pioneering the deployment and expansion of digital asset products"; Điều 5.4: "stock and commodity exchange area".
   - Trang chỉ đọc được khoảng 40k/90k ký tự. Không thấy câu nào nói về tín chỉ carbon trong phần đọc được.
2. **VCCI, 22/01/2026**, "Doanh nghiệp mua bán tín chỉ carbon qua tài khoản chứng khoán":
   https://www.vcci.com.vn/en/news/doanh-nghiep-mua-ban-tin-chi-carbon-qua-tai-khoan-chung-khoan
   - "Việt Nam sẽ thí điểm vận hành sàn giao dịch carbon trong nước đến hết ngày 31/12/2028".
   - Văn bản điều chỉnh: Nghị định 29/2026/NĐ-CP (19/1/2026). Nghị định 06/2022/NĐ-CP "được sửa đổi, bổ sung bởi Nghị định số 119/2025/NĐ-CP".
   - Bên giao dịch: "các cơ quan, tổ chức tham gia giao dịch". Bài không nói cá nhân được giao dịch.

## Chưa xác minh được, không dùng

- **"Tín chỉ carbon được coi là tài sản số"**: không trang nào đọc được nói như vậy. Nghị định 323 nhắc "digital
  asset products" như một hướng ưu tiên, không xếp tín chỉ carbon vào tài sản số. Đoạn tóm tắt người dùng gửi
  (dẫn Báo Đầu tư 06/12/2026, cổng VIFC-DN) cũng để "tín chỉ carbon" và "tokenization và tài sản số" thành hai
  nhóm riêng. Theo quyết định của người dùng (13/12/2026): không ghi câu này lên sản phẩm khi chưa có văn bản.
- Quyết định 232/QĐ-TTg (24/01/2025): link PDF trên binhdinh.gov.vn bị ngắt kết nối (ECONNRESET) cả hai lần.
- Nghị định 324/2025/NĐ-CP (tóm tắt KPMG): link trả HTTP 404.
- Bài VnExpress "Sàn giao dịch carbon vận hành thế nào" (5091338): HTTP 504 cả hai lần.
- Báo Đầu tư 06/12/2026, cổng VIFC-DN, Cổng TP. Đà Nẵng 28/02/2026: chưa đọc.

## Kiểm tra

- `assistant/tests/test_carbon_registry.py`: chuỗi và sê-ri, số kg giữ nguyên, phát hiện sửa hoặc xóa dòng cũ,
  đơn không có bù carbon không được ghi, tổng. Có một test ghi đồng thời 8 dòng vào Postgres, chỉ chạy khi có
  `TEST_POSTGRES_URL` trỏ tới một Postgres tạm (13/12/2026: container `postgres:16-alpine` tạm, 8/8 dòng, chuỗi
  hợp lệ).
- `assistant/tests/test_api.py`: đơn có bù carbon được ghi đúng một dòng khi xác nhận; đơn bị hủy hoặc không chọn
  bù carbon thì không được ghi.
- `frontend/.../CarbonRegistry.test.jsx`: nhãn mô phỏng, mọi nguồn có link https và ngày truy cập, không câu nào
  nói tín chỉ carbon là tài sản số, trang không có ô nhập liệu.
- Staging (13/12/2026): tạo đơn → xác nhận → `SIM-VN-000001`, 200 kg, `verify.ok = true`; smoke_e2e 18/18.

## Sàn mô phỏng (13/12/2026, người dùng yêu cầu)

- **Nguồn cung:** chỉ có một cách tạo đơn vị: xác nhận đơn thử có bù carbon. Số kg của đơn được phát hành vào ví
  thử của trình duyệt xác nhận. Không có dự án giả, không cấp phát, không số dư khởi đầu.
- **Ví:** trình duyệt giữ một chuỗi bí mật ngẫu nhiên; sổ và sổ lệnh chỉ hiện mã ví (16 ký tự đầu SHA-256), nên
  đọc sổ công khai không giả mạo được ví. Không đăng nhập: xóa dữ liệu trình duyệt là có ví mới, trống.
- **Lệnh:** mua / bán theo kg, giá đ/kg **do người dùng demo tự nhập**, ghi rõ "giá mô phỏng" ở mọi chỗ. Code không
  chứa giá nào. Khớp theo giá rồi thời gian, giá khớp = giá của lệnh đang chờ, một ví không khớp với chính nó.
  Phần đang rao bán bị giữ chỗ (không hủy để bù hay bán lại được) cho tới khi khớp hoặc hủy lệnh. Lệnh mua không
  kiểm tra số dư tiền vì không có tiền.
- **Hủy để bù:** ví hủy số kg của mình, có thể gắn với một đơn (`for_order`).
- **Chuỗi:** mỗi lần phát hành, khớp lệnh, hủy là một dòng trong chuỗi hash. Các dòng cũ (trước khi có sàn) giữ nguyên
  hash vì các trường mới chỉ được băm khi có mặt.
- **Giới hạn:** khóa trong tiến trình (một tiến trình uvicorn). Chạy nhiều worker thì phải chuyển sang khóa trong
  Postgres. Đây là bản demo cơ chế, không phải thị trường: một người có thể mở nhiều ví.
- **Kiểm tra:** `assistant/tests/test_sim_exchange.py` (9 test: phát hành từ đơn, không có đơn thì không có đơn vị,
  khớp giá rồi thời gian, không khớp chéo / tự khớp, giữ chỗ và hủy lệnh, hủy để bù, kiểm tra đầu vào, không lệch
  gram, hash dòng cũ), `test_api.py::test_sim_exchange_through_the_api`, gateway chuyển tiếp đúng một header, Postgres
  tạm. Staging qua tunnel (13/12/2026, 2 trình duyệt): ví A phát hành 200 kg → bán 120 kg giá 950; ví B mua 50 kg giá
  1.000 → khớp 50 kg giá 950 → hủy 20 kg; sổ: 4 dòng, chuỗi hợp lệ.

## Sàn carbon trong nước (HNX) — số liệu thật hiện trên bảng giá (truy cập 14/12/2026)

Hiện trong khung "Thị trường thật" của `/carbon-exchange` (`frontend/src/lib/realMarket.js`), chép đúng từ báo, không suy diễn:

- Sàn vận hành từ 29/06/2026 tại HNX, mã hạn ngạch **VN2025**, ngày giao dịch cuối cùng 24/12/2027, 511.473.846 hạn ngạch được phân bổ — https://doanhnghiepkinhtexanh.vn/hnx-chinh-thuc-van-hanh-san-giao-dich-carbon-trong-nuoc-a50245.html (bài 29/06/2026).
- Buổi sáng đầu tiên: 6 giao dịch, 1.210 hạn ngạch VN2025, giá 130.000–136.000 đ/tCO₂tđ, tổng hơn 161 triệu đồng; giao dịch thứ 7 vào tháng 9/2026 (không nêu ngày), 100 hạn ngạch, 132.000 đ/tấn; tổng 7 lệnh / 1.310 tấn trong 5 tháng; 0 mã tín chỉ được niêm yết — https://vietstock.vn/2026/12/5-thang-van-hanh-chi-7-giao-dich-khop-khi-nao-san-giao-dich-carbon-moi-nhon-nhip-768-1522615.htm (bài 11/12/2026).
- Bối cảnh (Quyết định 232/QĐ-TTg, Nghị định 29/2026/NĐ-CP) — https://dantri.com.vn/kinh-doanh/thong-tin-moi-ve-san-giao-dich-carbon-cua-viet-nam-20260704104938617.htm (bài 04/07/2026).
- 1 hạn ngạch = 01 tấn CO₂ hoặc CO₂ tương đương: Nghị định 06/2022/NĐ-CP sửa đổi bởi Nghị định 119/2025/NĐ-CP, Điều 19 khoản 1 điểm a, đọc qua bản đăng lại trên hoatieu.vn (không phải nguồn chính thức): https://hoatieu.vn/phap-luat/nghi-dinh-119-2025-nd-cp-233114.

Chưa có / chưa khớp:
- Không có giá mở cửa / cuối phiên theo ngày, không có link bảng giá carbon công khai của HNX trong các bài → không vẽ nến cho VN2025.
- Bài ngày khai trương ghi giá chào bán thấp nhất 135.000 đ và giá trị buổi sáng "hơn 100 triệu đồng", khác Vietstock (130.000 đ, hơn 161 triệu đồng); trang ghi cả hai.
- Định nghĩa "tín chỉ các-bon" tại Điều 3 bản hợp nhất hiện hành chưa đọc được (bản hợp nhất 112/VBHN-BNNMT là PDF không trích được chữ; bản 119/2025 trên vanphong.khanhhoa.gov.vn trả 404). Vì vậy ví mô phỏng không ghi "1 tín chỉ = 1 tấn".
