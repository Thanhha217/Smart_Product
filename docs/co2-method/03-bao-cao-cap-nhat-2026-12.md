# Báo cáo cập nhật: công thức CO₂, dữ liệu và chức năng

*CarbonSense AI. Tổng hợp ngày 14/12/2026.*

Bản này ghi lại mọi thay đổi kể từ [bản nộp 23/11/2026](01-ban-nop-cong-thuc-co2.md). Bản nộp cũ được giữ nguyên làm hồ sơ.

- Bản này chỉ **gom lại** các số đã đo. Không có phép đo mới.
- Mỗi số đều ghi ngày đo và tài liệu gốc. Chỗ nào chưa đo hoặc chưa làm được thì ghi rõ.
- "Web thật" là bản đang chạy: code `main`, database 796 sản phẩm. Tính năng chỉ nằm trên nhánh, chưa lên web thật, thì ghi **(nhánh, chưa merge)**.

---

## 0. Tóm tắt: khác gì so với bản nộp 23/11

| Mục | Bản nộp 23/11 | Hiện tại (14/12) |
|---|---|---|
| Phạm vi hàng | Đồ điện tử + điện gia dụng | **Chỉ 6 loại**: laptop, màn hình, máy tính bảng, điện thoại, đồng hồ, tai nghe. Không cào đồ gia dụng |
| Sản phẩm trên web | 7.389 dòng từ dump cũ (khử trùng từ 55.409) | **796 sản phẩm thật** từ 5 sàn, cào 07/12/2026; 100 % có CO₂ |
| Kho số CO₂ của hãng | 1.450 mẫu, chưa kiểm hết | **568 mẫu**, mỗi số đã đối chiếu với tài liệu gốc của hãng (118 do partner thu + 450 mẫu cũ) |
| Sản phẩm mang số của hãng | 37 | **98** |
| Hệ số lưới điện Việt Nam | 0,681 kg CO₂e/kWh (nghiên cứu ĐHBK) | **0,6187** (Công văn 11232/BNNMT-BĐKH, 30/09/2026). 0,681 chỉ dùng để thử độ nhạy |
| Bước B1 (trùng đúng mẫu) | Chỉ so tên | So tên **+ ghép tay theo đúng tin bán** (`product_urls`, do partner kiểm) |
| Tỷ lệ 4 giai đoạn vòng đời | Tỷ lệ điển hình, giả định | **Đọc từ 448 báo cáo của hãng.** 75 sản phẩm dùng tỷ lệ của chính báo cáo của nó |
| Kiểm định ước tính | 1.450 mẫu, MdAPE 20,9 % | 568 mẫu đã kiểm, MdAPE **20,7 %**, Spearman **0,879**; thêm phân tích độ nhạy và kiểm tra ngoài mẫu |
| Tìm kiếm | Chưa đo trên web thật | P@10 **0,83**, NDCG@10 **0,87** (39 câu thật) |
| Tìm bằng ảnh | CLIP B-32 | **Marqo-Ecommerce-L**: top-1 19,8 % → 43,2 % |
| Chức năng mới | – | Thông số kỹ thuật của sàn, bong bóng Hỏi AI, hiểu giá trong câu, bù carbon mô phỏng, sổ tín chỉ, bảng giá, ví điện tử chế độ thử |

---

## 1. Dữ liệu

### 1.1 Sản phẩm (database web thật, đo 12/12/2026)

| Mục | Số |
|---|---|
| Sản phẩm | **796**, cào ngày 07/12/2026, chỉ 6 loại |
| Theo loại | màn hình 155 · điện thoại 138 · tai nghe 135 · laptop 132 · đồng hồ 124 · máy tính bảng 112 |
| Theo sàn | Thế Giới Di Động 184 · Điện Máy Xanh 182 · FPT Shop 179 · CellphoneS 132 · Phong Vũ 119 |
| Ảnh | 1.111 ảnh, đủ cho cả 796 sản phẩm |
| Bảng thông số kỹ thuật của sàn | 763/796 |
| Có CO₂ | **796/796** |
| Nguồn CO₂ | số của hãng 98 · trung bình sản phẩm giống 265 · mô hình theo loại 433 |

