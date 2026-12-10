# CarbonSense AI — Checklist đưa bản demo lên bản thi thật

Nguyên tắc chung: mọi chức năng mock, dữ liệu gõ tay, dữ liệu ghim hoặc minh họa phải chạy bằng dữ liệu thật, hoặc bị gỡ bỏ. Mọi con số trình bày khi thi phải đo được và chạy lại được. Chi tiết dịch vụ, cách tính CO₂ và lệnh test: xem [PROJECT_NOTES.md](PROJECT_NOTES.md).

Tiêu chí nghiệm thu chung ("làm thật"):

- Không còn dữ liệu sản phẩm gõ cứng trong frontend hoặc backend.
- Không còn cơ chế ghim hay ưu tiên sản phẩm ngoài thuật toán xếp hạng.
- Mọi con số trên giao diện truy được về: một dòng trong database, một hệ số có nguồn, hoặc một lần chạy đánh giá có file kết quả và ngày chạy.
- Phần ước lượng / mô phỏng có nhãn rõ trên giao diện, kèm khoảng sai số nếu có.
- Mọi kết quả đánh giá sinh bằng script trong repo, chạy lại cùng dữ liệu ra cùng số (ghi seed).

Làm theo thứ tự giai đoạn. Mỗi nhiệm vụ một nhánh riêng tách từ `main`; commit tiếng Anh có phạm vi (`CO2:`, `Web:`, `Data:`, `Ranking:`, `MCP:`, `Docs:`). Mọi thay đổi phải có test; các bộ test hiện có phải vẫn qua (etl-worker 52, ranking 6, assistant 57, gateway 3, db-search 14, mcp 17, frontend 111, smoke_e2e 18 bước).

**Phạm vi crawl dữ liệu (quyết định 05/12/2026):** chỉ cào 6 danh mục đang có trên trang Find products — **Laptop, Màn hình, Máy tính bảng, Điện thoại, Đồng hồ, Tai nghe**. Không cào đồ điện gia dụng; vì vậy T8 và T10 tạm hoãn cho tới khi phạm vi được mở lại.

---

## GIAI ĐOẠN 1 — Gỡ những gì làm sai kết quả

- [x] **T1. Bỏ ghim sản phẩm demo** (05/12/2026, nhánh `fix/remove-demo-pin`; bộ lọc `has_specs` để sau T7 vì chưa có bảng `product_spec`)
  - Xóa `DEMO_PINNED_IDS` khỏi `backend/.env.dev`; xóa code ghim trong `backend/services/db-search/search_api.py` (dòng 36–41).
  - Nếu cần lọc máy có thông số: thêm bộ lọc `has_specs=true` do người dùng tự bật.
  - Nghiệm thu: test chứng minh thứ tự mặc định không phụ thuộc id; smoke_e2e vẫn qua.

- [x] **T2. Huấn luyện lại mô hình xếp hạng không dùng dòng giả** — xong 05/12/2026 (nhánh `feature/ranker-real-candidates`). Quyết định của nhóm (05/12/2026): **bỏ bộ 200 nhãn người, dùng nhãn GPT-5** (ghi rõ là giới hạn trong báo cáo). Mô hình hybrid 11 đặc trưng (`models/catboost_ranker_hybrid.txt`): NDCG@10 CV 0,788 ± 0,045 vs mô hình cũ 0,671 ± 0,062 trên cùng fold; so cùng chuẩn với web hiện tại 0,539 → 0,771 (p = 0,003). **Chưa bật trên web**: `RANKER_MODE="faiss"` mặc định; bật bằng `RANKER_MODE="hybrid"` + build lại `ranking-system` sau khi BGK chấm xong. Xem [research/hybrid-retrieval.md](research/hybrid-retrieval.md), [research/t2-ranker-status.md](research/t2-ranker-status.md)
  - `export_candidates.py`: lấy ứng viên FAISS thật (pool 50, chỉ `final_price > 0`).
  - `llm_judge.py`: gán nhãn 0–3.
  - Tạo ~200 cặp để người gán nhãn (`human_labels.template.csv`). Chưa có nhãn người thì DỪNG và báo, không tự điền. → Bỏ theo quyết định nhóm 05/12/2026 (`train_ranker --skip-human-check`, ghi vào `train_cv.json`); công cụ vẫn giữ nếu sau này có thời gian.
  - `train_ranker.py` với GroupKFold 5 fold theo truy vấn, chỉ dùng ứng viên thật.
  - Chỉ thay mô hình đang chạy khi NDCG@10 không thấp hơn mô hình cũ trên cùng bộ đánh giá.
  - Đánh dấu `dataset_creator.py` là deprecated (xóa hẳn cần người quyết — xem Q3).
  - Nghiệm thu: `train_cv.json` có ndcg@10_mean ± std; bảng so sánh mô hình cũ / mới; ghi chi phí API thực tế.

