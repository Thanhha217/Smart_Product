# T18b — Trang Find không còn trả về rỗng cho câu tìm hợp lý

Ngày chạy: 10/12/2026 (giờ VN; giờ UTC trong file thô là 09/12 17:06). Nhánh `fix/find-search-zero-results` (từ `main` c0bd030), chạy trên stack staging của máy GPU (compose `carbonsense-staging`, database 796 sản phẩm). Web thật không bị đụng tới. Không gọi API trả phí.

**Kết quả chính.** Trên 39 câu trong phạm vi của T18, trang Find (`GET /api/search`) trước đây trả **0 kết quả ở 23/39** câu và **dưới 10 ở 33/39**. Sau thay đổi: **0/39 rỗng, 7/39 dưới 10**. 9 câu ngoài phạm vi (phụ kiện) vẫn trả 0 kết quả (cố ý). Trong top-10 mới, 333/351 sản phẩm thuộc đúng loại câu hỏi muốn; 18 sản phẩm sai loại đến từ 2 câu không có từ chỉ loại (§5).

## 1. Nguyên nhân

Đọc từ trường `understood` mà db-search trả về (dữ liệu thô T18 `docs/research/data/2026-12-09/t18/find_top10.meta.json`) và đọc mã nguồn `search_api.py` / `search_query.py`:

1. **Mọi từ còn lại phải có trong tên sản phẩm (AND).** "apple watch series 10" → `terms = [series, 10]`; không có Apple Watch Series 10 trong dữ liệu nên 0 kết quả (bỏ "10" thì có 7). Các từ mô tả ("đồ họa mỏng", "dung lượng lớn", "chụp ảnh quay phim", "pin trâu") gần như không bao giờ có trong tên.
2. **Từ mua sắm cũng thành từ bắt buộc**: "chính hãng", "trả góp", "budget", "premium", "flagship".
3. **Đoán loại theo từ dài nhất**, không theo từ viết trước: "laptop màn hình oled" → màn hình ("man hinh" dài hơn "laptop"), "4k monitor for macbook" → laptop.
4. **Không dấu không phải là nguyên nhân.** Brief nghi "chinh hang", "pin trau", "dien thoai" không khớp tên có dấu. Kiểm tra: câu được bỏ dấu ở Python (`fold`), tên được bỏ dấu ở SQL (`unaccent(lower(name))`, extension `unaccent` đã có trong database). Script đo gõ lại 25 câu có dấu thành không dấu: **25/25 cho cùng danh sách, cả trước lẫn sau** thay đổi. Các câu đó rỗng vì nguyên nhân 1–2.
5. Nút "Bỏ …" (`relaxations`) chỉ hiện khi 0 kết quả, và người dùng phải tự bấm.

## 2. Đã sửa

| Phần | File |
|---|---|
| Đọc câu: danh từ sản phẩm viết **trước** quyết định loại (cùng vị trí thì từ dài hơn); từ của loại khác thành ngữ cảnh, không bắt buộc ("man hinh" của laptop, "macbook" của màn hình); tên dòng máy của chính loại đó vẫn là từ tìm ("điện thoại iphone 15" giữ "iphone"); từ mua sắm bị bỏ; cả hai liệt kê trong `understood.ignored`; câu hỏi phụ kiện (ốp, bao da, sạc, hub, loa, bàn phím, power bank…) → `understood.accessory`; "portable" đứng một mình không còn là laptop; thêm "galaxy tab", "matepad" (máy tính bảng), "galaxy buds" (tai nghe) | `backend/services/db-search/search_query.py` |
| Tự nới khi quá ít kết quả khớp đủ (chỉ khi gửi `relax=true`) | `backend/services/db-search/search_api.py`, `main.py` |
| Trang Find gửi `relax=true` khi có chữ gõ; thông báo tiếng Anh / tiếng Việt khi db-search đã nới, các nút "Bỏ …" nằm trong thông báo và vẫn chạy | `frontend/src/lib/searchState.js`, `frontend/src/pages/SearchResults.jsx`, `frontend/src/pages/components/find/RelaxedNotice.jsx`, `frontend/src/i18n/shop.js` |
| Script đo + bộ câu hỏi | `backend/services/db-search/evaluation/find_zero_results_eval.py`, `evaluation/find_queries.tsv` |

**Quy tắc nới (tất định, có giải thích).** Chỉ áp dụng khi: request có `relax=true`, câu có từ tìm, có **loại hoặc hãng** để giữ phạm vi, không phải câu hỏi phụ kiện, và số sản phẩm khớp đủ mọi từ < `MIN_EXACT` = 10 (bằng k của top-10 T18 / hàng kết quả đầu tiên). Khi đó:

