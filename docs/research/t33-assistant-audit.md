# T33 — Kiểm tra trợ lý AI với dữ liệu mới (796 sản phẩm, 6 loại)

Ngày: 09/12/2026. Nhánh `fix/assistant-new-data`. Stack staging `carbonsense-staging` (gateway cổng 18000), database
staging (crawl 07/12/2026): 796 sản phẩm — màn hình 155, điện thoại 138, tai nghe 135, laptop 132, đồng hồ 124,
máy tính bảng 112; 796/796 có giá và CO₂; bảng thông số `product_spec` 23.813 dòng cho 763/796 sản phẩm
(truy vấn chỉ đọc ngày 09/12/2026).

## Cách đo

- Bộ câu: `scripts/research/assistant_audit_queries.txt` — 31 câu: 12 câu của `demo_queries.txt` (5 câu đồ gia dụng
  được thay bằng câu thuộc 6 loại, câu gốc ghi ngay trên dòng thay; câu so sánh MacBook Air M3 / Dell Latitude giữ
  nguyên dù hai máy không có trong dữ liệu) + 19 câu người mua (vi/en, cả 6 loại, ngân sách, nhu cầu gaming / pin /
  chạy bộ / bơi / đồ họa / RAM, so sánh hai sản phẩm có thật, "ít CO₂ nhất", câu hỏi chung về CO₂, câu nối tiếp
  "rẻ hơn nữa", một câu ngoài phạm vi "máy lạnh").
- Script: `python scripts/research/assistant_audit.py --out <thư mục>` (`--rescore` chấm lại trang đã lưu, không gọi
  lại API). Mỗi câu gửi một lần `POST /api/assistant`; kiểm tra với database (chỉ SELECT): sản phẩm có trong DB,
  đúng loại, trong ngân sách, có giá, đúng hãng / cỡ màn (bảng thông số, không có thì tên) / RAM / tên dòng gaming /
  tên sản phẩm được so sánh; trùng mẫu; câu trả lời rỗng; ngôn ngữ (bỏ tên sản phẩm của shop ra trước khi xét);
  placeholder chưa thay; nhắc tới loại ngoài phạm vi; `number_check_failures`; thời gian. Những giới hạn mà chính
  trang đã nói ra (hết ngân sách, không có sản phẩm được hỏi) ghi ở cột "disclosed", không tính là lỗi.
- Model: staging **không có khóa LLM** (`/api/llm` → `rule-based`; `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` rỗng trong
  container). Cả hai lần đo đều chạy đường không có AI (plan bằng từ khóa, câu mẫu có placeholder). Đường có model
  (`gpt-5.4-mini` theo PROJECT_NOTES) **chưa đo được** — xem "Chưa làm". Với rule-based, kết quả lặp lại được; nếu có
  model thì chữ có thể khác giữa các lần chạy (mỗi câu chạy một lần).
- API chỉ trả cả trang một lần: không đo được riêng "phần 1–2" của T23, chỉ đo thời gian cả trang (phía client).
- Dữ liệu thô (không commit): `docs/research/data/2026-12-09/t33-assistant/before/` (00:32, image cũ) và `after/`
  (sau sửa); mỗi thư mục có `raw/Qxx.json`, `results.json`, `summary.md`.

## Kết quả TRƯỚC / SAU (cùng 31 câu, cùng bộ chấm)

| | Trước | Sau |
|---|---|---|
| HTTP 200 | 31/31 | 31/31 |
| Câu có lỗi | 21/31 | 0/31 |
| Sản phẩm gợi ý đạt mọi ràng buộc | 65/93 | 82/82 |
| Câu gợi ý sai loại (vd hỏi máy tính bảng ra đồng hồ) | 8 | 0 |
| Câu gợi ý cùng một mẫu hai lần (2 shop / 2 màu) | 13 | 0 |
| Câu so sánh bỏ qua sản phẩm được hỏi | 3 (Q08, Q21, Q22) | 0 (Q08: trang nói rõ hai máy không có trong dữ liệu) |
| Câu ngoài phạm vi vẫn gợi ý sản phẩm (máy lạnh → iPhone) | 1 | 0 |
| `number_check_failures` | 0 | 0 |
| Thời gian cả trang p50 / max | 0,16 s / 0,23 s | 0,14 s / 0,86 s |