- [x] **T3. Chế độ mock của frontend** (05/12/2026, nhánh `fix/mock-banner`)
  - `VITE_MOCK_API=1` (`frontend/src/api/mock.js`) chỉ là dự phòng: hiện banner "DỮ LIỆU MẪU" khi bật; bảo đảm bản build để thi không bật.
  - Nghiệm thu: test kiểm tra banner.

## GIAI ĐOẠN 2 — Dữ liệu thật, đầy đủ, mới

- [ ] **T4. Dọn database** (hiện trạng: 74,5 % trùng URL; 42,5 % giá = 0; 78,9 % mô tả rỗng) — phần code + chạy thử database local xong 06/12/2026 (nhánh `fix/db-dedupe`, `etl-worker/tools/clean_db.py`): 55.409 → 14.130 dòng, 0 trùng, giá 0 → NULL, unique index, FAISS dựng lại. Còn: chạy trên database đang phục vụ web ở máy GPU — **chỉ sau khi giám khảo chấm xong** (đóng băng từ 07/12/2026). Xem [research/t4-db-cleanup.md](research/t4-db-cleanup.md)
  - Sao lưu → xóa trùng theo (product_url, platform_id), giữ bản mới nhất có giá → thêm unique index `ux_product_url_platform` → giá 0 thành NULL → loại sản phẩm không giá khỏi FAISS → dựng lại FAISS.
  - Nghiệm thu: script audit in số trước/sau, lưu vào `docs/research/data/` kèm ngày.

- [ ] **T5. Cào lại dữ liệu mới, pipeline định kỳ chạy thật** — phần code local xong 06/12/2026 (nhánh `feature/crawler-6-categories`): 6 danh mục ở cả 5 sàn, giá FPT từ API, robots.txt + Crawl-delay, Phong Vũ phân danh mục theo URL. Ưu tiên sàn dễ (FPT, CellphoneS, TGDĐ, ĐMX); Phong Vũ khó, không ưu tiên, trang lỗi thì bỏ qua. Cào thật lần đầu 07/12/2026 trên stack staging máy GPU: **789 sản phẩm** 6 loại × 5 sàn (giá 100 %, CO₂ 99,5 %, mô tả 99,6 %, đánh giá 64,5 %, link ảnh 100 %), xem [research/t5-gpu-crawl.md](research/t5-gpu-crawl.md). Còn: Airflow cào định kỳ, "cập nhật lúc …" trên giao diện, Lazada/Shopee/Tiki. Xem [research/t5-crawler.md](research/t5-crawler.md)
  - Sửa airflow-scheduler (đang unhealthy); bật DAG FPT, CellphoneS, Phong Vũ, Điện Máy Xanh, TGDĐ — chỉ cho 6 danh mục trong phạm vi (Laptop, Màn hình, Máy tính bảng, Điện thoại, Đồng hồ, Tai nghe).
  - Chạy trọn Airflow → Kafka → etl-worker → Postgres/FAISS.
  - Lazada/Shopee/Tiki: làm thật hoặc gỡ khỏi giới thiệu và README.
  - Tôn trọng robots.txt, giới hạn tốc độ cào hợp lý.
  - Nghiệm thu: số sản phẩm mới theo sàn và danh mục kèm ngày cào; mọi giá trên giao diện có "cập nhật lúc …" từ `scraped_at`.

- [ ] **T6. Ảnh sản phẩm thật** (hiện trạng: 592/14.356 có ảnh; màn hình, máy tính bảng, đồng hồ: 0) — cho 6 danh mục trong phạm vi
  - Sửa bộ cào lưu `image_url`, tải ảnh về `product_images`; dựng `images.faiss`.
  - Nghiệm thu: bảng tỷ lệ có ảnh theo danh mục trước/sau; ảnh mượn chỉ còn cho sản phẩm thật sự không có ảnh trên sàn, vẫn giữ nhãn.

