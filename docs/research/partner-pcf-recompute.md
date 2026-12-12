# Tính lại CO₂ với số hãng công bố do partner thu (11/12/2026)

## Đầu vào

| Dữ liệu | Số dòng | Ghi chú |
|---|---|---|
| Sản phẩm trên DB thật (chỉ đọc) | 796 tin bán = 684 mẫu | xuất ngày 11/12/2026 |
| Mẫu tham chiếu hiện có (`carbonreference`) | 1.450 | |
| File partner | 684 dòng, 174 dòng có số | 49 dòng đúng mẫu (`exact_model_match = yes`), 125 dòng cùng dòng máy, khác cấu hình |
| Sau khi gộp trùng | 113 mẫu tham chiếu mới | 38 đúng mẫu → phủ 67 tin bán |

**Dùng số partner thế nào:**
- Dòng đúng mẫu: số của hãng, dùng thẳng cho sản phẩm đó (B1, độ tin cậy 0,9). Partner đã đối chiếu tay.
- Dòng cùng dòng máy nhưng khác cấu hình: **không** coi là đúng mẫu. Chỉ thêm vào danh sách mẫu, để B2 (trung bình mẫu giống) và B3b (mức giữa của loại) dùng tới.

**Hệ số lưới:** chạy với `CO2_GRID_EF = 0,6187`. Với 6 loại hàng đang bán, không sản phẩm nào đi qua B3a (công thức vòng đời đồ gia dụng), nên hệ số lưới **không làm đổi số nào**. Nguồn: Công văn 11232/BNNMT-BĐKH ngày 30/09/2026 của Bộ Nông nghiệp và Môi trường (thuvienphapluat.vn, truy cập 11/12/2026).

Chạy lại:
```
docker run --rm --network carbonsense-staging-net -v $PWD:/repo -w /repo -e CO2_GRID_EF=0.6187 \
  --entrypoint python carbonsense-staging-etl-worker scripts/research/recompute_with_partner_pcf.py \
  --data-dir docs/research/data/2026-12-11/partner-pcf --out-dir docs/research/data/2026-12-11/partner-pcf/out
```
- Script chỉ đọc file CSV, không ghi vào database.
- Kiểm tra bản sao: chạy chuỗi với đúng 1.450 mẫu cũ cho ra **796/796** số trùng với số đang lưu (cùng số, cùng nguồn).

## Kết quả

**Nguồn số, trước và sau (796 tin bán):**

| Nguồn | Trước | Sau |
|---|---|---|
| manufacturer (số hãng) | 37 | **109** |
| neighbor_average | 304 | 282 |
| category_model | 455 | 405 |
| Để trống | 0 | 0 |

- 72 tin bán chuyển từ số ước tính sang số hãng.
- 41 tin chuyển từ `category_model` sang `neighbor_average`, vì có mẫu giống mới.

**Kiểm chứng ngoài mẫu.** Số partner chưa từng nằm trong danh sách mẫu. Vì vậy 72 tin bán vừa có số hãng là một bộ kiểm tra độc lập cho chuỗi cũ: 41 mẫu máy khác nhau, các tin cùng mẫu không độc lập nhau.

| Nhóm | n | MdAPE | MAPE | Ước tính ÷ số hãng (trung vị) | Lệch > 2 lần |
|---|---|---|---|---|---|
| Tất cả | 72 | 19,5 % | 57,4 % | 1,14 | 21 |
| B2 neighbor_average | 63 | 16,7 % | 57,8 % | 1,09 | 20 |
| B3b category_model | 9 | 32,7 % | 54,6 % | 1,33 | 1 |
| Laptop | 27 | 110,9 % | 83,8 % | 2,11 | 14 |
| Màn hình | 13 | 30,2 % | 74,7 % | 1,12 | 5 |
| Điện thoại | 11 | 24,9 % | 23,4 % | 1,25 | 0 |
| Máy tính bảng | 14 | 7,2 % | 9,2 % | 0,99 | 0 |
| Đồng hồ | 4 | 7,7 % | 7,7 % | 0,92 | 0 |
| Tai nghe | 3 | 218 % | 159 % | 3,18 | 2 |

**Nhận xét:**
- Máy tính bảng, đồng hồ, điện thoại: chuỗi cũ sai khoảng 7–25 %, cùng cỡ với các kiểm định trước đây.
- **Laptop bị ước tính cao khoảng gấp đôi.** Ví dụ: Dell 15 DC15250 lưu khoảng 350 kg, Dell công bố 160 kg; Dell 14 DC14255 lưu 298 kg, Dell công bố 96,8 kg.
  - Láng giềng B2 là các máy Dell và HP đời cũ trong 1.450 mẫu, số cao hơn máy đời mới.
  - Bộ kiểm định 16 sản phẩm trước đây không thấy được điều này.
- Tai nghe chỉ có 3 tin, chưa đủ để kết luận.