- `some_words`: sản phẩm cùng loại / hãng / ngân sách có **ít nhất một từ** trong tên (nguyên từ, không phải chuỗi con: "16" không khớp "16GB"; chỉ dùng từ ≥ 3 ký tự hoặc có chữ số, vì âm tiết ngắn trùng nhau khi bỏ dấu: "đo" / "đỏ" / "đồ", "ồn" / "on"), **hoặc** có **một dòng thông số của sàn** (bảng `product_spec`, T7) chứa đủ mọi từ ("đo huyết áp", "noise cancelling", "oled"). Một từ đơn chỉ được tính ở bảng thông số khi xuất hiện ở ≤ 50 % sản phẩm trong phạm vi (từ có ở hầu hết bảng thông số không phân biệt được gì).
- Thứ tự: khớp đủ trước → nhiều từ trong tên hơn → có dòng thông số khớp → **thứ tự cũ** (cụm từ, ảnh riêng, có giá, có CO₂, lượt đánh giá, độ dài tên, id). Không có id sản phẩm nào được nêu tên hay đẩy lên (test `test_some_words_rule`, `test_default_order.py`).
- `no_words`: không từ nào có ở đâu trong phạm vi → hiện cả loại / hãng theo thứ tự cũ.
- Ngân sách, hãng, loại và các bộ lọc khác **không bao giờ bị bỏ tự động**; `total` là số sản phẩm đang hiện; `relaxations` (nút "Bỏ …") vẫn tính theo quy tắc khớp đủ như trước.
- `understood.relaxed = {rule, exact_total, min_exact, matched, matched_in_name, spec_row, unmatched}`; không nới → `null`.

**Không đổi với nơi khác.** Assistant (`data_client.understand` / `browse`, kể cả phát hiện "so sánh A và B" không có) và MCP không gửi `relax`, nên kết quả của họ như cũ. Dạng response giữ nguyên; `understood` có thêm 3 khóa (`ignored`, `accessory`, `relaxed`). Cách đọc câu mới (loại theo từ viết trước, bỏ từ mua sắm) **có** đến assistant qua `understood` và đến `ranking_system/evaluation/query_features.py` (đặc trưng của chế độ `RANKER_MODE=hybrid`, mô hình CatBoost hybrid được huấn luyện với cách đọc cũ; chế độ mặc định `faiss` không dùng; image ranking chỉ nhận thay đổi khi build lại).

**Không cần migration.** Extension `unaccent` đã có; 796 dòng: trung vị 39 ms / tối đa 54 ms mỗi request sau thay đổi (trước 11 / 26 ms) đo từ máy chủ qua gateway staging. Khi dữ liệu lớn gấp nhiều lần, cần chỉ mục trigram trên biểu thức unaccent bất biến (cần migration), chưa làm vì chưa cần.

## 3. Cách đo (chạy lại được)

```
cd backend/services/db-search/evaluation
# TRƯỚC: mã main (c0bd030) chạy trong container tạm trên mạng staging, gọi thẳng db-search /search
python find_zero_results_eval.py fetch --base http://127.0.0.1:18961 --path /search --label before --out DIR --db-container staging-database
# SAU: staging sau khi build lại db-search + frontend, qua gateway như trang Find
python find_zero_results_eval.py fetch --base http://100.76.168.97:18000 --label after --out DIR --db-container staging-database
python find_zero_results_eval.py compare --out DIR
```

- Bộ câu: 39 câu trong phạm vi + 9 câu ngoài phạm vi của T18, kèm loại mong muốn viết trước khi gán nhãn; chép nguyên từ `ranking_system/evaluation/t18_query_categories.tsv` (nhánh `feature/t18-text-search-eval`, commit 204cbc3).
- URL giống trang Find: `q=…&relax=true&sort=relevance&page=1&page_size=24`. Mã cũ bỏ qua tham số `relax` không biết; gateway chuyển nguyên `/api/search` sang db-search `/search`.
- Với mỗi top-10, loại và giá của sản phẩm được **đọc lại từ database** (`docker exec staging-database psql`), không lấy từ thẻ của API: loại sản phẩm phải bằng loại mong muốn; nếu câu có ngân sách thì giá phải nằm trong ngân sách.
- Tìm kiếm tất định (không ngẫu nhiên, không cần seed). Kiểm tra: lần chạy TRƯỚC qua container tạm trùng từng sản phẩm với lần chạy đầu qua gateway (khi staging còn chạy mã main); lần chạy SAU chạy lại (`after_repeat`) trùng từng sản phẩm.
- Dữ liệu thô (không commit): `~/smart_latest/docs/research/data/2026-12-09/find-search/` (`before.*`, `after.*`, `after_repeat.*`, `before_first_run_gateway.*`, `compare.md/json`, log, ảnh chụp).

## 4. TRƯỚC / SAU