Thời gian tăng ở câu cần thông số (pin, chống nước, đồ họa, RAM, cỡ màn): đọc thông số mọi sản phẩm cùng loại
(≤ 155 lệnh `GET /products/{id}/specs`, 8 luồng). Không có model nên chưa gồm thời gian LLM.

## Bảng lỗi

| # | Mức | Câu ví dụ | Bằng chứng (trước) | Nguyên nhân trong code | Đã sửa? |
|---|---|---|---|---|---|
| D1 | Cao | Q06 "máy tính bảng dưới 10 triệu ít CO2", Q07, Q09, Q12, Q13, Q15, Q19, Q28 | Q06 → 3 đồng hồ trẻ em; Q13 "laptop gaming dưới 20 triệu" → 3 màn hình gaming; Q28 "máy tính bảng Samsung" → màn hình LG/ViewSonic | `pages.build_page` lấy ứng viên từ `POST /query` (ranking FAISS/CLIP theo chữ), loại trong plan không được dùng để lọc; `shortlist` chỉ chọn "loại chiếm đa số" trong 12 kết quả đầu | Có: `pages.retrieve` dùng `GET /search` của db-search với loại / hãng / ngân sách (`understood`) |
| D2 | Cao | Q31 "máy lạnh 1 HP tiết kiệm điện" | Gợi ý iPhone 16e | `unsupported` của db-search không được dùng; từ khóa gia dụng vẫn trong `assistant_llm._CATEGORY_WORDS` | Có: không gợi ý sản phẩm nào, trang nói chưa có dữ liệu và liệt kê 6 loại |
| D3 | Cao | Q21 "so sánh iPhone 16 và Samsung Galaxy S25", Q22, Q08 | Q21 → Galaxy A17 / A08; Q08 (hai máy không có trong DB) → laptop khác, không nói gì | Không có xử lý câu so sánh | Có: tìm từng tên (`/search?q=`), xếp CO₂ thấp trước, tên không có → `compare_missing` + câu thông báo |
| D4 | Trung bình | Q14 gaming, Q27 "16GB RAM", Q05/Q15/Q16 pin, Q17 chạy bộ, Q02 27 inch | Q14: 2/3 không phải máy gaming; Q27: 2/3 RAM 8 GB; Q17: tai nghe có dây 70.000 đ | Nhu cầu không được đọc; bảng thông số (T7) chưa dùng | Có: `intent.py` — gaming (tên), RAM / bộ nhớ / cỡ màn (bảng thông số, lọc cứng: không có số thì không nhận), pin (mAh; laptop Wh), chống nước (dòng thông số "IPX4", "5 ATM"…), đồ họa (sRGB / DCI-P3 / ProArt…) sắp lên trước |
| D5 | Trung bình | Q01, Q05, Q12, Q16, Q28… (13 câu) | Q01: "Acer Aspire Lite 14" hai lần; Q16: Honor 600s Đen / Vàng / Tím | Không gộp tin cùng mẫu | Có: `intent.same_model_key` gộp cùng tên khác shop và biến thể màu, giữ cấu hình khác nhau |
| D6 | Trung bình | Q30 "rẻ hơn nữa" (nối tiếp Q01) | Gợi ý máy 18.990.000 đ, đắt hơn máy rẻ nhất của trang trước (11.990.000 đ ở bản sau / 17.990.000 đ ở bản trước) | `parent_id` chỉ ghép chữ hai câu | Có: "rẻ hơn" → dưới giá thấp nhất của trang trước. Sau sửa Q30 không còn máy nào (11.990.000 đ là laptop rẻ nhất trong DB) và trang nói thẳng như vậy |
| D7 | Trung bình | Q13 "laptop gaming dưới 20 triệu" | 0/29 laptop gaming trong DB có giá ≤ 20 triệu; trước: gợi ý màn hình | — | Có: không có gì trong ngân sách → các máy khớp nhu cầu rẻ nhất, trang ghi rõ vượt ngân sách (`plan.relaxed = ["budget"]`, warning `over_budget_alternatives`) |
| D8 | Trung bình | Q13 (trước) | Mục "related" có màn hình 23.990.000 đ khi hỏi dưới 20 triệu | `related` không lọc giá | Có: related / món xanh hơn theo ngân sách, bỏ món không giá |
| D9 | Thấp | câu tiếng Anh gửi từ giao diện tiếng Việt (và ngược lại) | Trang theo `lang` của giao diện, không theo câu hỏi; tên tiếng Anh vẫn có "Điện thoại…", "Máy tính bảng…" | `main.create_page` chỉ dùng `lang` | Có: `intent.detect_lang` — câu rõ là tiếng Việt / tiếng Anh thì trả lời theo câu, không rõ thì theo `lang`; trang tiếng Anh dùng `display_name`. Bộ câu audit gửi `lang` trùng ngôn ngữ câu nên lỗi này không lộ trong bảng trên; có test riêng |
| D10 | Thấp | Q04 (sau sửa lần 1) | "Tương đương lượng CO₂ mà 0 cây xanh hấp thụ mỗi năm" | Câu cây xanh luôn được thêm | Có: bỏ câu khi làm tròn ra 0 cây |
| D11 | Thấp | Q18 "headphones for running" | plan `category_slug = smartphones` ("phone" nằm trong "headphones") | Danh sách từ khóa cũ: có máy lạnh, tủ lạnh, máy giặt, tivi, quạt, nồi cơm, máy lọc, hút bụi, loa, PC, `gaming_laptops`; loại mặc định là "laptops"; enum loại của plan = 23 loại tham chiếu CO₂ (có gia dụng); prompt ghi "home-appliance" | Có (đường trang AI): còn 6 loại, tai nghe xét trước điện thoại, không đoán ra "other"; schema plan mới 6 loại + "other"; prompt mô tả đúng 6 loại, có placeholder thông số, cấm nói về người bán / giao hàng / đổi trả. `make_plan` của endpoint cũ giữ nguyên (xem P3) |