**Thứ hạng trong loại thay đổi theo** (Spearman giữa số cũ và số mới): máy tính bảng 0,93; tai nghe 0,88; điện thoại 0,64; màn hình 0,63; đồng hồ 0,38; laptop 0,27.
- Thứ hạng đổi vì hai lý do: số hãng thay số ước tính, và 113 mẫu mới làm đổi trung vị loại và mức riêng của từng hãng.

**Đối chiếu pha sử dụng.**
- 119 dòng partner có tỷ lệ pha sử dụng, 167 dòng có vùng lưới điện của báo cáo (chủ yếu EU / toàn cầu).
- Trung vị tỷ lệ pha sử dụng: laptop 12 %, màn hình 22 %, điện thoại 10 %, máy tính bảng 7 %.
- Muốn quy pha sử dụng về lưới Việt Nam (T9) thì cần hệ số lưới của vùng trong báo cáo, có nguồn, hoặc số kWh/năm của báo cáo. Partner chưa thu hai cột này.

## Tệp kết quả (không commit, `docs/research/data/2026-12-11/partner-pcf/out/`)
- `recompute_partner_pcf.csv`: từng tin bán, gồm số đang lưu, số chạy lại với mẫu cũ, số mới, nguồn, mẫu đã dùng và link.
- `recompute_partner_pcf_summary.json`: các bảng trên.

## Rà lại lần 2 (11/12/2026)

- **Phạm vi:** quét lại 419 mẫu partner để trống. Bỏ qua 91 mẫu của hãng nhỏ hoặc không thương hiệu, vì partner đã xác nhận các hãng này không công bố.
  - Nguồn duy nhất được dùng là trang hoặc PDF của chính hãng.
  - Kết quả theo nhóm: đồng hồ 0/82, điện thoại 0/75, tai nghe 0/89, màn hình 1/103, laptop và máy tính bảng 3/70.
- **5 số mới.** Cả 5 đều đã được mở lại PDF gốc để kiểm tra số:

| Mẫu | Số hãng | Đúng mẫu | Nguồn |
|---|---|---|---|
| ASUS ExpertBook P3 G2 PM3406CHA | 192 kg | có | esg.asus.com …_PM3406CHA.pdf (06/2026) |
| ASUS Vivobook 14 X1404VA | 176 kg | không (dòng gộp 3 tin bán) | esg.asus.com …_X1404VA.pdf |
| ASUS Vivobook 14 X1407C | 232 kg | không | esg.asus.com …_X1407C.pdf |
| HP ProBook 4 G1i 14" | 200 kg (châu Á – TBD) | không (RAM 2×8GB, tin bán 1×16GB) | h20195.www2.hp.com c09266316 (12/01/2026) |
| ASUS VY249HGR (tin bán là VY249HGR-R) | 453 ± 101 kg | không | esg.asus.com …_VY249HGR.pdf (04/2024) |

- **Kết quả chạy lại** (`merged/`):
  - Số tin bán có số hãng tăng từ 109 lên 110.
  - Kiểm định ngoài mẫu: n = 73, MdAPE 19,5 %. Riêng laptop: n = 28, ước tính cao gấp 2,05 lần số hãng.
- **Vấn đề phát hiện ở danh sách 1.450 mẫu, cột `verification`:**
  - Chỉ 61 mẫu được ghi là đã đối chiếu số với tài liệu của hãng.
  - 1.049 mẫu lấy từ bộ dữ liệu Boavizta, chưa đối chiếu.
  - 172 mẫu ghi "EcoAmazon, chưa có link gốc".
  - Mẫu Surface Laptop Go (121 kg) đang được dùng làm số hãng cho 2 tin bán. Link PDF của Microsoft nay trả 404.

## Phương án C: chỉ dùng số đã đối chiếu (12/12/2026)

**Kiểm tự động mẫu cũ** (`scripts/research/verify_reference_pdfs.py`):
- Cách làm: tải lần lượt PDF của hãng theo `source_url`, mỗi lần một tệp, tối đa 400 KB/s. Tìm đúng con số của mẫu, có chữ "kg" đứng ngay sau.
- Mẫu "Chỉ mục Apple, chưa mở PDF", "Link chính thức, chưa đối chiếu số", "Chưa tìm được link riêng": 108 khớp số, 19 không thấy số, 23 không tải được.
- 1.049 mẫu Boavizta: 433 khớp số, 15 không thấy số, 601 không tải được.
  - delltechnologies.com chặn truy cập tự động (403).
  - Link lenovo.com/medias trả 503.
  - Link HP kiểu cũ (getpdf) chuyển sang trang không tồn tại.
  - Một số link Microsoft trả 404.
- Mẫu khớp số được ghi `verification = "Đã mở PDF, số có trong tài liệu (kiểm tự động 12/12/2026; trước đó: …)"`.
- Giới hạn: script chỉ xác nhận con số có mặt trong tài liệu của hãng, chưa chắc đó là số tổng vòng đời. Đã đọc thử 14 đoạn trích chọn ngẫu nhiên, cả 14 đều là số tổng.

**Kho đã đối chiếu (`CO2E_REFERENCES=verified`): 734 mẫu.**