- [ ] **T7. Thông số kỹ thuật thật cho mọi sản phẩm** (thay teardown gõ tay 5 laptop) — phần 1 xong 08/12/2026 (nhánh `feature/product-specs`): crawler đọc bảng thông số 5 sàn, bảng `product_spec`; FPT chỉ có thông số chính, xuất xứ gần như không có trên trang. Phần 2 (nhánh `feature/specs-api`): chuẩn hóa số kèm dòng gốc, `GET /api/products/{id}/specs`, `has_specs` + bộ lọc, hộp "Inside the machine" đọc từ API cho mọi sản phẩm có thông số, xóa `teardown.js` và `PhotoMachine.jsx`. Xem [research/t7-specs.md](research/t7-specs.md). Còn: số liệu cào lại trên staging, test đối chiếu 5 máy demo cũ (chờ 5 trang Phong Vũ từ máy GPU), bảng thông số đầy đủ FPT
  - Cào bảng "Thông số kỹ thuật" từng sản phẩm thuộc 6 danh mục trong phạm vi; bảng `product_spec` (product_id, nhóm, khóa, giá trị, source_url, scraped_at, approx); parser chuẩn hóa (màn hình, CPU, RAM, ổ cứng, pin, khối lượng, xuất xứ, công suất W, kWh/năm, số sao nhãn năng lượng).
  - API `GET /api/products/{id}/specs`; trang linh kiện đọc từ API cho mọi sản phẩm có thông số.
  - Bỏ tọa độ gõ tay trong `PhotoMachine.jsx`: dùng hình vẽ chung IsoMachine, hoặc phát hiện vùng bằng mô hình có kiểm định.
  - **Hộp "Inside the machine"** (`TeardownModal` / `TeardownBook`, nút trên `FindCard`): hiện chỉ có 5 laptop demo vì đọc từ `TEARDOWN` gõ tay trong `frontend/src/lib/teardown.js` (id theo dump 03/08/2026, có thể mất sau khi T4 dọn trùng). Sau khi cào xong: lấy dữ liệu từ `GET /api/products/{id}/specs`, hiện nút cho **mọi sản phẩm có thông số** thuộc 6 danh mục; mỗi danh mục một bộ nhóm linh kiện (laptop: màn hình / bo mạch & CPU / thân & pin; điện thoại, máy tính bảng, màn hình, đồng hồ, tai nghe: nhóm riêng); sản phẩm không có thông số thì ẩn nút, không điền tay. Giữ ghi chú "theo dòng máy" cho số chỉ công bố theo dòng (`approx`) và dòng nguồn (`source_url`).
  - TUYỆT ĐỐI không thêm số CO₂ cho từng linh kiện (không hãng nào công bố).
  - Nghiệm thu: tỷ lệ sản phẩm có thông số theo danh mục; 5 máy demo cũ ra đúng thông số như bản gõ tay (test đối chiếu); xóa TEARDOWN khỏi frontend.

- [ ] **T8. Mở đồ điện gia dụng** — ⏸ TẠM HOÃN: ngoài phạm vi crawl hiện tại (chỉ 6 danh mục). Giữ lại để làm nếu phạm vi được mở. Trong lúc hoãn: ô tìm vẫn báo "chưa hỗ trợ" cho truy vấn gia dụng, không hiện kết quả giả. (hiện trạng: "máy lạnh", "tủ lạnh" trả 0 kết quả)
  - Cào danh mục gia dụng Điện Máy Xanh/TGDĐ (máy lạnh, tủ lạnh, máy giặt, tivi, quạt, nồi cơm, máy lọc không khí…); lấy kWh/năm, công suất, số sao.
  - Mở các danh mục trong `search_query.py` và ô tìm; backfill CO₂.
  - Nghiệm thu: "máy lạnh 1 HP tiết kiệm điện" ra kết quả thật; tỷ lệ sản phẩm có AEC theo nhãn / công suất / mặc định.

## GIAI ĐOẠN 3 — CO₂: thay giả định bằng số có nguồn

- [ ] **T9. Tỷ lệ theo chặng vòng đời của hãng** (hiện trạng: toàn catalogue `lifecycle.basis = "typical_share"`)
  - Bổ sung stage_share và lifetime_years từ báo cáo PCF/EPD cho các mẫu trong `carbon_reference_seed_expanded.json`; sản phẩm khớp mẫu dùng tỷ lệ của hãng; tính lại phần dùng điện theo lưới điện Việt Nam 0,681.
  - Nghiệm thu: số sản phẩm có basis "manufacturer_share"; phần còn lại vẫn ghi "tỷ lệ điển hình — giả định".