| Category | Queries | Zero results before | Zero after | < 10 before | < 10 after |
|---|---|---|---|---|---|
| laptop | 10 | 5 | 0 | 6 | 0 |
| phone | 11 | 9 | 0 | 11 | 3 |
| tablet | 7 | 4 | 0 | 5 | 0 |
| headphones | 5 | 1 | 0 | 5 | 2 |
| watch | 3 | 2 | 0 | 3 | 1 |
| monitor | 3 | 2 | 0 | 3 | 1 |
| out_of_scope | 9 | 9 | 9 | 9 | 9 |
| **in scope (39)** | 39 | 23 | 0 | 33 | 7 |

| Category | Top-10 items in the intended category, before | after |
|---|---|---|
| laptop | 42/42 | 92/100 |
| phone | 3/3 | 81/91 |
| tablet | 21/21 | 70/70 |
| headphones | 13/13 | 40/40 |
| watch | 1/1 | 27/27 |
| monitor | 8/8 | 23/23 |
| budget held (queries with a price) | 8/8 | 12/12 |
| same list when typed without accents | 25/25 | 25/25 |

Top-10 TRƯỚC chỉ có 88 sản phẩm vì 23 câu không trả gì; SAU có 351.

## 5. Các câu thay đổi

"Relaxed" = quy tắc nới đã dùng; cột cuối là từ có / từ không có (câu khớp bằng dòng thông số thì mọi từ được tính là có).

| # | Query | Intended | Total before → after | Category after | Relaxed (after) | Words found / not found |
|---|---|---|---|---|---|---|
| 2 | điện thoại samsung chính hãng | phone | 0 → 18 | smartphones 10 |  |  |
| 4 | laptop đồ họa mỏng nhẹ | laptop | 0 → 132 | laptops 10 | no_words | – / do, hoa, mong |
| 5 | điện thoại dung lượng lớn | phone | 0 → 138 | smartphones 10 | no_words | – / dung, luong, lon |
| 6 | máy tính bảng cũ thanh lý | tablet | 0 → 112 | tablets 10 | no_words | – / cu, thanh, ly |
| 8 | điện thoại chụp ảnh quay phim tốt | phone | 0 → 2 | smartphones 2 | some_words | chup, anh, quay, phim / – |
| 9 | máy tính xách tay core i7 | laptop | 0 → 39 | laptops 10 | some_words | core, i7 / – |
| 10 | tai nghe gaming có mic | headphones | 1 → 16 | headphones 10 | some_words | gaming, mic / – |
| 11 | smartwatch đo huyết áp | watch | 0 → 15 | smartwatches 10 | some_words | do, huyet, ap / – |
| 12 | iphone bản quốc tế | phone | 0 → 13 | smartphones 10 | some_words | iphone / ban, quoc, te |
| 13 | samsung s24 ultra trả góp | phone | 0 → 12 | tablets 7, smartwatches 3 | some_words | ultra / s24 |
| 14 | gaming phone cấu hình cao | phone | 0 → 138 | smartphones 10 | no_words | – / gaming, cau, hinh, cao |
| 15 | laptop màn hình oled | laptop | 0 → 10 | laptops 10 | some_words | oled / – |
| 16 | máy tính bảng pin trâu | tablet | 0 → 112 | tablets 10 | no_words | – / pin, trau |
| 19 | iphone 16 pro max | phone | 1 → 35 | smartphones 10 | some_words | iphone, 16, pro, max / – |
| 20 | ipad pro m4 | tablet | 1 → 27 | tablets 10 | some_words | ipad, pro, m4 / – |
| 21 | macbook air m3 16gb | laptop | 0 → 75 | laptops 10 | some_words | macbook, air, 16gb / m3 |
| 22 | samsung galaxy tab | tablet | 30 → 30 | tablets 10 |  |  |
| 23 | nubia gaming phone | phone | 0 → 7 | smartphones 7 | some_words | nubia / gaming |
| 24 | asus tuf gaming a15 | laptop | 2 → 21 | monitors 8, laptops 2 | some_words | tuf, gaming, a15 / – |
| 25 | sony wireless headphones | headphones | 4 → 6 | headphones 6 | some_words | wireless / – |
| 26 | 4k monitor for macbook | monitor | 0 → 3 | monitors 3 |  |  |
| 27 | refurbished ipad | tablet | 0 → 22 | tablets 10 | some_words | ipad / refurbished |
| 28 | budget smartphone | phone | 0 → 138 | smartphones 10 |  |  |
| 29 | laptop rtx 4060 | laptop | 0 → 15 | laptops 10 | some_words | rtx / 4060 |
| 30 | noise cancelling earbuds | headphones | 0 → 4 | headphones 4 | some_words | noise, cancelling / – |
| 31 | premium flagship smartphone | phone | 0 → 138 | smartphones 10 |  |  |
| 32 | màn hình 27 inch 2K cho đồ họa | monitor | 0 → 140 | monitors 10 | some_words | 27, inch, 2k, hoa / do |
| 33 | màn hình gaming 144Hz giá rẻ | monitor | 8 → 70 | monitors 10 | some_words | gaming, 144hz / – |
| 34 | đồng hồ thông minh theo dõi giấc ngủ | watch | 1 → 83 | smartwatches 10 | some_words | theo, doi, giac, ngu / – |
| 35 | apple watch series 10 | watch | 0 → 7 | smartwatches 7 | some_words | series / 10 |
| 36 | tai nghe chống ồn sony | headphones | 2 → 12 | headphones 10 | some_words | chong, on / – |
| 37 | tai nghe bluetooth nhét tai dưới 1 triệu | headphones | 6 → 70 | headphones 10 | some_words | bluetooth, nhet, tai / – |
| 38 | samsung galaxy tab s9 | tablet | 0 → 30 | tablets 10 | some_words | galaxy, tab / s9 |
| 47 | portable ssd 1tb | out_of_scope | 0 → 0 | – |  |  |