| Nguồn | Số mẫu |
|---|---|
| Partner | 118 |
| Đã kiểm tay từ trước | 71 |
| Kiểm tự động | 541 |
| Boavizta đã đối chiếu | 4 |

- Theo loại: laptop 228, màn hình 136, máy để bàn 101, điện thoại 97, máy tính bảng 62, đồng hồ 35, tai nghe 10.
- Bị loại: 172 mẫu EcoAmazon, 1 mẫu "có tài liệu chính thức nhưng số khác" (Galaxy Tab S10 FE), và các mẫu chưa kiểm được.

**796 tin bán, chạy `tools.recompute_co2` trên staging:**

| Nguồn | Kho 1.450 (đang chạy trên web) | Kho 1.568 (A) | Kho 734 đã kiểm (C) |
|---|---|---|---|
| Số hãng | 37 | 110 | 98 |
| Trung bình mẫu giống | 304 | 281 | 265 |
| Mức giữa của loại | 455 | 405 | 433 |
| Theo giá / để trống | 0 | 0 | 0 |

- So với A, C mất 12 số hãng. Các số này dựa trên mẫu không kiểm được: EcoAmazon (Galaxy Watch, Lenovo Tab One), Galaxy Tab S10 FE (số khác tài liệu của hãng), Surface Laptop Go (link 404), Apple Watch chưa mở được PDF.

**Che từng dòng máy** (`python3 scripts/research/eval_co2_methods.py --references all|verified`):

| Kho | n | Mức giữa của loại: MdAPE | MAPE | Spearman | Đúng thứ tự cặp |
|---|---|---|---|---|---|
| 1.450 (cũ) | 1.435 | 20,9 % | 39,0 % | 0,738 | 55,4 % |
| 734 đã kiểm | 721 | 22,2 % | 46,8 % | 0,857 | 52,0 % |

- Hai kho cho sai số tương đương.
- Spearman toàn bộ cao hơn ở kho đã kiểm, chủ yếu vì tỷ lệ các loại trong kho khác đi. Không nên coi đó là phương pháp tốt hơn.

## Quyết định (12/12/2026): kho mẫu tham chiếu = 118 partner + 450 mẫu cũ đã kiểm, chỉ 6 loại hàng

- **Kho mẫu chỉ dùng để tra cứu cho chuỗi tính CO₂:** B1 (đúng mẫu), B2 (trung bình mẫu giống), B3b (mức giữa của loại).
  - Mẫu không hiện trên web như hàng bán, vì không có giá, ảnh, thông số hay tin bán.
  - Trên web, mẫu chỉ xuất hiện trong phần giải thích CO₂ của từng sản phẩm: tên mẫu, số kg, link báo cáo của hãng.
- **`CO2E_REFERENCES=verified` (mặc định)** chỉ giữ mẫu thỏa cả hai điều kiện:
  - số đã đối chiếu với tài liệu của hãng;
  - thuộc 6 loại hàng: laptop, màn hình, máy tính bảng, điện thoại, đồng hồ, tai nghe.
- **Kết quả: 568 mẫu.**

| Loại | Số mẫu |
|---|---|
| Laptop | 228 |
| Màn hình | 136 |
| Điện thoại | 97 |
| Máy tính bảng | 62 |
| Đồng hồ | 35 |
| Tai nghe | 10 |

- **Các mẫu đã kiểm nhưng ngoài 6 loại bị bỏ ra (166 mẫu):** máy để bàn, nhà thông minh, phụ kiện, loa, máy chơi game, thiết bị mạng, tivi, wearable.
  - Bỏ ra **không đổi số của sản phẩm nào**: `tools.recompute_co2` trên staging báo 0/796 thay đổi.
  - Lý do: B2 ưu tiên mẫu cùng loại, còn B3b chỉ dùng mẫu cùng loại.
- **796 tin bán:** số hãng 98, trung bình mẫu giống 265, mức giữa của loại 433. Không tin nào bị để trống hay phải tính theo giá.
- **Che từng dòng máy** (`eval_co2_methods.py --references verified`, n = 568):
  - mức giữa của loại: MdAPE 20,7 %, MAPE 30,3 %, Spearman 0,879, đúng thứ tự cặp 52,2 %;
  - chỉ dùng trung vị của loại: MdAPE 19,4 %.

## Dọn kho (12/12/2026)

Kho chỉ còn đúng một tệp là `etl-worker/data/seed/carbon_reference.json`, gồm 568 mẫu. Những thứ đã bỏ:
- `carbon_reference_seed_expanded.json`: kho cũ 1.450 mẫu.
- `carbon_reference_partner.json`: số của partner, nay đã gộp vào tệp chung.
- `carbon_reference_seed.json`: kho 121 mẫu cũ, không còn chỗ nào dùng.
- Các chế độ lọc `CO2E_REFERENCES` và `green/references.py`.
- `scripts/research/enrich_seed_from_dataset.py`: script chỉ dùng để ghi vào kho cũ.

Muốn chạy lại các kết quả đo trên kho 1.450 mẫu thì checkout commit 428a96b.

Đã kiểm lại: số CO₂ của 796 tin bán không đổi so với phương án C.