Cách cào: bộ cào Scrapy chạy ngoài giờ cao điểm, tôn trọng robots.txt, có giới hạn tốc độ. Mỗi loại có giới hạn số tin, phụ kiện và máy đọc sách bị lọc ra ([../research/t5-crawler.md](../research/t5-crawler.md), [../research/t5-gpu-crawl.md](../research/t5-gpu-crawl.md)).

Dọn database (T4, 06/12/2026, có `pg_dump` trước): bỏ dòng trùng theo (URL, sàn), giá 0 đổi thành NULL (chưa có giá), thêm chỉ mục duy nhất để không nhập trùng lại ([../research/t4-db-cleanup.md](../research/t4-db-cleanup.md)).

### 1.2 Kho số CO₂ của hãng (bảng tra, không phải hàng bán)

File: `backend/services/etl-worker/data/seed/carbon_reference.json`. Chốt ngày 12/12/2026.

| Loại | Số mẫu |
|---|---|
| Laptop | 228 |
| Màn hình | 136 |
| Điện thoại | 97 |
| Máy tính bảng | 62 |
| Đồng hồ | 35 |
| Tai nghe | 10 |
| **Tổng** | **568** |

- **Quy tắc giữ lại:** chỉ giữ số đã mở tài liệu gốc của hãng để đối chiếu (trường `verification`), và chỉ trong 6 loại đang cào.
- **Đã bỏ khỏi kho cũ 1.450 dòng:** số Boavizta chưa đối chiếu, số EcoAmazon (do mô hình tính, không phải số hãng), các báo cáo Dell không tải được, mọi loại ngoài 6 loại. Kho cũ vẫn xem lại được ở commit `428a96b`.
- **Số do partner thu (12/2026):** 684 dòng, 174 dòng có số; sau khi gộp trùng còn 118 mẫu. Dòng "đúng mẫu" mang danh sách tin bán (`product_urls`) để bước B1 dùng thẳng; dòng "cùng dòng máy, khác cấu hình" chỉ làm mẫu tham chiếu cho B2 và B3b ([../research/partner-pcf-recompute.md](../research/partner-pcf-recompute.md)).
- Kho chỉ dùng để tra cứu khi tính CO₂ (B1, B2, B3b). Mẫu tham chiếu **không bao giờ hiện như hàng bán**, vì không có giá, ảnh và thông số thật từ sàn Việt Nam.

Khi đưa 568 số đã kiểm lên web thật (12/12/2026, có backup trước khi sửa):

| | Trước | Sau |
|---|---|---|
| Số tham chiếu | 1.450 (chưa kiểm hết) | 568 (đã kiểm hết) |
| Sản phẩm mang số của hãng | 37 | 98 |
| Trung bình sản phẩm giống | 304 | 265 |
| Mô hình theo loại | 455 | 433 |
| Tổng `co2e_kg` của 796 sản phẩm | 129.994 kg | 121.451 kg |
| Sản phẩm không có CO₂ | 0 | 0 |

752/796 sản phẩm đổi số. Tỷ lệ mới/cũ có trung vị 0,967; 23 sản phẩm giảm dưới 0,5 lần (phần lớn là laptop nay có số của hãng), 2 sản phẩm tăng quá 2 lần.

### 1.3 Tỷ lệ giai đoạn vòng đời đọc từ báo cáo của hãng

File: `backend/services/etl-worker/green/data/reference_stage_shares.json`, đọc từ PDF ngày 12/12/2026 ([../research/stage-shares-from-reports.md](../research/stage-shares-from-reports.md)).

- **448 mẫu có tỷ lệ:** laptop 184 · màn hình 120 · điện thoại 74 · máy tính bảng 42 · đồng hồ 21 · tai nghe 7.
- **40 dòng bị loại, có lý do:** 17 không in tỷ lệ cho đúng cấu hình, 10 ghi "<1 kg" trên tổng dưới 100 kg, 7 thiếu giai đoạn, 3 file hỏng, 2 tổng lệch, 1 biểu đồ không có tên.

