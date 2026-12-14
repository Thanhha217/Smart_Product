# Tổng hợp toàn bộ công việc đã làm

*CarbonSense AI. Tổng hợp ngày 14/12/2026.*

Nguồn tổng hợp:
- 80 pull request trên GitHub;
- checklist [../TASKS.md](../TASKS.md);
- các tài liệu đo trong [../research/](../research/).

Số liệu chi tiết, công thức và hạn chế nằm trong [03-bao-cao-cap-nhat-2026-12.md](03-bao-cao-cap-nhat-2026-12.md).

---

## 1. Giai đoạn đầu (PR #1–#19): khung hệ thống

- Bộ cào cho các sàn Thế Giới Di Động, Phong Vũ, Lazada; chuẩn hóa danh mục.
- Dịch vụ db-search, mô hình xếp hạng, trang web chính, chạy LLM cục bộ.
- Hiển thị CO₂ đầu tiên; bài báo khoa học (`paper/`).

## 2. Bản nộp 23/11/2026 (PR #20–#30): CO₂ là trọng tâm

- **Công thức CO₂ theo chuỗi ưu tiên:**
  1. trùng đúng mẫu;
  2. trung bình mẫu giống;
  3. ba cách dự phòng;
  4. không có căn cứ thì để trống.

  Mỗi số có nhãn nguồn và độ tin cậy ([01-ban-nop-cong-thuc-co2.md](01-ban-nop-cong-thuc-co2.md)).
- **Điểm xanh 0–5** (so trong cùng loại) và **xếp hạng weighted RRF** (CO₂ chỉ để phá thế hòa, trọng số 0,2).
- Trang AI do máy sinh: AI chỉ viết chữ có placeholder, server điền số từ database.
- MCP cho ChatGPT; đơn hàng thử (không thanh toán thật).
- Sách CO₂, Thế giới CO₂, trang phương pháp CO₂, so sánh, thu cũ đổi mới, giỏ hàng có AI mua giúp.

## 3. Giai đoạn 1: gỡ những gì làm sai kết quả (PR #31–#38)

| Việc | Kết quả |
|---|---|
| T1 | Bỏ ghim sản phẩm demo khỏi thứ tự tìm kiếm |
| T2 | Huấn luyện lại mô hình xếp hạng trên ứng viên thật, bỏ dòng giả |
| T3 | Chế độ mock hiện nhãn "DỮ LIỆU MẪU" trên toàn trang |

## 4. Giai đoạn 2: dữ liệu thật (PR #39–#55)

| Việc | Kết quả |
|---|---|
| T5 Cào lại | Bộ cào 6 loại × 5 sàn, tôn trọng robots.txt, giới hạn số tin mỗi loại, lọc phụ kiện. Cào thật 07/12/2026: **796 sản phẩm** |
| T4 Dọn database | Bỏ dòng trùng theo (URL, sàn), giá 0 thành NULL, chỉ mục duy nhất để không nhập trùng lại |
| T6 Ảnh | **1.111 ảnh**, đủ cho cả 796 sản phẩm |
| T7 Thông số kỹ thuật | **763/796** sản phẩm có bảng thông số thật của sàn; bản tiếng Anh; "Inside the machine" dùng ảnh thật thay cho 5 laptop gõ tay |
| Hạ tầng | Stack staging tách riêng khỏi web thật; tên hiển thị gọn; sửa lỗi Kafka consumer bị đẩy ra khi xử lý chậm |

## 5. Giai đoạn 3: CO₂ có nguồn (PR #76–#80)

| Việc | Trước | Sau |
|---|---|---|
| Kho số CO₂ của hãng | 1.450 mẫu, chưa kiểm hết | **568 mẫu đã đối chiếu tài liệu gốc** (118 partner + 450 cũ) |
| Sản phẩm mang số của hãng | 37 | **98** |
| Tỷ lệ 4 giai đoạn vòng đời | Tỷ lệ điển hình, giả định | Đọc từ **448 báo cáo hãng**; 75 sản phẩm dùng tỷ lệ của chính báo cáo |
| Hệ số lưới điện Việt Nam | 0,681 | **0,6187** (Công văn 11232/BNNMT-BĐKH, 30/09/2026) |
| Bước trùng đúng mẫu | Chỉ so tên | Thêm ghép tay theo đúng tin bán (`product_urls`) |