**Đọc kỹ:**

- **Sai loại (18/351 sản phẩm):** câu 13 "samsung s24 ultra trả góp" (dữ liệu không có S24; câu không có từ chỉ loại → nới theo hãng Samsung, hiện máy tính bảng / đồng hồ "Ultra") và câu 24 "asus tuf gaming a15" (2 kết quả khớp đủ là laptop đứng đầu, sau đó là màn hình Asus TUF Gaming). Hai câu này không có từ chỉ loại; hệ thống không đoán loại từ tên dòng máy.
- **`no_words` = cả danh mục** (câu 4, 5, 6, 14, 16): không ra rỗng nữa nhưng thứ tự chỉ là thứ tự cũ của danh mục, không phản ánh "đồ họa mỏng nhẹ", "pin trâu", "dung lượng lớn". Thông báo trên trang nói rõ điều đó. Đọc nhu cầu theo thông số (RAM, pin mAh, bộ nhớ) đã có ở assistant (`assistant/intent.py`), chưa đưa vào trang Find.
- Câu 28, 31 ("budget smartphone", "premium flagship smartphone") giờ là toàn bộ điện thoại: "budget" / "premium" bị bỏ chứ không đổi thành ngân sách (không tự đặt ra con số).
- Còn dưới 10: câu 8 (2), 23 (7), 25 (6), 26 (3), 30 (4), 35 (7) và câu 39 "điện thoại xiaomi dưới 5 triệu" (2, không có từ tìm để nới; ngân sách không bao giờ bị bỏ).
- Câu 34 "theo dõi giấc ngủ": 1 khớp tên + 82 đồng hồ có dòng thông số "theo dõi giấc ngủ".

## 6. Kiểm tra trên trang (staging, Playwright 1.48.2)

Ảnh chụp và kết quả kiểm tra: `…/find-search/screenshots/` (`playwright_checks.jsonl`, `shots.js`). Đã thấy: trang gửi `relax=true`; thông báo tiếng Anh / tiếng Việt ("No product name contains every word of … No exact match for “10”." / "Không có tên sản phẩm nào chứa đủ mọi từ … Không có kết quả khớp cho “10”."); bấm "Remove “10” → 7 products" đổi câu thành "apple watch series" và thông báo biến mất; "laptop gaming" (18 khớp đủ) không có thông báo; "usb c hub for laptop" vẫn là màn hình rỗng với các nút "Bỏ …".

## 7. Test

| Bộ | Kết quả |
|---|---|
| db-search `pytest tests` | 103 passed (83 cũ + 20 mới `test_relaxed_search.py`; danh sách lệnh cũ trong PROJECT_NOTES ghi 77 vì bỏ sót `test_fitness.py`, `test_looks_like.py`) |
| frontend `npm run test` | 148 passed (141 + 7) ; `npx vitest run` 204 passed (197 + 7); `npm run build` chạy trong lần build Docker staging |
| assistant (mã origin/main, container tạm) | 78 passed |
| mcp-server (mã origin/main) | 17 passed |
| ranking_system (với `search_query.py` mới trên PYTHONPATH) | 60 passed |

## 8. Chưa làm / cần biết

- **Số đo độ chính xác T18 của trang Find (P@k, NDCG@10, MRR) đo trên tìm kiếm CŨ.** Top-10 mới khác ở 33/39 câu trong phạm vi → cần **gán nhãn lại** top-10 mới trước khi báo số chất lượng cho trang Find. Việc gán nhãn không làm trong task này.
- Không đoán loại từ tên dòng máy khi câu không có từ chỉ loại (câu 13, 24).
- `no_words` chỉ trả cả danh mục; chưa xếp theo thông số cho các nhu cầu mô tả.
- Bảng từ phụ kiện / từ mua sắm là danh sách viết tay trong `search_query.py` (có test), không đầy đủ.