Trung vị tỷ lệ theo loại (sản xuất / vận chuyển / sử dụng / thải bỏ, %):

| Loại | Sản xuất | Vận chuyển | Sử dụng | Thải bỏ |
|---|---|---|---|---|
| Laptop | 77,1 | 5,0 | 17,7 | 0,2 |
| Màn hình | 65,6 | 6,3 | 27,6 | 0,5 |
| Điện thoại | 79,0 | 3,0 | 17,0 | 1,0 |
| Máy tính bảng | 80,2 | 5,9 | 12,9 | 1,0 |
| Đồng hồ | 77,2 | 10,9 | 10,9 | 1,0 |
| Tai nghe | 65,9 | 16,1 | 10,4 | 7,6 |

### 1.4 Dataset 10.000 sản phẩm cũ

`data/co2-catalogue/danh_sach_10000_san_pham_co2.csv` vẫn còn trong repo, nhưng **không dùng làm mẫu tham chiếu**. Lý do: 8.550 dòng Amazon trong đó là số do mô hình tính, không phải số do hãng công bố. Số độ phủ 74 % ở §5.5 của bản nộp cũ là đo trên bộ này, không phải trên sản phẩm của web.

---

## 2. Công thức CO₂ hiện hành

Code: `backend/services/etl-worker/data/process/carbon_estimator.py::estimate_product_co2e`. Hệ thống chạy lần lượt từng bước và dừng ở bước đầu tiên ra số. Kết quả lưu ở `product.co2e_kg`; web, MCP và đơn hàng chỉ đọc cột này, không tính lại.

| Bước | Điều kiện | Nhãn nguồn · độ tin cậy | Thay đổi so với 23/11 |
|---|---|---|---|
| B0 | Đã có số cho cùng `product_url` | dùng lại | – |
| B1a | Tin bán nằm trong `product_urls` của một mẫu đúng mẫu (`green/manufacturer_matches.py`) | `manufacturer` · 0,9 | **Mới.** Ghép tay, do tên ở sàn hiếm khi trùng nguyên văn tên trong báo cáo (vd. "AirPods 5" và "AirPods 5 with Wireless Charging Case") |
| B1b | Tên mẫu ≥ 3 từ nằm nguyên trong tên sản phẩm (`green/matching.py`) | `manufacturer` · 0,9 | Giữ nguyên; dấu "+" đã sửa |
| B2 | 5 mẫu giống nhất theo CLIP, bỏ số ngoài [trung vị ÷ 8; trung vị × 8], giữ cosine ≥ 0,66, lấy trung bình | `neighbor_average` · 0,5 | Giữ nguyên |
| B3a | Đồ điện gia dụng: công thức vòng đời | `lifecycle_formula` · 0,25–0,35 | Hệ số lưới đổi sang 0,6187. **Không sản phẩm nào trên web đi qua bước này**, vì không còn cào đồ gia dụng |
| B3b | Loại có ≥ 4 mẫu: mức giữa của loại (hoặc của hãng nếu hãng có ≥ 3 mẫu) × (inch ÷ inch chuẩn)^β | `category_model` · 0,35 | Giữ nguyên; mức của loại tính lại trên 568 mẫu |
| B3c | Theo giá × hệ số US EPA (EEIO) | `eeio_price` · 0,15 | Giữ trong code; không sản phẩm nào trên web dùng |
| B4 | Không bước nào áp dụng được | NULL (để trống) | – |

Các mức độ tin cậy vẫn là đặt tay, chưa hiệu chỉnh từ sai số.

### 2.1 Công thức từng bước

Công thức B1, B2, B3b, B3c giữ nguyên như §2.1–2.5 của [bản nộp](01-ban-nop-cong-thuc-co2.md). Tóm tắt:

$$
\mathrm{CO_2^{nn}}(p)=\frac{1}{|N_\tau|}\sum_{r\in N_\tau}\mathrm{CO_2}(r),\qquad
N_\tau=\{r\in N_5(p):\ m/8\le \mathrm{CO_2}(r)\le 8m,\ \cos(\mathbf e_p,\mathbf e_r)\ge 0{,}66\}
$$