Trang Thế giới CO₂ và trang phương pháp ghi rõ tỷ lệ giai đoạn lấy từ đâu (PR #77, #80).

## 6. Giai đoạn 4: tìm kiếm và trợ lý AI (PR #56–#75)

| Việc | Kết quả |
|---|---|
| T17 Tìm bằng ảnh | Chuyển sang Marqo-Ecommerce-L: top-1 **19,8 % → 43,2 %**, top-5 **44,4 % → 71,6 %** (81 ảnh) |
| T18 / T18b Tìm bằng chữ | P@10 **0,22 → 0,83**; câu không ra kết quả **23/39 → 0/39** |
| Đánh giá embedding chữ | bge-m3 + reranker P@10 0,761 so với 0,626 (chưa bật) |
| T33 Bong bóng Hỏi AI | Có ở mọi trang; hiểu giá trong câu ("tầm 20 triệu", "dưới…", "cao cấp nhất"); gọi MCP bên trong chatbot |
| Dọn giao diện | Bỏ tiếng Pháp; bỏ chip đổi trả / bảo hành không có nguồn; sách CO₂ mở dạng cửa sổ |

## 7. Giai đoạn 5: đánh giá (đo 12/12/2026)

| Phép đo | Kết quả |
|---|---|
| E2 Tìm kiếm (39 câu thật) | P@10 0,83 · NDCG@10 0,87 · MRR 0,96 |
| E4 Trọng số CO₂ trong xếp hạng | NDCG@10 0,806 (có CO₂) so với 0,803 (không) |
| E5 Ước tính CO₂ (568 mẫu, giấu cả dòng máy) | Sai số trung vị 20,7 %, tương quan thứ tự 0,879, 93 % trong khoảng ×2 |
| E6 Độ nhạy | Đổi từng tham số → sai số đổi < 2,5 điểm % |
| T23 Trợ lý AI (12 câu demo) | 33/33 gợi ý đúng loại và ngân sách; p50 4,5 s |
| Lựa chọn xanh hơn cùng tầm giá | 66 % sản phẩm có lựa chọn xanh hơn, giảm trung vị 35,1 % (chỉ số hãng: 31,4 %) |
| Tốc độ | Tìm 49 ms qua Internet; mở trang 0,35 s |

## 8. Chưa merge (chờ hết đóng băng web thật)

| Nhánh | Nội dung |
|---|---|
| `feature/carbon-offset-test` | Bù carbon mô phỏng trên đơn thử; sổ tín chỉ mô phỏng nối chuỗi SHA-256 |
| `feature/exchange-ui-phone-login` | Sàn tín chỉ mô phỏng (mua / bán / hủy để bù); đăng nhập số điện thoại chế độ thử |
| `feature/carbon-board-wallet` | Bảng giá kiểu chứng khoán (9 mã mẫu, ghi rõ "DỮ LIỆU MẪU"); ví điện tử theo số điện thoại; khung số liệu thật của sàn carbon HNX |
| `feature/text-retrieval-bge-m3` | Tầng lấy ứng viên bằng bge-m3 (chưa bật) |
| `docs/report-update-2026-12` | Báo cáo cập nhật và file tổng hợp này |

## 9. Chưa làm được, tạm hoãn hoặc đã bỏ

| Loại | Việc | Lý do |
|---|---|---|
| Bỏ (quyết định của nhóm, 08/12) | T19 gom giá nhiều sàn, T20 điểm uy tín người bán | Không làm trong bản thi |
| Tạm hoãn | T8 mở đồ gia dụng, T10 kiểm định công thức đồ gia dụng | Ngoài phạm vi 6 loại |
| Thiếu dữ liệu | E1 so giám khảo AI với người | Chưa có nhãn người; 195 cặp đang chờ điền |
| Thiếu dữ liệu | T22 chạy lại bộ 28 sản phẩm | Bộ này không có trong repo |
| Thiếu dữ liệu | Số tiền bù carbon | Chưa có giá chứng chỉ có nguồn |
| Chưa làm | T24 cập nhật bài báo | |
| Chưa làm | T11 quét lại ngưỡng 0,66, T12 tên tiếng Việt, T13 hiệu chỉnh độ tin cậy | |
| Chưa làm | T25–T32 vận hành, bảo mật, triển khai, CI | |
| Lỗi có từ trước | 4 test `TestParserIntegration` hỏng; `npm run lint` không chạy được vì thiếu `eslint.config.js` | |
| Cần người quyết định | Q1 thiết bị IoT, Q2 thanh toán thật (đang cấm), Q3 xóa dữ liệu huấn luyện cũ | |

Ghi chú: nhiều ô trong [../TASKS.md](../TASKS.md) còn để trống dù việc đã xong (T4, T5, T7, T9, T17); checklist đó chưa được cập nhật theo thực tế.