- [ ] **T10. Kiểm định công thức đồ gia dụng** — ⏸ TẠM HOÃN cùng T8 (không có sản phẩm gia dụng trong database)
  - Thu ≥ 5 số PCF/EPD thật mỗi loại gia dụng (có link); so với `estimate_co2`; hiệu chỉnh `CATEGORY_PARAMS`.
  - Nghiệm thu: `docs/research/a2-appliance-validation.md` có MdAPE theo loại; loại chưa đủ 5 số thì ghi rõ và giữ nhãn "giả định".

- [ ] **T11. Quét lại ngưỡng cosine 0,66**
  - Chạy với 1.450 mẫu và đúng CLIP đang chạy (laion2b_s34b_b79k); quét nhiều ngưỡng.
  - Nghiệm thu: `docs/research/a1-threshold.md`; đổi `CO2E_SIM_THRESHOLD` chỉ khi có số chứng minh.

- [ ] **T12. Tên tiếng Việt và bước trùng mẫu**
  - A4: thử 3 cách (giữ nguyên / dịch / mô hình đa ngôn ngữ), chọn bằng số đo.
  - A5: sửa 2 khớp nhầm do dấu "-"; bỏ qua khác biệt dung lượng 128/256GB.
  - Nghiệm thu: test từng ca; độ phủ trùng đúng mẫu trước/sau.

- [ ] **T13. Hiệu chỉnh độ tin cậy** (hiện trạng: 0,9 / 0,5 / 0,35 / 0,25 / 0,15 đặt tay)
  - Suy từ sai số đo được của từng bước (leave-one-family-out, bộ 28 sản phẩm).
  - Nghiệm thu: bảng sai số → độ tin cậy trong docs.

- [ ] **T14. Mô phỏng nếu–thì có nguồn** (`frontend/src/pages/components/world/worldModel.js`)
  - Xuất xứ và khối lượng lấy từ `product_spec` (T7); mọi hệ số (ORIGINS, FREIGHT, điện mặt trời, LIFETIME) có trích dẫn trong `docs/co2-method` và hiện nguồn trên giao diện; phần suy đoán giữ nhãn "mô phỏng".
  - Nghiệm thu: không còn hằng số không nguồn.

- [ ] **T15. Trang WEFE / đô thị thông minh** (`storyText.js`)
  - Nước: hệ số nước mỗi kWh điện lưới Việt Nam, có nguồn; lương thực / hệ sinh thái: chỉ giữ ý có số liệu có nguồn; số hộ trong kịch bản: từ thống kê có nguồn hoặc để người dùng nhập.
  - Không có nguồn thì bỏ câu đó. Giữ nhãn "kịch bản minh họa".

- [ ] **T16. Kiểm tra tay bộ 10.000 sản phẩm**
  - Chọn ngẫu nhiên 200 dòng (ghi seed) trong 8.550 số mới; xuất file để NGƯỜI kiểm, không tự kết luận thay người.
  - Nghiệm thu: `docs/research/a8-manual-review.md` sau khi có kết quả kiểm của người.

## GIAI ĐOẠN 4 — Hai mục tiêu đề bài còn thiếu

- [ ] **T17. Tìm kiếm bằng ảnh** — phần code + đo trên staging xong 09/12/2026 (nhánh `feature/image-search`): nút ảnh / máy ảnh trên trang Find, sửa lỗi id ảnh bị đọc thành id sản phẩm, `images.faiss` dựng lại đúng 1.111 ảnh (`tools.rebuild_image_index`), truy vấn chỉ có ảnh xếp theo độ giống ảnh + RRF CO₂. **Số đo (81 ảnh sàn → cùng model ở sàn khác, leave-out, seed 42): top-1 19,8 % (KTC 95 % 11,1–28,4), top-5 44,4 % (33,3–55,6) — CHƯA ĐẠT > 90 %**; trước T17: 0 % / 2,5 %. Còn: ảnh chụp thật của nhóm (`evaluation/image_queries/README.md`), cải thiện độ chính xác. Xem [research/t17-image-search.md](research/t17-image-search.md)
  - Thêm ô tải ảnh / chụp ảnh vào trang Find products; tìm qua `images.faiss` (sau T6).
  - Nghiệm thu: bộ ≥ 50 ảnh truy vấn có nhãn đúng; báo top-1 / top-5 accuracy. Đề bài yêu cầu > 90 %: báo đúng số đo, kể cả khi chưa đạt.