$$
\ln\mathrm{CO_2^{cat}}(p)=\operatorname{med}_{r\in\mathcal R_c}\ln\mathrm{CO_2}(r)+\delta_b+\beta_c\ln(\text{inch}_p/\text{inch}^{ref}_c)
$$

với màn hình $\beta=0{,}81$, cỡ chuẩn 23,8"; laptop $\beta=0{,}53$, cỡ chuẩn 14".

Công thức vòng đời B3a (chỉ cho đồ gia dụng, hiện không dùng trên web):

$$
\mathrm{CO_2^{life}} = E_{emb} + L\cdot(AEC\cdot EF_{VN} + R_{leak}) + E_{eol},\qquad EF_{VN}=0{,}6187
$$

Ví dụ trong bản nộp (máy lạnh Daikin 1,5 HP, nhãn 820 kWh/năm) nay ra **5.786 kg** với 0,6187, thay cho 6.297 kg với 0,681.

### 2.2 Tách 4 giai đoạn để hiển thị

Code: `green/lifecycle.py`. Tổng 4 giai đoạn luôn bằng đúng `co2e_kg`; phép tách chỉ để hiển thị.

1. **Sản phẩm có số của hãng:** dùng tỷ lệ in trong chính báo cáo đó (`manufacturer_report`). Hiện áp dụng cho 75/98 sản phẩm.
2. **Sản phẩm còn lại:** dùng trung vị tỷ lệ của các báo cáo hãng cùng loại (`category_reports`). Loại phải có ít nhất 5 báo cáo. Hiện áp dụng cho 721 sản phẩm.
3. **Dự phòng:** tỷ lệ điển hình giả định (`green/data/stage_shares.json`), có nhãn "giả định" trên giao diện. Hiện không sản phẩm nào dùng.

### 2.3 Điểm xanh và xếp hạng

Giữ nguyên như bản nộp.

- **Điểm xanh 0–5:** $G=\operatorname{clip}_{[0,5]}\big(5\ln(U_c/\mathrm{CO_2})/\ln(U_c/L_c)\big)$. Khoảng $[L_c,U_c]$ theo loại nằm trong `db-search/green_score.py`, ví dụ laptop 60–1.000 kg, điện thoại 10–200 kg, tai nghe 1–80 kg.
- **Xếp hạng weighted RRF:** $S=\frac{1}{60+\rho_{rel}}+0{,}2\cdot\frac{1}{60+\rho_{co2}}$ (`ranking_system/rrf.py`). Sản phẩm thiếu CO₂ nhận hạng giữa.

---

## 3. Kết quả đo CO₂

### 3.1 Kiểm định ước tính, bỏ cả dòng máy (E5, 568 mẫu, 12/12/2026)

Mỗi mẫu được ước tính từ các mẫu còn lại, sau khi giấu cả dòng máy của nó.

| Cách | MdAPE | Lệch > 2 lần | Spearman | Đúng thứ tự cặp trong loại |
|---|---|---|---|---|
| Trung vị loại | 19,4 % | 6,9 % | 0,833 | 37,6 % |
| Trung vị hãng | 20,9 % | 6,2 % | 0,873 | 51,4 % |
| **Mô hình theo loại B3b (đang dùng)** | **20,7 %** | **6,7 %** | **0,879** | 52,2 % |

Theo loại (B3b): màn hình 13,8 % · laptop 20,6 % · điện thoại 23,6 % · máy tính bảng 24,2 % · đồng hồ 36,3 % · tai nghe 54,4 % (tai nghe chỉ có 10 mẫu).

**Cách đọc:** khoảng 93 % số ước tính nằm trong khoảng 2 lần số thật. Nhưng thứ tự trong cùng loại chỉ đúng khoảng một nửa số cặp, nên CO₂ chỉ dùng để phá thế hòa khi xếp hạng.

### 3.2 Độ nhạy (E6, biểu đồ tornado, 12/12/2026)