Không thấy: placeholder chưa thay, câu rỗng, tên sản phẩm bịa (mọi tên đến từ DB), sản phẩm không có trong DB,
`number_check_failures` > 0. Trợ lý không dùng `seller_rating` (−1 ở 796/796), `days_for_return`, `free_delivery`
(gõ cứng ở crawler, xem T20 trong TASKS) — đã kiểm, không có gì phải gỡ; điểm đánh giá lấy từ `product_rating`
(567/796 có số, −1 → để trống).

## Những gì dữ liệu còn thiếu (thấy khi đo, chưa sửa — không thuộc trợ lý)

- "LG Smart TV StanbyME UHD 32 inch" (id 821) nằm trong loại màn hình (`computer_monitor`): một tivi lọt vào 6 loại.
- Cùng một mẫu có CO₂ khác nhau theo tin đăng: Galaxy A17 5G 8/128GB 20,5 / 22,8 kg; Redmi Note 17 57,9 / 62,8 kg;
  Galaxy S25 48,0 / 49,4 kg (trung bình láng giềng theo tên khác nhau). Trợ lý chỉ hiện đúng `co2e_kg` của dòng.
- iPhone ghi pin bằng giờ ("22 giờ"), không có mAh → nhu cầu "pin trâu" không xếp được iPhone (để sau các máy có mAh).
- Đồng hồ "IP68 (tắm, đi mưa)" được tính là chống nước cho câu "bơi" (luật chống nước không phân biệt bơi được hay
  chỉ chịu nước mưa). Nhu cầu đồ họa dựa vào dòng "99% sRGB" nên màn hình gaming có sRGB cũng được xếp lên.