- [x] **T18. Đo độ chính xác tìm kiếm chữ** — xong 10/12/2026 (nhánh `feature/t18-text-search-eval`): [research/t18-text-search.md](research/t18-text-search.md)
  - 48 câu (39 trong 6 danh mục + 9 phụ kiện ngoài phạm vi, báo riêng); `eval_queries.txt` (đồ gia dụng) không dùng vì ngoài phạm vi. Top-10 của web đang chạy (commit `52c83b4`, `RANKER_MODE=faiss`), nhãn GPT-5 như T2 (443 cặp, $1,64), CI bootstrap n=2000, seed 42.
  - Trang Find (`GET /api/search`, không qua CatBoost): P@10 0,223 (0,11–0,35), NDCG@10 0,296, MRR 0,385; **trả 0 kết quả cho 23/39 câu** (mọi từ phải khớp tên, từ mô tả tiếng Việt, hiểu sai danh mục).
  - `POST /query` (FAISS 12 + CatBoost + RRF; kệ sách CO₂, WebMCP): P@10 0,626 (0,52–0,73), NDCG@10 0,753 (so với bộ đã gán nhãn), MRR 0,774; 5/39 câu không có SP đúng.
  - Train lại trên nhãn mới (top-10, 327 dòng, GroupKFold 5): 0,851 ± 0,065 so với mô hình hybrid hiện có 0,842 (p = 0,79), thứ tự web 0,826 (p = 0,44): không hơn có ý nghĩa. `models/catboost_ranker_hybrid_t18.txt`, **chưa bật**.

- [ ] **T18b. Trang Find không trả về rỗng** — code + đo trên staging xong 10/12/2026 (nhánh `fix/find-search-zero-results`). Đo T18 (09/12) thấy 23/39 câu trong phạm vi trả 0 kết quả, 33/39 dưới 10, vì mọi từ còn lại phải có trong tên (AND) và loại bị đoán theo từ dài nhất. Đã sửa: danh từ sản phẩm viết trước quyết định loại; từ mua sắm / từ của loại khác không bắt buộc; `relax=true` (trang Find) tự nới khi < 10 khớp đủ, ghi rõ trong `understood.relaxed`, trang hiện thông báo. **Sau: 0/39 rỗng, 7/39 dưới 10** (staging, `db-search/evaluation/find_zero_results_eval.py`). Còn: **gán nhãn lại top-10 mới** để đo lại P@k/NDCG của trang Find (số T18 đo trên tìm kiếm cũ); 2 câu không có từ loại ("asus tuf gaming a15", "samsung s24 ultra") vẫn lẫn loại khác. Xem [research/find-search-zero-results.md](research/find-search-zero-results.md)

- [ ] **T19. Gom giá nhiều sàn** — ✖ BỎ (quyết định của nhóm, 08/12/2026): không làm trong bản thi. Mục tiêu đề bài "cập nhật giá < 5 phút" không được đáp ứng; khi trình bày phải nói rõ là chưa làm.
  - Ghép sản phẩm giữa các sàn theo mã model; bảng `price_history`; trang sản phẩm / so sánh hiện giá từng sàn kèm thời điểm; tăng tần suất cào cho sản phẩm đang được xem.
  - Nghiệm thu: đo độ trễ thật (sàn đổi giá → web hiện giá mới). Đề bài yêu cầu < 5 phút: báo đúng số đo.

- [ ] **T20. Điểm uy tín người bán** — ✖ BỎ (quyết định của nhóm, 08/12/2026): không làm trong bản thi.
  - Hiện trạng đã kiểm 08/12/2026 (database 796 sản phẩm), để không bị quên: `seller_rating` = −1 (thiếu) ở 796/796; 646/796 sản phẩm có đúng (đổi trả 30 ngày, không miễn phí giao, bảo hành −1). Các giá trị này do bộ cào gõ cứng, không đọc từ trang: CellphoneS, ĐMX/TGDĐ, FPT `days_for_return = 30`; ĐMX `free_delivery = False`; FPT và CellphoneS `free_delivery` mặc định False; Phong Vũ không thấy thì điền 10 ngày (`airflow/scrapers/scrapers/sites/*/spider.py`). Chip "30-day returns" / bảo hành trên trang sản phẩm đọc từ dữ liệu này (trái quy tắc 1 và 5) → **đã gỡ 09/12/2026** (nhánh `fix/remove-returns-chip`, theo quyết định của nhóm).
  - Kiểm tra tỷ lệ các cột seller_rating, free_delivery, days_for_return, warranty có dữ liệu thật.
  - Đủ: định nghĩa công thức minh bạch, hiển thị kèm thành phần, viết test. Không đủ: sửa bộ cào để lấy, hoặc báo chưa làm được. KHÔNG điền giá trị mặc định giả.