Chuỗi B2 → B3b (MdAPE 22,9 %, ρ 0,87):

| Thay đổi | MdAPE đổi |
|---|---|
| Số láng giềng k = 3 / k = 10 | +2,4 / −0,6 điểm % |
| Bỏ hẳn B2 | −2,2 điểm % |
| Ngưỡng giống 0,60 / 0,72 | −0,6 / +0,1 điểm % |
| Lọc ngoại lai ×4 / ×16 | +0,2 / −0,3 điểm % |

Riêng B3b: bỏ mức của hãng làm MdAPE giảm 1,6 điểm % nhưng Spearman giảm 0,879 → 0,861; số mũ kích thước ảnh hưởng dưới 0,6 điểm %, vì chỉ 15/136 tên màn hình và 43/228 tên laptop đọc được số inch.

**Kết luận:** đổi từng tham số trong khoảng hợp lý, sai số đổi dưới 2,5 điểm %.

**Điểm cần xem lại:** trên bộ mẫu, chuỗi có B2 sai 22,9 %, cao hơn B3b một mình (20,7 %). Chưa kết luận, vì 94 % mẫu tham chiếu tìm được láng giềng, trong khi trên web thật chỉ 265/796 sản phẩm đi B2, và câu truy vấn là tên mẫu chứ không phải tên ở sàn.

### 3.3 Kiểm tra ngoài mẫu bằng số partner (11/12/2026)

Số partner chưa từng nằm trong kho mẫu, nên 72 tin bán vừa có số hãng là bộ kiểm tra độc lập cho chuỗi ước tính cũ (41 mẫu máy; các tin cùng mẫu không độc lập nhau). Chi tiết: [../research/partner-pcf-recompute.md](../research/partner-pcf-recompute.md).

| Nhóm | n | MdAPE | Ước tính ÷ số hãng (trung vị) | Lệch > 2 lần |
|---|---|---|---|---|
| Tất cả | 72 | 19,5 % | 1,14 | 21 |
| B2 trung bình mẫu giống | 63 | 16,7 % | 1,09 | 20 |
| B3b mô hình theo loại | 9 | 32,7 % | 1,33 | 1 |
| Laptop | 27 | **110,9 %** | 2,11 | 14 |
| Màn hình | 13 | 30,2 % | 1,12 | 5 |
| Điện thoại | 11 | 24,9 % | 1,25 | 0 |

Ước tính cũ cho laptop **cao gấp khoảng 2 lần** số hãng. Đây là lý do chính để thay số ước tính bằng số hãng ngay khi có.

### 3.4 Giá trị cho người mua: lựa chọn xanh hơn cùng tầm giá (12/12/2026)

Cách tính (SQL chỉ đọc trên database thật): với mỗi sản phẩm, tìm sản phẩm **cùng loại, giá trong ±15 %** có CO₂ thấp nhất.

| Phạm vi | Sản phẩm | Có lựa chọn xanh hơn | Giảm CO₂ (trung vị) |
|---|---|---|---|
| Tất cả | 796 | 524 (66 %) | 35,1 % |
| Màn hình | 155 | 139 | 68,0 % |
| Laptop | 132 | 117 | 34,9 % |
| Điện thoại | 138 | 105 | 29,1 % |
| Máy tính bảng | 112 | 82 | 26,8 % |
| Đồng hồ | 124 | 44 | 60,9 % |
| Tai nghe | 135 | 37 | 51,5 % |
| **Chỉ số hãng so với số hãng** | 98 | 46 | **31,4 %** |

Dòng cuối là số chắc nhất, vì cả hai bên đều là số hãng công bố. Các dòng khác có số ước tính. Riêng màn hình, cùng giá có thể khác kích thước.

### 3.5 Trọng số CO₂ trong xếp hạng (E4, 12/12/2026)

| Trọng số CO₂ | 0 | 0,1 | **0,2 (đang chạy)** | 0,5 | 1 |
|---|---|---|---|---|---|
| NDCG@10 | 0,803 | 0,804 | **0,806** | 0,782 | 0,745 |
| CO₂ trung bình top-10 (kg) | 180,5 | 180,5 | 180,4 | 179,7 | 175,7 |