- Tên trong trang tiếng Anh vẫn có chữ Việt của shop ("Nhập Khẩu Chính Hãng", "dây silicone").

## Chưa làm, cần quyết định

- **P1. Đo đường có LLM**: staging không có khóa; muốn đo chữ do model viết (và `number_check_failures` thật, T23) cần
  đặt `OPENAI_API_KEY` cho `staging-assistant` (tốn phí API: 31 câu × 2 lệnh model mỗi câu). Chưa làm vì cần người dùng
  đồng ý chi phí.
- **P2. Thời gian phần 1–2 (T23)**: API trả cả trang một lần. Muốn đo cần trả từng phần (streaming hoặc hai lệnh) —
  thay đổi API, cần quyết định cùng nhánh giao diện chat.
- **P3. Endpoint cũ `POST /assistant`** (gateway `/assistant`): tự tính lại CO₂ bằng `estimate_co2` (trái quy tắc 2),
  dùng enum loại có đồ gia dụng; frontend, MCP và smoke test không gọi. Đề xuất xóa (đụng cả gateway).
- **P4. `/api/method` còn số của database cũ**: `coverage_10000: "7.406 / 10.000 (74%)"`, `spearman 0.95`,
  `≈ 20 %`, bước 3a công thức đồ gia dụng. Hiện 796/796 có CO₂. Cần chốt cùng T22/T24 số nào được giữ.
- **P5. Câu hỏi chung về CO₂** (Q29 "Why does a laptop emit CO2…") vẫn ra trang gợi ý laptop (có mục công thức và vòng
  đời). Đề xuất: nhận dạng câu hỏi "vì sao / tính thế nào" và trả lời bằng `/api/explain` hoặc trang Phương pháp.
- **P6. Hội thoại nhiều lượt**: hiện chỉ một cấp (`parent.query — message`); câu nối tiếp của câu nối tiếp mất câu
  đầu. Đề xuất trường tùy chọn (vd `context: [{query, page_id}]` hoặc nối chuỗi `parent_id`) không phá caller cũ, để
  khung chat mới dùng. Chưa làm vì cần thống nhất với nhánh giao diện chat.

## Thay đổi code

- `backend/services/assistant/intent.py` (mới): ngôn ngữ câu hỏi, nhu cầu, tên so sánh, khóa gộp mẫu, xếp hạng.
- `backend/services/assistant/pages.py`: `retrieve` (đường có cấu trúc, so sánh, ngoài phạm vi, hết ngân sách, rẻ hơn,
  dự phòng `/query` khi không rõ loại hoặc db-search `/search` không trả lời), `notice_text`, related theo ngân sách,
  `plan` thêm `min_price_vnd`, `brand`, `needs`, `retrieval`, `relaxed`, `unsupported`, `compare_missing` (chỉ thêm
  trường, không đổi trường cũ), sản phẩm thêm `display_name`, `key_specs`.
- `backend/services/assistant/data_client.py`: `understand`, `browse`, `products`, `specs`, `specs_many`.
- `backend/services/assistant/page_spec.py`: placeholder thông số (`pN.ram_gb`, `storage_gb`, `screen_inch`,
  `battery_mah`, `battery_wh`), lý do mặc định theo nhu cầu, tên ngắn cho trang tiếng Anh, bỏ câu "0 cây".
- `backend/services/assistant/assistant_llm.py`: từ khóa 6 loại, schema / prompt plan mới cho trang AI, prompt trang.
- `backend/services/assistant/main.py`: ngôn ngữ theo câu hỏi.
- Test: `tests/test_intent.py` (10), `tests/test_retrieve.py` (8), `tests/test_page_spec.py` +1; `test_api.py` chạy
  đường dự phòng một cách tường minh. Bộ assistant: 59 → 78.