- [ ] **T33. Chatbot tư vấn dạng bong bóng + kiểm chứng với dữ liệu mới**
  - [x] **Phần giao diện** (nhánh `feature/ai-chat-bubble`, xong 09/12/2026): Hỏi AI không còn là trang riêng mà là bong bóng ở mọi trang; câu trả lời hiện ngay trong cửa sổ chat (dựng từ cùng page spec, số chỉ lấy từ placeholder đã điền và `co2e_kg`), hỏi tiếp nối bên dưới (gửi `parent_id`), giữ cuộc trò chuyện khi đổi trang (`sessionStorage`), nút "Cuộc trò chuyện mới", giọng nói, Esc / giữ focus trong cửa sổ, điện thoại là sheet toàn màn hình. Mọi lối vào (trang sản phẩm, trang chủ, Overview, WebMCP) mở bong bóng thay vì `/assistant`; sách CO₂ bỏ hẳn nút "Hỏi AI về sản phẩm này"; `/assistant?q=` chuyển sang `/search` + mở bong bóng; `/assistant/:id` giữ cho link chia sẻ. Test quét mã nguồn cấm link `/assistant` ngoài các file được phép; test thành phần dùng câu trả lời thật của staging. Chi tiết: `docs/PROJECT_NOTES.md` mục "Bong bóng Hỏi AI".
  - [ ] **Phần kiểm chứng** (nhánh `fix/assistant-new-data`, người khác làm): chạy lại assistant trên database mới (sau T4/T5); kiểm tra câu trả lời đúng danh mục, đúng ngân sách, `number_check_failures` = 0, mọi số khớp database. Đã thấy khi chụp fixture (staging, chế độ rule-based, 09/12/2026): câu hỏi tiếp "cheaper, under 15 million" (kèm `parent_id`) vẫn giữ `budget_max_vnd` = 20 triệu của câu đầu, câu tìm thành "A laptop VND for studying, with low CO2 — cheaper" và gợi ý máy giá 17.990.000 ₫ — cần sửa cách backend ghép câu hỏi tiếp.
  - [x] **Giá trong câu hỏi + chatbot dùng MCP** (nhánh `fix/chatbot-mcp-tools`, 09–10/12/2026): "ta muốn mua laptop tầm 50 triệu" trước đây ra máy 11,99–23,69 triệu ("tầm X" bị đọc thành "tối đa X", rồi xếp CO₂ thấp nhất cả loại). Nay `price_intent.py` đọc tầm / dưới / trên / từ–đến / rẻ nhất / cao cấp nhất (vi/en), "tầm X" = X ± 20 % (nới ± 35 %, ± 50 %, trang ghi rõ số sản phẩm trong khoảng), xếp gần X trước rồi CO₂; LLM gọi 4 tool chỉ đọc của MCP server có sẵn qua `mcp.Client` (`mcp_agent.py`), `search_products` thêm `min_price_vnd` + `catalogue` (tùy chọn). Đo: 20 câu giá P01–P20 trong `assistant_audit_queries.txt`, kết quả [research/chatbot-mcp-price.md](research/chatbot-mcp-price.md). Còn chờ quyết định: bật `ASSISTANT_MCP_URL` trên web thật (sau khi bỏ đóng băng), số câu LLM viết số tay bị bỏ (16 câu / 18 trang với gpt-4o).

## GIAI ĐOẠN 5 — Đánh giá đầy đủ (số để trình bày khi thi)

- [ ] **T21. Chạy E1–E6** (advisor-requirements §3.3)
  - E1 giám khảo so với người; E2 FAISS vs CatBoost vs CatBoost+RRF; E3 huấn luyện lại GroupKFold; E4 w_c ∈ {0; 0,1; 0,2; 0,5; 1}; E5 công thức CO₂ vs LLM 0,8B vs LLM trả phí vs trung bình láng giềng; E6 phân tích độ nhạy, tornado.
  - Nghiệm thu: file kết quả, bảng LaTeX và hình trong repo; ghi chi phí API thật.