Ở mức 0,2, thêm CO₂ không làm kết quả kém liên quan đi. Nhưng CO₂ của top-10 cũng gần như không đổi, vì mỗi câu chỉ có 12 ứng viên cho 10 chỗ.

---

## 4. Chức năng

| Chức năng | Mô tả | Code chính | Trạng thái |
|---|---|---|---|
| **Tìm sản phẩm (Find)** | Hiểu loại, hãng, ngân sách, "ít CO₂" từ câu tiếng Việt / Anh, gõ không dấu; khi quá ít kết quả thì tự nới theo quy tắc ghi rõ, không bỏ ngân sách/hãng/loại | `db-search/search_api.py`, `search_query.py` | Web thật |
| **Tìm bằng ảnh** | Tải ảnh lên → Marqo-Ecommerce-L (1024 chiều) → ảnh giống nhất → sản phẩm → xếp theo độ giống + RRF CO₂; lỗi thì tự quay về CLIP B-32 | `ranking_system/marqo_search.py`, `clip-provider/marqo_image.py` | Web thật (PR #74) |
| **Thông số kỹ thuật** | Dòng thông số đúng chữ của sàn, số đọc ra kèm dòng gốc, chia theo bộ phận, bản tiếng Anh dịch bằng bảng commit sẵn (số giữ bằng placeholder) | `db-search/spec_api.py`, `spec_translate.py` | Web thật |
| **Thẻ CO₂ và sách CO₂** | Điểm xanh 0–5, nguồn số, độ tin cậy, các mẫu đã dùng (có link báo cáo), công thức thế số, 4 giai đoạn | `green/explain.py`, `green/lifecycle.py` | Web thật |
| **Món xanh hơn** | Gợi ý sản phẩm ít CO₂ hơn nhưng vẫn dùng được cho cùng nhu cầu (không đổi máy gaming lấy máy thường, không giảm RAM, màn hình không nhỏ hơn quá 2 inch) | `db-search/fitness.py` | Web thật |
| **So sánh** | Tối đa 4 sản phẩm cạnh nhau | `frontend/src/lib/compare.js`, `GET /api/compare` | Web thật |
| **Bong bóng Hỏi AI** | Trả lời bằng trang có bảng, biểu đồ; AI chỉ viết chữ có placeholder, server điền số từ database; câu AI tự viết số bị chặn | `assistant/pages.py`, `page_spec.py` | Web thật |
| **Hiểu giá trong câu** | "tầm 20 triệu" (±20 %, nới dần tới ±50 %), "dưới", "trên", "từ X đến Y", "rẻ nhất", "cao cấp nhất"; chạy trước AI, AI không đổi được thứ tự | `assistant/price_intent.py` | Web thật |
| **Trang phương pháp, Thế giới CO₂, Sách lật** | Giải thích công thức bằng ví dụ thật, bản đồ 5 chặng, mô phỏng nếu-thì (có nhãn "mô phỏng") | `pages/Method.jsx`, `World.jsx`, `Story.jsx` | Web thật |
| **MCP cho ChatGPT** | Cùng số CO₂ qua công cụ chỉ đọc | `mcp-server/` | Web thật |
| **Đơn hàng thử** | Đặt và xác nhận đơn ở chế độ thử; không có ô thẻ, ngân hàng, ví thanh toán | `assistant/orders.py` | Web thật |
| **Bù carbon mô phỏng** | Tùy chọn trên đơn thử. Số tiền = kg CO₂e ÷ 1000 × giá chứng chỉ × tỷ giá; giá và tỷ giá phải có nguồn, thiếu thì không hiện số tiền | `assistant/carbon_offset.py` | **(nhánh, chưa merge)** |
| **Sổ tín chỉ mô phỏng** | Mỗi đơn có bù carbon → một dòng `SIM-VN-000001…`, nối chuỗi SHA-256 với dòng trước, kiểm được cả chuỗi | `assistant/carbon_registry.py`, trang `/carbon-registry` | **(nhánh, chưa merge)** |
| **Sàn tín chỉ mô phỏng** | Ví thử có thể bán / mua (giá do người dùng nhập) và hủy để bù; mọi giao dịch nối vào chuỗi hash | `assistant/sim_exchange.py` | **(nhánh, chưa merge)**; web không còn giao diện đặt lệnh, API vẫn còn |
| **Bảng giá carbon** | Kiểu bảng giá chứng khoán: TC, mở cửa, cao, thấp, cuối phiên, +/-, %, KL, xu hướng 3 tháng; bấm mã → nến theo phiên | `pages/CarbonBoard.jsx`, `CarbonSymbol.jsx` | **(nhánh, chưa merge)** |
| **Ví điện tử chế độ thử** | Nhập số di động Việt Nam → xem tín chỉ mô phỏng của số đó (đang sở hữu, đang rao bán, còn dùng được, lịch sử); chỉ lưu số đã che và mã HMAC | `exchange/PhoneWallet.jsx`, `assistant/sim_auth.py` | **(nhánh, chưa merge)** |

**Về dữ liệu của bảng giá:** 9 mã có đuôi `-M` (RUNG-M, NGAP-M…) là **mã mẫu đặt ra**. Giá của chúng sinh ngẫu nhiên (seed 20261214, 65 phiên 14/09–11/12/2026), không có nguồn, không phải giá thị trường; trang ghi rõ "DỮ LIỆU MẪU". Mã CO2E-SIM chuyển được sang giá lấy từ các lệnh đã khớp trên sàn mô phỏng. Khung "Thị trường thật" bên dưới chỉ liệt kê các lệnh khớp của mã VN2025 trên sàn carbon HNX theo báo chí, có nguồn trong [../research/carbon-registry-sim.md](../research/carbon-registry-sim.md).

**Về ví điện tử:** không đăng nhập, không mã xác nhận, nên ai nhập số nào cũng xem được ví của số đó. Đây không phải xác thực. Tín chỉ là mô phỏng, không có giá trị tiền hay giá trị pháp lý.

---

## 5. Kết quả đo tìm kiếm và trợ lý AI

| Phép đo | Kết quả | Ngày, nơi đo |
|---|---|---|
| Tìm chữ, trang Find (39 câu thật, top-10) | P@5 0,867 · **P@10 0,828** (CI 95 % 0,73–0,92) · **NDCG@10 0,872** (0,81–0,93) · MRR 0,962 | 12/12, web thật |
| Trước và sau sửa tìm không rỗng | P@10 0,22 → 0,83; câu không ra kết quả 23/39 → 0/39 | 09/12 → 12/12 |
| Tốc độ (p50, 20 lần mỗi loại) | tìm 13 ms tại máy chủ, 49 ms qua Internet; CO₂ một sản phẩm 14 ms; mở trang 0,35 s | 12/12, web thật |
| Tìm bằng ảnh (81 ảnh) | top-1 19,8 % → **43,2 %**; top-5 44,4 % → **71,6 %** | 10/12, staging |
| Trợ lý AI (12 câu demo, gpt-4o) | 12/12 trả lời bình thường; **33/33** gợi ý đúng loại và ngân sách; p50 4,5 s, chậm nhất 6,4 s | 12/12, web thật |
| Bộ chặn số AI tự viết | 6 câu bị chặn trong 12 trang; không câu nào tới người dùng | 12/12 |

Nhãn độ liên quan (0–3) do LLM chấm (GPT-5, rồi gpt-5.1), **chưa có người kiểm**. Chi tiết: [../research/t18-text-search.md](../research/t18-text-search.md), [../research/find-search-zero-results.md](../research/find-search-zero-results.md), [../research/image-search-marqo.md](../research/image-search-marqo.md), [../research/t33-assistant-audit.md](../research/t33-assistant-audit.md).

---

## 6. Hạn chế và việc chưa làm được

| Hạn chế | Ảnh hưởng / lý do |
|---|---|
| Chỉ 98/796 sản phẩm có số của hãng | Phần còn lại là ước tính (sai trung vị khoảng 21 %), giao diện ghi rõ nguồn |
| Đồng hồ và tai nghe ước tính kém (MdAPE 36 % và 54 %) | Ít mẫu tham chiếu (35 và 10) |
| Thứ tự trong cùng loại chỉ đúng khoảng 52 % số cặp | CO₂ chỉ dùng để phá thế hòa (trọng số 0,2) |
| Phần "sử dụng" trong báo cáo hãng tính theo lưới EU / Mỹ / toàn cầu | Chưa tính lại theo lưới Việt Nam 0,6187 |
| 23/98 sản phẩm có số hãng chưa có tỷ lệ giai đoạn riêng | Dùng trung vị cùng loại |
| Độ tin cậy 0,9 / 0,5 / 0,35… đặt tay | Chưa hiệu chỉnh từ sai số |
| Nhãn đánh giá tìm kiếm do LLM chấm | **E1** (so LLM với người): chưa có nhãn người; bảng 195 cặp đang chờ điền |
| Bộ 28 sản phẩm của thử nghiệm cũ không có trong repo | **T22** chưa chạy lại được |
| Tìm bằng ảnh còn xa mục tiêu > 90 % | Máy tính bảng top-1 chỉ 15,4 %; mẫu mỗi loại nhỏ (7–21 ảnh) |
| Bù carbon chưa có số tiền | Chưa tìm được giá chứng chỉ có nguồn: Gold Standard Marketplace trả lỗi 429 mọi lần thử; báo cáo Ecosystem Marketplace 2025 chỉ có % thay đổi. Tỷ giá đã có nguồn (Vietcombank 26.250 đ/USD, 13/12/2026) |
| Bảng giá dùng dữ liệu mẫu | Chưa có nguồn giá carbon theo phiên; không được so sánh như số thật |
| Script E5 dùng hệ số lưới cũ ở bảng phụ đồ gia dụng | Cần sửa script (không ảnh hưởng 6 loại đang bán) |
| Bài báo chưa cập nhật | **T24** |
| Tính năng bù carbon, sổ tín chỉ, bảng giá, ví | Nằm trên nhánh, chưa lên web thật do đang đóng băng web trong lúc chấm |

---

## 7. Cách chạy lại

```bash
# Kiểm định ước tính bỏ cả dòng máy (E5)
python scripts/research/eval_co2_methods.py
# Tính lại CO₂ với kho mẫu hiện tại, chỉ báo cáo (không ghi database)
cd backend/services/etl-worker && python -m tools.recompute_co2
# Kiểm tra trợ lý AI trên bộ câu cố định
python scripts/research/assistant_audit.py --out <thư mục kết quả>
# Toàn hệ thống (Docker đang chạy)
python scripts/demo/smoke_e2e.py
```

Dữ liệu thô của các lần đo 08–14/12/2026 (`docs/research/data/<ngày>/`) được giữ cục bộ, không đẩy lên git. Mỗi thư mục có README ghi lệnh chạy lại.

## Nguồn

- Hệ số lưới điện Việt Nam 2024: 0,6187 kg CO₂e/kWh, Công văn 11232/BNNMT-BĐKH ngày 30/09/2026 của Bộ Nông nghiệp và Môi trường (thuvienphapluat.vn, truy cập 11/12/2026).
- Số CO₂ của hãng: link báo cáo gốc nằm trong từng dòng của `carbon_reference.json` (trường `source_url`, `verification`).
- Tỷ giá USD: Vietcombank, giá bán 26.250 đ, feed 13/12/2026 12:19:12, https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx (truy cập 13/12/2026).
- Điểm xanh: Kalisvaart et al. 2025 (arXiv 2503.17201). Xếp hạng: Vestrum et al. 2026 (arXiv 2606.04550). EEIO: US EPA Supply Chain GHG Emission Factors v1.3.
- Nguồn pháp lý về tín chỉ carbon và sàn HNX: [../research/carbon-registry-sim.md](../research/carbon-registry-sim.md).