- [ ] **T22. Chạy lại bộ thử 28 sản phẩm** với 1.450 mẫu và CLIP thật — thay số cũ (121 mẫu, CLIP thay thế) trong bản nộp.

- [ ] **T23. Trang AI**
  - Đo number_check_failures (mục tiêu 0) và thời gian trang (phần 1–2 ≤ 5 s, cả trang ≤ 20 s) trên 12 câu `scripts/research/demo_queries.txt`. Câu nào cần đồ gia dụng thì thay bằng câu thuộc 6 danh mục trong phạm vi (ghi rõ thay đổi), vì T8 đang hoãn.

- [ ] **T24. Cập nhật bài báo và bản nộp**
  - Bỏ "95 %"; thay mọi số bằng số đo ở T2, T11, T18, T21–T23, kèm ngày chạy và lệnh chạy lại.

## GIAI ĐOẠN 6 — Vận hành, bảo mật, triển khai

- [ ] **T25. Một lệnh tạo báo cáo đánh giá**
  - `scripts/research/run_all_evals.py`: chạy mọi đánh giá CO₂ và xếp hạng, ghi `docs/research/data/<ngày>/` cùng bảng tổng hợp. Không gọi API trả phí nếu chưa có cờ `--paid`.

- [ ] **T26. Bảng chất lượng dữ liệu trên web (trang System)**
  - Số đo trực tiếp từ database: tổng sản phẩm, % có giá, % có ảnh, % có thông số, % có CO₂; phân theo nguồn CO₂ (manufacturer / neighbor / formula / category / eeio / trống); ngày cào gần nhất từng sàn. Không có số nào gõ tay.

- [ ] **T27. Khoảng sai số cho mọi con số CO₂**
  - Thêm khoảng cho các bước ngoài công thức vòng đời, lấy từ sai số đo được (T13). Hiển thị: "≈ X kg (Y–Z)".

- [ ] **T28. Bảo mật khi đưa lên mạng**
  - Đăng nhập thật cho bước xác nhận đơn thử (header X-Confirm-Source chỉ là chặn theo chính sách); giới hạn tần suất cho `/api`; kiểm tra đầu vào; CORS đúng miền; không log thông tin cá nhân.

- [ ] **T29. Triển khai công khai**
  - Thêm assistant và mcp-server vào `docker-compose.prod.*.yml`; HTTPS; sao lưu / khôi phục database; đặt giới hạn bộ nhớ từng dịch vụ (Kafka từng bị tắt do hết RAM, exit 137); kiểm thử tải nhẹ, báo p50 / p95.

- [ ] **T30. CI và công cụ**
  - GitHub Actions chạy mọi bộ test; sửa `npm run lint` (thêm `eslint.config.js`); sửa 4 test TestParserIntegration hỏng.

- [ ] **T31. ChatGPT / MCP**
  - Thử thật qua đường hầm HTTPS và Developer mode; ghi rõ gói tài khoản nào làm được gì (Plus chỉ đọc; tạo đơn thử cần Business/Enterprise/Edu). Không làm thanh toán thật.

- [ ] **T32. Tài liệu**
  - Thống nhất tên CarbonSense AI trong README, docs, giao diện, MCP; cập nhật PROJECT_NOTES (số test, API mới, bảng mới); sửa `docs/demo/video-script.md` (bỏ cảnh máy lạnh, vì T8 đang hoãn); README và phần giới thiệu chỉ nhắc 6 danh mục đang hỗ trợ; gom nguồn hệ số vào `docs/co2-method/sources.md`; rà các chỗ tài liệu lịch sử (14.130 / 14.356; 7.389 / 7.515; MdAPE 18,5 % / 20,9 %…) và thống nhất bằng số đo mới.

---

## Việc cần người quyết định trước, không tự làm

- [ ] **Q1. Phần cứng IoT**: dự án không có cảm biến. Nếu cuộc thi bắt buộc: đề xuất ổ cắm đo điện năng để đo kWh thật, đối chiếu với AEC của công thức. Cần quyết định và thiết bị.
- [ ] **Q2. Thanh toán thật**: đang cấm; chỉ đổi khi quy định được sửa.
- [ ] **Q3. Xóa hẳn `dataset_creator.py` và dữ liệu huấn luyện cũ**: cần đồng ý trước khi xóa.
