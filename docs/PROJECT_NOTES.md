# PROJECT NOTES — CarbonSense AI (đọc file này trước, đỡ phải đọc lại cả repo)

> Cập nhật 23/11/2026, nhánh `feature/co2-submission-demo`. Ghi ngắn, đủ để định vị file. Chi tiết nằm ở link.
>
> **Không dùng Claude web / Artifact** cho dự án này: mọi sản phẩm (slide, báo cáo, trang) làm thành file cục bộ.
>
> **Quy tắc GitHub:** không để tên AI trong commit/PR/issue (không `Co-Authored-By: Claude`, không "Generated with Claude Code"); commit bằng danh tính git của người dùng.
>
> **Stack staging (chạy song song web thật, cào T5):** [deploy/run-staging.md](deploy/run-staging.md) — `docker-compose.staging.yml`, cổng 15173/18000/18100, crawler không cần Airflow.
> **Chạy toàn bộ trên máy:** [demo/run-local.md](demo/run-local.md) (khôi phục dump → backfill CO₂ + FAISS → Airflow cào thật → `scripts/demo/smoke_e2e.py`).

## 1. Đề tài trong 5 dòng
- Máy tìm kiếm sản phẩm điện tử / điện gia dụng trên sàn Việt Nam; xếp hạng theo **nhu cầu** (CatBoost) + **CO₂ vòng đời** (weighted RRF, CO₂ chỉ phá thế hòa).
- Trọng tâm bản nộp: **công thức CO₂** (chuỗi ưu tiên có nguồn + độ tin cậy, AI không tự sinh số) → [co2-method/01-ban-nop-cong-thuc-co2.md](co2-method/01-ban-nop-cong-thuc-co2.md).
- Demo: trang kết quả do AI sinh (B1), MCP cho ChatGPT (B2), AI so sánh rồi đặt mua **thử** (B3, không trả tiền thật).
- Bài báo: [paper/research_paper.tex](../paper/research_paper.tex) "Eco-Conscious AI-Powered Multimodal Product Recommendation System for Vietnamese E-Commerce".
- `GEMINI.md`: không trích nguyên văn báo cáo thực tập (`docs/references/RapportDeStage.pdf`).

## 2. Luồng dữ liệu và dịch vụ (docker-compose.dev.yml)
```
Airflow DAG (scrapy) ──Kafka topic──▶ etl-worker ──▶ Postgres (product, carbonreference…) + FAISS
                                        │  parse → match_category → CLIP embed → estimate_product_co2e → load
frontend ──▶ gateway:8000 ──/query──▶ db-search:8061 ──▶ ranking-system:8008 (FAISS + CatBoost + RRF) ──▶ clip-provider:8067
              │ /api/products/{id}/related, /api/products/{id}/specs, /api/categories/{cat}/stats ──▶ db-search
              └ /api/* còn lại (assistant, co2, compare, method, orders/test) ──▶ assistant:8070 ──▶ db-search, LLM (OpenAI / Claude), mcp-server /mcp (tool chỉ đọc, `mcp_agent.py`)
mcp-server:8100/mcp ──▶ gateway /api/* (+ /query)
```
| Dịch vụ | Thư mục | Ghi chú |
|---|---|---|
| frontend | `frontend/` | React 19, Vite 6, Tailwind 4, router 7; cổng 5173 (compose). Vega-Lite tải từ CDN (`ChartView.jsx`) |
| gateway | `backend/services/gateway/main.py` | `/query` (chữ `?q=` hoặc ảnh `{"image": base64}`; ảnh > `MAX_IMAGE_BASE64_CHARS` = 2.000.000 ký tự → 413, ảnh không đọc được → 400), `/product/{id}`, `/assistant` (cũ) + `/api/*` chuyển tiếp (giữ status + header `X-Confirm-Source`) |
| etl-worker | `backend/services/etl-worker/` | Kafka consumer 5 shop; tính CO₂ lúc nhập; chứa package dùng chung **`green/`**. Lúc nhập cũng lưu `product.display_name` (`data/process/display_name.py`: bỏ chữ loại sản phẩm/kiểu đeo/màu, vd. "Tai nghe Gaming không dây choàng đầu Logitech ASTRO A20X 939-002248 (Đen)" → "Logitech ASTRO A20X 939-002248"); `product.name` giữ nguyên tên của sàn (tìm kiếm, so tham chiếu CO₂). Điền cho dòng cũ: `python -m tools.display_names --apply` |
| db-search | `backend/services/db-search/` | `get_product_data_from_ids` (trả cả co2e_detail/breakdown/confidence); `co2_queries.py`: related, category stats (percentile_cont); `spec_api.py` + `spec_normalize.py`: thông số của sàn (`product_spec`, T7) |
| ranking_system | `backend/services/ranking_system/` | `ranker.py`, `rrf.py` (k=60, w=0,2, thiếu CO₂ → hạng giữa), `hybrid_retrieval.py`, `evaluation/` (LLM judge, NDCG). `RANKER_MODE` trong `.env.dev`: `faiss` (mặc định, FAISS + CatBoost 7 đặc trưng) hoặc `hybrid` (FAISS + từ khóa db-search gộp RRF, CatBoost 11 đặc trưng `models/catboost_ranker_hybrid.txt`; db-search lỗi → chỉ FAISS). Build context `backend/services` để chép `db-search/search_query.py`. **Tìm bằng ảnh (T17):** id trong `images.faiss` là `image.id` (không phải id sản phẩm) → `product_searcher.py` đổi qua bảng `image` sang `product_id`, gộp mỗi sản phẩm một dòng (ảnh giống nhất), `image_hits.py`; truy vấn **chỉ có ảnh** xếp theo độ giống ảnh + RRF CO₂ (không qua CatBoost, mô hình học trên truy vấn chữ: top-1 3/81 → 16/81), `ranker.py::_relevance` |
| clip-provider | `backend/services/clip-provider/` | OpenCLIP ViT-B-32 laion2b (trọng số đọc từ ổ mô hình chỉ đọc `OPENCLIP_B32_WEIGHTS`, sha256 cố định; thiếu tệp → tải HF như cũ, `GET /` báo `b32_source`); `/encode-text`, `/encode-image-*`. **Marqo-Ecommerce-L (tháp ảnh, 10/12/2026):** `POST /encode-image-marqo` (ảnh tải lên, không cắt → `{embedding 1024 chiều chuẩn hóa L2, model, revision, weights_sha256}`; 400 ảnh hỏng, 503 tháp tắt), `GET /marqo`; trọng số đọc từ thư mục chỉ đọc `MARQO_MODEL_DIR` (`marqo_image.py`, revision HF + sha256 trọng số + sha256 `open_clip_config.json` khóa cứng, kiểm trước khi nạp; tiền xử lý so với bản đã đo); khởi động nạp và chạy thử cả hai mô hình (B-32 rồi Marqo). Thiếu tệp / sai sha → tháp tắt, B-32 không ảnh hưởng. `/encode-images-from-urls` trả đúng một phần tử cho mỗi URL (`null` khi ảnh lỗi, để etl-worker không gán vector sang ảnh khác); base64 không phải ảnh → 400 |
| assistant | `backend/services/assistant/` | **Mới thêm vào compose.** Build context `backend/services` (copy `green`). Trang AI, CO₂ giải thích, compare, đơn thử |
| mcp-server | `backend/services/mcp-server/` | **Mới.** SDK `mcp` 2.x (`MCPServer`), streamable HTTP stateless, widget ChatGPT |
| ollama | — | Qwen 0.8B, chỉ dùng khi `CO2E_USE_LLM=1` (thí nghiệm) |

Scraper: DAG tgdd đang comment; lazada không có consumer; shopee/tiki là stub; **chưa bộ cào nào lấy kWh/năm hay công suất W** (việc A3).

## 3. Công thức CO₂ (code: `etl-worker/data/process/carbon_estimator.py::estimate_product_co2e`)
Thứ tự, dừng ở bước đầu ra số (`co2e_source` · `co2e_confidence`):
0. Đã có số cho cùng `product_url` → dùng lại.
1. **Trùng đúng mẫu** `green/matching.py` (tên mẫu ≥ 3 từ nằm nguyên trong tên SP; dấu "+" giữ trong token) → `manufacturer` · 0,9.
2. **Mẫu giống** CLIP top-5 (ưu tiên cùng loại), bỏ ngoài [trung vị÷8; ×8], giữ cosine ≥ `CO2E_SIM_THRESHOLD`=0,66 → trung bình → `neighbor_average` · 0,5.
3. Không có mẫu giống → `green/fallback.py::estimate_without_neighbours` (`CO2E_FALLBACK=1`):
   - 3a `lifecycle_formula` (điện gia dụng): E_emb + L·(AEC·EF_VN + R_leak) + E_eol; EF_VN = `CO2_GRID_EF` 0,6187 (năm 2024, Công văn 11232/BNNMT-BĐKH ngày 30/09/2026; 0,681 của nghiên cứu ĐHBK chỉ để thử độ nhạy); AEC: nhãn → công suất → mặc định loại (`green/co2_formula.py::CATEGORY_PARAMS`) · 0,25–0,35.
   - 3b `category_model`: trung vị loại (hoặc hãng nếu ≥3 mẫu) × (inch/ref)^b; màn hình b=0,81 ref 23,8"; laptop b=0,53 ref 14" · 0,35.
   - 3c `eeio_price`: giá ÷ 25.900 × (292,655/336,940) × hệ số US EPA (`green/data/eeio_factors.json`) · 0,15.
4. Không gì áp dụng → NULL (không đoán).
- Mỗi bước lưu `co2e_detail` (JSON số của phương pháp) + `co2e_breakdown` (JSON tách giai đoạn) + `co2e_references` (name, kg, cosine, source).
- **Điểm xanh 0–5**: `db-search/green_score.py` = 5·ln(U/c)/ln(U/L), bounds `CATEGORY_BOUNDS`.
- **Hiển thị**: `green/explain.py` (công thức thế số, dựng lại được cho dòng cũ với formula/eeio) + `green/lifecycle.py` (formula → tách đúng, vận chuyển = khối lượng × km × hệ số; nguồn khác → tỷ lệ điển hình `green/data/stage_shares.json`, nhãn "giả định"). Tổng luôn = `co2e_kg` (YC-5).
- Kho mẫu tham chiếu: `etl-worker/data/seed/carbon_reference.json` — **568 mẫu**, chỉ 6 loại hàng (laptop 228, màn hình 136, điện thoại 97, máy tính bảng 62, đồng hồ 35, tai nghe 10), mỗi số đã đối chiếu với tài liệu hãng (`verification`): 118 do partner thu (12/2026) + 450 mẫu cũ đã mở báo cáo. **Chỉ là bảng tra cho chuỗi tính (B1/B2/B3b), không hiện như hàng bán.** Seeder nạp lại khi nội dung đổi (hash). Kho cũ 1.450 dòng (gồm số chưa đối chiếu) đã bỏ ngày 12/12/2026; xem lại ở commit 428a96b.
- Chia giai đoạn vòng đời (`green/lifecycle.py`):
  - sản phẩm mang số hãng: dùng tỷ lệ in trong chính báo cáo đó (`manufacturer_report`, 75/98 sản phẩm);
  - sản phẩm khác: dùng trung vị báo cáo hãng cùng loại (`category_reports`, cần ≥ 5 báo cáo);
  - dữ liệu: `green/data/reference_stage_shares.json`, 448 mẫu đọc từ PDF ngày 12/12/2026;
  - `stage_shares.json` (giả định) chỉ còn là phương án dự phòng.
  Chi tiết: [research/stage-shares-from-reports.md](research/stage-shares-from-reports.md).
- Dataset nhóm: `data/co2-catalogue/danh_sach_10000_san_pham_co2.csv` (bản xuất Google Sheet; 7.406 có số). 8.550 dòng Amazon là số do mô hình tính → **không** dùng làm mẫu. (Script chép link vào kho cũ, `enrich_seed_from_dataset.py`, đã bỏ cùng kho 1.450.)
- `green/focus.py` + `green_score.py` (GreenScore 0–100 kiểu cũ) vẫn dùng ở endpoint `/assistant` cũ.

## 4. Kết quả đo (để trích trong bài)
| Thử nghiệm | Số |
|---|---|
| 28 SP thật, nhóm A (loại đã có mẫu) | sai ~20–22 %, Spearman 0,95, 0 SP lệch >2× |
| Bỏ ngưỡng 0,66, nhóm B | 9/12 lệch >2× → ngưỡng bắt buộc |
| LLM đoán số vs trung bình mẫu giống | MAE 77,2 vs 68,0 kg |
| Leave-one-family-out 1.450 mẫu (**chạy lại trong repo**, `scripts/research/eval_co2_methods.py`) | category model MdAPE **20,9 %** (màn hình 13,8, phone 13,7, laptop 22,6, desktop 22,2); trung vị loại 24,1 %; đúng thứ tự cặp trong loại chỉ ~55 % → CO₂ chỉ nên phá thế hòa. Số cũ 18,5 % (script ngoài repo) không tái lập được |
| Độ phủ 10.000 SP | 7.406 (74 %) có số |
| Daikin 1,5 HP 820 kWh/năm | 5.786 kg (lưới 0,6187) / 6.297 kg (0,681) |
Chi tiết: [research/results-co2-eval.md](research/results-co2-eval.md), dữ liệu thô `research/data/co2-eval-2026-11-23.*`.

## 5. API demo (đầy đủ: [demo/api-contract.md](demo/api-contract.md))
- **Tìm kiếm thật** `GET /api/search` (db-search `search_api.py`): hiểu danh mục / hãng (kể cả iPhone→Apple) / ngân sách / "ít CO₂" từ câu (vi/en/fr, `search_query.py`), từ còn lại phải có trong tên (không dấu, Postgres `unaccent`); **danh từ sản phẩm viết trước quyết định loại** ("laptop màn hình oled" = laptop, "4k monitor for macbook" = màn hình), từ của loại khác và từ mua sắm (chính hãng, trả góp, budget, premium…) không bắt buộc có trong tên (`understood.ignored`); câu hỏi phụ kiện (ốp, sạc, hub, loa…) → `understood.accessory`; **`relax=true`** (chỉ trang Find gửi, T18b): < 10 sản phẩm khớp đủ mọi từ và câu có loại hoặc hãng, không phải phụ kiện → tự nới theo một quy tắc ghi trong `understood.relaxed` (`some_words`: tên có ít nhất một từ (nguyên từ, ≥ 3 ký tự hoặc có chữ số) hoặc một dòng thông số của sàn chứa đủ mọi từ, khớp đủ trước rồi nhiều từ hơn rồi thứ tự cũ; `no_words`: không từ nào có → cả loại/hãng), không bỏ ngân sách/hãng/loại, không đẩy id nào; assistant và MCP không gửi `relax` nên kết quả như cũ. Đo: `db-search/evaluation/find_zero_results_eval.py`, [research/find-search-zero-results.md](research/find-search-zero-results.md); danh mục chưa có (điều hòa, tủ lạnh…) → `unsupported`, 0 kết quả; bộ lọc + facets có số đếm; giá 0 = chưa có giá (null), CO₂ thiếu luôn xếp cuối; 0 kết quả khớp đủ → `relaxations` (nút "Bỏ …") để người dùng tự chọn; phụ kiện bị xếp nhầm danh mục (miếng dán, RAM…) ẩn mặc định kèm số lượng. `GET /api/categories`: số thật theo danh mục.
- Frontend chuẩn hóa dữ liệu thiếu ở `src/lib/data.js`; thẻ sản phẩm chung `components/common/ProductCard.jsx`; trạng thái trống/lỗi/tải `components/common/States.jsx`; so sánh `lib/compare.js` (tối đa 4); chuỗi riêng từng nhóm trang: `i18n/shop.js`, `i18n/explore.js`.
- `POST /api/assistant {message, lang, parent_id}` → `{id, url, page}`; `GET /api/assistant/{id}`.
- `GET /api/products/{id}/co2` (formula + lifecycle + references có `url` + `green_score_formula` {low, high, score})
- `GET /api/products/{id}/specs` (T7): các dòng thông số đúng chữ của sàn (`specs`), số đọc ra từ chúng kèm dòng gốc (`normalized`: weight_kg, screen_inch, ram_gb, storage_gb, battery_mah, battery_wh, release_year, origin), các dòng chia theo bộ phận (`parts`), `source_url`, `scraped_at`, `lang`. **`?lang=en`** (gateway chuyển nguyên query): nhóm, tên dòng, giá trị bằng tiếng Anh từ bảng dịch commit sẵn `db-search/spec_translations_vi_en.json` (`spec_translate.py`, không gọi dịch vụ ngoài lúc chạy): số được thay bằng placeholder ⟦0⟧ trước khi dịch rồi đặt lại (quy tắc 3); không có nguyên câu thì dịch từng mảnh tách bởi , ; | xuống dòng; `normalized` (số) và việc chia bộ phận tính trên bản tiếng Việt trước khi dịch. Kiểm tra: `python spec_translate_tools.py check` (bảng: placeholder đủ, không chữ số tự viết, không còn tiếng Việt) và `… missing` (mọi chuỗi trong DB; liệt kê chuỗi chưa dịch, `--templates` cho mảnh cần dịch). Frontend: `api.getProductSpecs(id, lang)`; chú thích hộp ghi "Specs from the shop's page (link), read on …" (không còn "word for word"). Database trước T7 (chưa có bảng) → `count: 0`. Thẻ tìm kiếm có `has_specs`; `GET /api/search?has_specs=true` lọc. Nút "Inside the machine" trên thẻ Find chỉ hiện khi `has_specs`; hộp hiện ảnh thật của sản phẩm (`image_url`) + một nút cho mỗi bộ phận, bấm nút thì hiện các dòng của bộ phận đó (`PartsExplorer.jsx`, giống nhau cho cả 6 loại; không vẽ vùng nào lên ảnh).
- **Tìm bằng ảnh (T17)** `POST /query?limit=24` body `{"image": "<base64 JPEG>"}` → db-search → ranking (CLIP ảnh, `images.faiss`, id ảnh → sản phẩm) → CatBoost + RRF CO₂ như tìm chữ; trả cùng dạng mục db-search như `/query?q=`. Giới hạn: trình duyệt từ chối tệp > 15 MB, vẽ lại tối đa 1024 px JPEG 0,9 (`frontend/src/lib/imageSearch.js`); gateway từ chối > 2.000.000 ký tự base64 (413). Dựng lại chỉ mục ảnh: `etl-worker/tools/rebuild_image_index.py` (mỗi dòng `image` một vector, cache ảnh, manifest sha256, 5 s giữa hai lần tải cùng một sàn, robots.txt). Đo độ chính xác (09/12/2026, 81 ảnh sàn → cùng model ở sàn khác, staging): top-1 **19,8 %** (KTC 95 % 11,1–28,4), top-5 **44,4 %** (33,3–55,6), chưa đạt mục tiêu > 90 %: [research/t17-image-search.md](research/t17-image-search.md), `ranking_system/evaluation/image_search_eval.py`, bộ truy vấn `evaluation/image_queries/`. So sánh backbone ảnh offline (10/12/2026, cùng 81 truy vấn, chưa triển khai): Marqo-Ecommerce-L + cắt nền BiRefNet top-1 37,0 % (27,2–46,9), top-5 72,8 % (63,0–81,5) so với B-32 21,0 % / 45,7 %; chỉ mức tăng top-5 có ý nghĩa: [research/image-backbone-eval.md](research/image-backbone-eval.md), `ranking_system/evaluation/image_backbone_eval.py`. Chỉ cắt ảnh chỉ mục, ảnh truy vấn để nguyên (`search --query-emb/--index-emb`, §9): B-32 top-5 61,7 % (= cắt hai phía), Marqo-L top-1 42,0 % / top-5 71,6 %, không thêm độ trễ BiRefNet lúc truy vấn; Marqo-L CPU ~0,49 s/ảnh (4 luồng), B-32 ~0,05 s.
- **Đo tìm chữ (T18, 10/12/2026)**: trang Find gọi `GET /api/search` (db-search, không qua CatBoost); `POST /query` (chế độ `faiss` lấy đúng `limit` ứng viên FAISS rồi CatBoost + RRF) chỉ dùng cho kệ sách CO₂ và WebMCP. Top-10, 39 câu: Find P@10 0,223, NDCG@10 0,296, 0 kết quả ở 23/39 câu; `/query` P@10 0,626, NDCG@10 0,753. Công cụ: `evaluation/fetch_topk.py` (ghi top-10 qua gateway, chỉ đọc), `evaluation/t18_eval.py estimate|label|score` (nhãn GPT-5 như T2, chặn chi phí cứng `--cap-usd`, dừng ở lỗi quota), `train_ranker.py --baseline <rank key> --candidates --labels`. Mô hình `models/catboost_ranker_hybrid_t18.txt` chưa bật. Chi tiết và lệnh: [research/t18-text-search.md](research/t18-text-search.md).
- **Đánh giá embedding chữ cho tầng lấy ứng viên (10/12/2026, offline, không gọi API trả phí)**: `evaluation/text_embed_run.py` (bge-m3, Vietnamese_Embedding, Qwen3-Embedding-0.6B, bge-reranker-v2-m3, CLIP B-32 trên `products.faiss`; CPU float32, ghi commit HF) và `evaluation/text_embedding_eval.py` (judged@10, cận dưới, condensed, đúng danh mục @10, ràng buộc giá, cặp cần chấm). Sau khi chấm thêm 328 cặp bằng giám khảo T18 ($1,47, trần $1,50; còn 37 cặp chưa chấm): bge-m3 + bge-reranker-v2-m3 P@10 0,761, NDCG@10 0,755 (cận dưới) so với `/query` 0,626 / 0,616 (NDCG p = 0,047). `evaluation/text_embedding_judge_rows.py` dựng dòng cho giám khảo và gộp nhãn. Chưa bật. Chi tiết: [research/text-embedding-eval.md](research/text-embedding-eval.md).
- **Tìm bằng ảnh, phương án (b) (10/12/2026, nhánh `feature/image-search-marqo`, chưa triển khai):** `IMAGE_BACKBONE=marqo` (mặc định trong `.env.dev`; `b32` = như cũ). Truy vấn **chỉ có ảnh**: ảnh người dùng **không cắt** → clip-provider `/encode-image-marqo` → `images_marqo.faiss` (`ranking_system/marqo_search.py`, `product_searcher.get_similar_products_marqo`), rồi cùng ánh xạ ảnh → sản phẩm, lọc giá, độ giống ảnh + RRF CO₂ như T17. Truy vấn chữ và chữ + ảnh: vẫn B-32 (hai không gian vector không so được). Chỉ mục / meta thiếu, lệch số vector, khác revision / sha256 với clip-provider, clip-provider 503, lỗi bất kỳ → log `IMAGE_BACKBONE=marqo fallback to ViT-B-32` và dùng `images.faiss`. `/query` của ranking trả thêm `image_backbone`. Dựng chỉ mục: `etl-worker/tools/build_marqo_image_index.py` (bảng `image`, mặt nạ BiRefNet cache theo sha256 ảnh, cắt bằng `tools/birefnet_crop.py` y như bản đánh giá, `IndexIDMap2(IndexFlatIP(1024))` id = `image.id` + `images_marqo.json`; không bao giờ ghi `images.faiss`). Đo qua `POST /query` trên staging (81 truy vấn T17): top-1 **43,2 %** (32,1–54,3), top-5 **71,6 %** (61,7–81,5) so với B-32 19,8 % / 44,4 %; p50 591 ms / p95 696 ms CPU. Chi tiết: [research/image-search-marqo.md](research/image-search-marqo.md).
- `GET /api/search` thêm `has_image=true` — **chỉ để chọn ảnh minh họa trên giao diện**, không đụng vào CLIP/CO₂ (xem `docs/IMAGE_REPLACEMENTS.md`).
- Gợi ý "món xanh hơn" phải **còn dùng được cho cùng nhu cầu**: `db-search/fitness.py` loại máy không-gaming thay cho máy gaming, chip phổ thông thay cho máy thường, RAM thấp hơn, màn nhỏ hơn 2 inch., `/related`, `GET /api/categories/{cat}/stats`, `GET /api/compare?ids=`, `GET /api/method`.
- **Đóng góp bù carbon mô phỏng (13/12/2026, `assistant/carbon_offset.py`)**: tùy chọn trên đơn thử. Số tiền = kg CO₂e được tính (chỉ số vòng đời từ `product.co2e_kg`, như `total_co2e_kg`) ÷ 1000 × giá chứng chỉ (USD/tấn) × tỷ giá (đ/USD), làm tròn tới đồng. Giá và tỷ giá là cấu hình `CARBON_OFFSET_*`, mỗi số phải đi kèm URL nguồn và ngày; thiếu một trong hai thì tùy chọn tắt (`reason`: `no_price_source` / `no_fx_source` / `no_co2`), trong code không có số mặc định. `POST /api/orders/test/offset-quote` {items} → khối `carbon_offset` (không lưu, không thu tiền); `POST /api/orders/test` nhận thêm `carbon_offset: bool`, đơn có `carbon_offset` + `grand_total_vnd`. `available` (có số kg vòng đời) tách khỏi `priced` (có giá + tỷ giá có nguồn): chưa có giá vẫn chọn được bù carbon, chỉ không có số tiền (`price_reason`). **Sổ tín chỉ carbon mô phỏng** (`assistant/carbon_registry.py`, bảng `carbon_registry_sim`): khi xác nhận đơn có bù carbon → một dòng `SIM-VN-000001…` (kg của đơn, SHA-256 nối dòng trước), `order.carbon_registry`; `GET /api/carbon-registry` (tổng + `verify` cả chuỗi), `GET /api/carbon-registry/{serial}`; trang `/carbon-registry`. Nguồn pháp lý và những gì chưa xác minh được (kể cả "tín chỉ carbon là tài sản số": không ghi): [research/carbon-registry-sim.md](research/carbon-registry-sim.md). **Sàn tín chỉ mô phỏng** (`assistant/sim_exchange.py`, bảng `sim_exchange_order`): mỗi trình duyệt có ví thử (bí mật ngẫu nhiên trong localStorage, header `X-Sim-Trader`, gateway chuyển tiếp; sổ chỉ ghi mã ví SHA-256 16 ký tự). Xác nhận đơn có bù carbon kèm header → **phát hành** số kg vào ví (không header → ghi và hủy ngay như trước). Ví có thể **bán / mua** (giá đ/kg do người dùng nhập, khớp giá rồi thời gian, giá khớp = giá lệnh đang chờ, không tự khớp, phần rao bán bị giữ chỗ) và **hủy để bù**; mọi phát hành / khớp / hủy nối vào chuỗi hash. Không tiền, không số dư khởi đầu, không giá trong code; một tiến trình uvicorn, khóa `threading.RLock`. API: `GET /api/sim-exchange/book`, `GET /api/sim-exchange/wallet`, `POST /api/sim-exchange/orders`, `POST /api/sim-exchange/orders/{id}/cancel`, `POST /api/sim-exchange/retire`. Trang `/carbon-exchange` (menu "Sàn carbon (mô phỏng)"). **Giao diện kiểu sàn + đăng nhập số điện thoại (13/12/2026)**: trang `/carbon-exchange` nền tối gồm thanh giá (giá khớp gần nhất, thay đổi / cao / thấp / khối lượng / số lần khớp 24h), sổ lệnh có thanh độ sâu (`cum_kg` cộng dồn do server trả), biểu đồ nến 5m / 1h / 1d + khối lượng (nến rỗng = tăng, nến đặc = giảm; không có giao dịch thì không vẽ), khung đặt lệnh giới hạn (Mua / Bán, nút 25–100 % số dư khi bán, "giá trị mô phỏng" = kg × giá người dùng nhập), tab Lệnh đang mở / Lịch sử ví, cột Giao dịch gần đây. Giá trong sổ lệnh tô màu theo phía (bán đỏ, mua xanh); giao dịch gần đây tô màu + mũi tên theo `taker_side` (phía của lệnh đến sau làm khớp, server ghi vào dòng `trade` của sổ từ 13/12/2026; giao dịch cũ hơn không có → không màu, không mũi tên). Biểu đồ có đường giá gần nhất + nhãn trên trục, nhãn giá chạy theo chuột. Nút "Toàn màn hình" phủ toàn trang (Esc để thoát). `GET /api/sim-exchange/market?interval=5m|1h|1d` → ticker 24h + nến OHLC (tối đa 120) tính **chỉ từ các dòng `trade` trong sổ**; không có giao dịch → mọi số `null`, `candles: []`. **Đăng nhập số điện thoại, chế độ thử** (`assistant/sim_auth.py`, bảng `sim_account`, `sim_session`, `sim_secret`): `POST /api/sim-auth/request-code` {phone} → **không gửi SMS**, câu trả lời mang `test_code` và trang hiện mã kèm nhãn; `POST /api/sim-auth/verify` {phone, code} → `session` (token ngẫu nhiên, server chỉ lưu SHA-256), `GET /api/sim-auth/me`, `POST /api/sim-auth/logout` (header `X-Sim-Session`, gateway chuyển tiếp). Chỉ nhận số di động VN (0 / +84, đầu 3/5/7/8/9, 10 số; chỉ kiểm định dạng). Không lưu số đầy đủ: mã tài khoản = HMAC-SHA256(pepper, +84…) 16 hex, pepper = `SIM_AUTH_PEPPER` hoặc giá trị ngẫu nhiên tạo một lần trong bảng `sim_secret`; chỉ lưu số đã che `0912***678`. Thông số tự chọn cho demo (không theo chuẩn nào): mã sống 300 s, sai 5 lần thì hủy, xin mã mới sau 60 s, phiên 7 ngày; mã chờ nằm trong bộ nhớ tiến trình. Đã đăng nhập → ví = tài khoản (cùng ví trên mọi thiết bị; xác nhận đơn có bù carbon cũng phát hành vào ví này); chưa đăng nhập → ví trình duyệt như cũ; tín chỉ ví trình duyệt **không** tự chuyển sang tài khoản. Header phiên hết hạn → 401 `session_expired`, không tự đổi sang ví khác. Vì mã hiện trên màn hình, ai nhập số nào cũng đăng nhập được số đó: đây không phải xác thực. Không mua/hủy chứng chỉ thật, không ví, không cổng thanh toán (quy tắc 4). **Bảng giá + ví điện tử theo số điện thoại (14/12/2026)**: bỏ giao diện đặt lệnh và bỏ đăng nhập trên web (API `sim-auth` và đặt lệnh vẫn còn ở backend, web không gọi). `/carbon-exchange` = **bảng giá** nền trắng đen (kiểu bảng giá chứng khoán): mỗi mã một dòng — TC (giá đóng cửa phiên trước), mở cửa, cao, thấp, giá cuối phiên, +/-, %, KL, đường xu hướng 3 tháng; xanh ▲ / đỏ ▼ / vàng ■ so với TC; bấm mã → `/carbon-exchange/:code` = biểu đồ nến theo phiên (1 tháng / 3 tháng) + bảng lịch sử phiên (giá mở cửa, cuối phiên, cao, thấp, KL). Không có nút mua bán. **Dữ liệu mẫu** (`frontend/src/lib/sampleMarket.js`, 14/12/2026): 16 mã (CO2E-SIM của dự án + 15 mã đặt ra, đuôi `-M`, ghi "mã mẫu"), 66 phiên ngày thường 14/09/2026–14/12/2026 (ngày cố định, không trừ ngày lễ), mỗi phiên 18 nến 15 phút theo giờ Việt Nam 9:00–11:30 và 13:00–15:00; nến 1 giờ và nến phiên gộp từ nến 15 phút nên ba khung luôn khớp nhau. Giá đ/tấn CO₂e (bước giá 100 đ), khối lượng kg. PRNG mulberry32 seed 20261214; mô hình: biến động theo cụm (AR(1) trên log hệ số), ngày "tin tức" xác suất 3 %, khoảng trống mở cửa, nến trong phiên hình chữ U (đầu và cuối phiên sôi động hơn), biên độ ±7 % quanh giá tham chiếu, khối lượng tăng theo mức biến động. Mọi tham số chọn cho đẹp demo (không có nguồn, không phải giá hay quy định của sàn nào); trang ghi rõ "DỮ LIỆU MẪU" kèm khoảng ngày, khung giờ và seed. Trang mã: khoảng 1 tuần / 1 tháng / 3 tháng, khung nến 15 phút / 1 giờ / phiên (không có 15 phút cho 3 tháng; mặc định 3 tháng nến 1 giờ = 330 nến), biểu đồ vẽ tối đa 400 nến. Riêng CO2E-SIM chuyển được sang nguồn **"Giao dịch thật (sàn mô phỏng)"** = `GET /api/sim-exchange/market` + giao dịch gần đây của `GET /api/sim-exchange/book` (như cũ, chỉ từ lệnh đã khớp). **Ví điện tử, chế độ thử**: `POST /api/sim-wallet/lookup` {phone} → ví của số đó (`balance_kg`, `reserved_kg`, `available_kg`, `history`, `phone_masked`), không mã, không đăng nhập; mã ví = mã tài khoản HMAC như trước (`sim_auth.phone_wallet`), chỉ lưu số đã che. Header `X-Sim-Phone` (gateway chuyển tiếp) chọn ví của số đó cho phát hành / hủy / lệnh; thứ tự: `X-Sim-Session` > `X-Sim-Phone` > `X-Sim-Trader`; số sai định dạng → 400 `invalid_phone`. Trang đơn thử có ô "Số điện thoại nhận tín chỉ bù carbon (không bắt buộc)"; số chỉ giữ trong bộ nhớ trang (`lib/phoneWallet.js`, không vào localStorage). Ví hiện kg CO₂e và tấn CO₂e (chỉ đổi đơn vị 1 t = 1000 kg). Ai nhập số nào cũng xem / dùng được ví của số đó: không phải xác thực, trang ghi rõ. Dưới bảng có khung **"Thị trường thật"**: mã hạn ngạch VN2025 của sàn carbon HNX, các lệnh khớp theo báo chí (`frontend/src/lib/realMarket.js`, nguồn + ngày truy cập trong [research/carbon-registry-sim.md](research/carbon-registry-sim.md)); chỉ liệt kê, không vẽ nến vì không có giá theo phiên. **Giá chứng chỉ (14/12/2026): 6,34 USD/tCO₂e**, giá bình quân thị trường tự nguyện toàn cầu năm 2024, Ecosystem Marketplace *State of the Voluntary Carbon Market 2025*, Bảng 1 trang 6 (chi tiết và các phương án đã loại: [research/carbon-registry-sim.md](research/carbon-registry-sim.md)); trang đơn ghi "giá tham khảo" (`offset.priceRef`). Laptop 300 kg → 49.928 đ. Tỷ giá: Vietcombank, giá bán USD 26.250 đ, feed 13/12/2026 12:19:12, https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx (truy cập 13/12/2026).
- `POST /api/orders/test` → `awaiting_confirmation`; `POST …/{id}/confirm` **bắt buộc header `X-Confirm-Source: web-ui`** (chặn theo chính sách, không phải bảo mật thật); `…/cancel`; `CHECKOUT_MODE` ≠ `test` → assistant không khởi động.
- Trang AI (`assistant/pages.py::build_page`): plan (Claude hoặc `heuristic_plan` từ khóa, 6 loại + "other") → `retrieve` (T33, 09/12/2026): db-search `GET /search` đọc loại / hãng / ngân sách / "ít CO₂" từ câu; loại không có trong dữ liệu → không gợi ý gì, trang nói rõ; "so sánh A và B" → tìm từng tên, tên không có → `plan.compare_missing`; còn lại lấy mọi sản phẩm có giá cùng loại (hãng, ngân sách) và xếp bằng `assistant/intent.py`: gaming (tên), RAM / bộ nhớ / cỡ màn (bảng thông số T7, không có số thì loại), pin (mAh, laptop Wh), chống nước, đồ họa (dòng thông số) đưa lên trước, CO₂ thấp trước, gộp cùng mẫu (2 shop / 2 màu); "rẻ hơn" (câu nối tiếp) → dưới giá thấp nhất của trang trước; hết ngân sách → món khớp rẻ nhất + ghi rõ (`plan.relaxed`); không rõ loại → `POST /query` cũ rồi `shortlist`. Trang trả lời theo ngôn ngữ của câu hỏi khi rõ (`intent.detect_lang`), trang tiếng Anh dùng `display_name`; related theo ngân sách; placeholder thông số `{{pN.battery_mah}}`… Kiểm tra: `python scripts/research/assistant_audit.py --out …` (31 câu `assistant_audit_queries.txt`, đối chiếu DB), kết quả [research/t33-assistant-audit.md](research/t33-assistant-audit.md) → stats/savings → Claude trả **layout + chữ có placeholder** `{{p1.co2e_kg}}` (`assistant_llm.compose_page`, structured output, `fallbacks="default"`) → `page_spec.fill_text` thay số thật, câu có số viết tay bị loại (`number_check_failures`) → chart Vega-Lite do server dựng (`co2_bar`, `price_vs_co2`, `lifecycle_stack`). Không có key/timeout → trang rule-based + warning.
- **Giá trong câu hỏi + MCP trong chatbot** (nhánh `fix/chatbot-mcp-tools`, 09–10/12/2026; kết quả [research/chatbot-mcp-price.md](research/chatbot-mcp-price.md)):
  - `assistant/price_intent.py` đọc giá từ chữ (vi/en, có test 40+ cách nói), chạy **trước** db-search và LLM: "tầm / khoảng / cỡ / chừng / around / about X" hoặc số trần ("laptop 50 triệu") = **điểm giá X**, tìm trong X ± 20 %, rỗng thì ± 35 %, ± 50 % (`AROUND_STEPS`), vẫn rỗng thì các món giá gần X nhất (`plan.relaxed = ["price"]`, warning `outside_price_range`); "dưới / không quá / under / X trở xuống / ngân sách X" = tối đa; "trên / từ / over / at least / X trở lên" = tối thiểu; "từ X đến Y", "X-Y triệu", "between X and Y" = khoảng; "rẻ nhất" = giá tăng dần, "đắt nhất / cao cấp (nhất) / most expensive / high-end / premium / flagship" = giá giảm dần. Đơn vị: triệu / tr / củ / million / m, k / nghìn (k < 10 bỏ qua: "4K" là độ phân giải), hoặc số VND đủ. Số không có đơn vị tiền (16GB, 27 inch) không phải giá. Câu nối tiếp: phần cuối có giá thắng.
  - Thứ tự khi có điểm giá: **gần X trước** theo bậc 5 % của X (`price_intent.closeness`), trong cùng bậc giữ thứ tự của `intent.rank` (nhu cầu, rồi CO₂ thấp trước). Tối đa / tối thiểu / khoảng: lọc giá rồi CO₂ thấp trước như cũ; không có gì trong khoảng → món gần khoảng nhất (`relaxed` = ["budget"] nếu chỉ có tối đa, như cũ; ["price"] nếu có tối thiểu). Thứ tự giá ("cao cấp nhất") do server giữ, LLM không đổi được. Trang ghi câu của server trước tóm tắt: "Có N laptop khớp yêu cầu với giá trong khoảng A – B (±20 % quanh X)" / đã nới khoảng / không có gì trong ± 50 %. Dải "related" cũng theo khoảng giá. Plan thêm `price_target_vnd`, `price_kind`, `price_order`, `price_band {min_vnd, max_vnd, pct, widened, count}` (chỉ thêm trường).
  - LLM plan (`PAGE_PLAN_SCHEMA`) thêm `min_price_vnd`, `price_target_vnd`, `price_order` + luật giá trong prompt; `heuristic_plan` dùng `price_intent` (trước đây "trên 20 triệu" bị đọc thành "tối đa 20 triệu").
  - `assistant/mcp_agent.py`: khi có `ASSISTANT_MCP_URL` và nhà cung cấp là OpenAI, LLM gọi **tool của MCP server có sẵn** qua client chính thức `mcp.Client` (streamable HTTP, SDK `mcp==2.3.0`): vòng 1 = function calling với search_products / compare_products / get_product_co2 / explain_co2_method (không có create_test_order; `create_page=false`, `catalogue=true`, `limit=10` bị ép và ẩn khỏi model); id sản phẩm tool trả về vào chung `retrieve` và qua cùng kiểm tra (loại, khoảng giá, nhu cầu) với database; vòng 2 cùng cuộc hội thoại, không tool, trả layout + chữ có placeholder (`PAGE_SCHEMA`, `fill_text`). Không gọi plan riêng nữa ở chế độ này (2 lệnh LLM / câu như trước). Giới hạn: 1 vòng tool, 4 lệnh gọi, 10 s mỗi lệnh MCP, 40 s cả vòng (`ASSISTANT_MCP_*`). MCP lỗi / hết giờ / không có key → đường cũ (plan + `retrieve`), `meta.mcp_error`. `page.meta` thêm `tools` [{name, arguments, ok, products, ms}], `mcp_matched` (ứng viên cuối mà tool cũng trả), `llm_usage` {calls, input_tokens, cached_input_tokens, output_tokens}. Placeholder sai dạng (`{{understood.price.max_vnd}}`) giờ làm câu bị bỏ, không in ra.
  - Giá gpt-4o (tính chi phí đo): 2,50 USD / 1 triệu token vào, 1,25 USD token vào đã cache, 10,00 USD / 1 triệu token ra — https://developers.openai.com/api/docs/pricing (truy cập 09/12/2026).
- Lưu trữ `assistant/store.py`: Postgres (bảng assistant_page, test_order, test_order_item, test_order_event, carbon_registry_sim, sim_exchange_order, sim_secret, sim_account, sim_session) nếu có `POSTGRES_URL`, không thì bộ nhớ. SQLAlchemy import lười.

## 6. Frontend (route trong `src/App.jsx`)
`/` (ô Hỏi AI) · `/search` · `/product/:id` (FormulaCard, LifecycleDiagram, món xanh hơn, nút Hỏi AI/So sánh/Giỏ) · `/assistant` (chỉ chuyển tiếp: mở `/search` + bong bóng Hỏi AI, xem T33) · `/assistant/:id` (trang trả lời đầy đủ để chia sẻ: `PageRenderer` + `components/assistant/sections/`) · `/compare?ids=` · `/method` (`src/i18n/method.js`) · `/cart` (localStorage) · `/checkout` (banner CHẾ ĐỘ THỬ, không có ô thẻ; ô chọn bù carbon mô phỏng) · `/orders/:id` · `/carbon-registry`, `/carbon-registry/:serial` (sổ tín chỉ mô phỏng) · `/carbon-exchange` (sàn tín chỉ mô phỏng).
### Ô tìm thông minh và đổi ngôn ngữ không giật (2026-11-24)

- `components/common/DevicePicker.jsx` (dùng ở `/trade-in` "Máy cũ của bạn" và giỏ → AI mua giúp): gõ vài chữ, lọc ngay; nhóm
  "Loại máy" (trung vị loại, ≈kg) và "Sản phẩm" (`/api/search`, có số CO₂); không dấu, hiểu tên dòng máy (`lib/deviceMatch.js`:
  mac → laptop, iphone/galaxy → điện thoại, airpods → tai nghe…, có test); ↑ ↓ Enter Esc; bỏ bản trùng tên, trùng tên ngắn thì ghi
  cấu hình (`variantOf`) hoặc nơi bán; "Dùng '…', tự nhập số CO₂". Danh sách không còn chữ "(trung vị danh mục)".
- AI mua giúp: ô "Gõ điều bạn cần" đọc câu bằng bộ hiểu câu của `/api/search` (`understood`) khi đang gõ → tự chọn loại, ngân
  sách, ưu tiên (CO₂ thấp / "rẻ" → giá); bỏ lựa chọn tự động khi câu không còn nói tới; hiện "Đã hiểu", số sản phẩm khớp, 3 gợi ý.
- Đổi ngôn ngữ không giật (đo bằng script vị trí khối, 1280/1440/1920): khối "Khách" ở thanh trên rộng cố định (cụm EN/FR/VI
  trước lệch 49 px → 0); tab giỏ, nút đầu trang So sánh rộng cố định; thẻ AI insight (CO₂ world) và "Vì sao đáng cân nhắc" giữ
  chiều cao khi tải lại; gợi ý trên bản đồ một dòng; nhãn ô số liệu CO₂ world một dòng (tiếng Pháp ngắn lại); đầu trang Phương
  pháp không xuống dòng; `html { scrollbar-gutter: stable }`. Chênh lệch còn lại chỉ do đoạn văn dài ngắn khác nhau ở phần dưới.

### Giỏ hàng + AI mua giúp `/cart` (2026-11-24, bản thiết kế "Giỏ hàng và ví AI")

- Hai tab (`?tab=ai`): "Giỏ của tôi" (thẻ món: ảnh, giá, ≈kg · điểm xanh, − n + Xóa; gợi ý món xanh hơn; "Tóm tắt" tổng tiền / CO₂
  vòng đời, "Thanh toán thử", "Nhờ AI mua giúp") và "AI mua giúp" (`components/cart/AiBuyer.jsx`). Thanh trên trống như thiết kế.
- AI mua giúp = `lib/aiBuyer.js` `planPurchase` (có test): `/api/search` (có giá + CO₂, sắp `co2_asc` hoặc `price_asc`, ngân sách)
  → 3 món đầu, chọn món đầu (`recommend` để ghi chênh lệch) → nếu có máy cũ: `tradeIn` (bán lại, cùng công thức `/trade-in`)
  → `POST /api/orders/test` `created_by: "assistant"` → dừng ở "awaiting_confirmation", link `/orders/{id}` để người bấm xác nhận.
  Không có ô ví / thẻ / ngân hàng; không bao giờ gọi confirm (theo CLAUDE.md). WebMCP `buy_for_me` gọi cùng hàm.
- ChatGPT Wallet / thanh toán thật: không làm (CLAUDE.md + `docs/demo/mcp-chatgpt.md` §7).
- `RANKING_LLM_EXPLANATIONS="0"` trong `.env.dev`: `/query` 10–17 s → 0,3 s (Ollama luôn quá giờ), MCP hết lỗi quá thời gian.
- Trang AI: thêm chỗ trống `{{pN.source}}` (tên nguồn số CO₂ bằng chữ).
- Thu cũ đổi mới: đầu trang theo bản thiết kế mới (tiêu đề + hình cùng hàng, ô "Có thể giảm tới" trải ngang bên dưới).

### Thu cũ đổi mới `/trade-in` (2026-11-24, bản thiết kế "Thu cũ đổi mới.pdf")

- Menu: mục "Thu cũ đổi mới" giữa So sánh và Giỏ; thanh trên "Tìm sản phẩm › Thu cũ đổi mới". `pages/TradeIn.jsx`, phép tính `lib/tradeIn.js` (có test).
- Máy cũ: trung vị loại (`/api/categories`), sản phẩm vừa xem, hoặc tự nhập; Bán lại / Tái chế; "người mua sau còn dùng thêm R năm"
  (mặc định ⌈L/2⌉, tối đa L). Máy mới: danh sách so sánh + vừa xem + xanh nhất mỗi loại, hoặc tự nhập (tên, kg, loại).
- Công thức (cùng nguyên tắc `docs/research/co2-formula.md` §3.3–3.4, không lấy số trong bản vẽ vì không khớp tham số dự án):
  refurbished = N − (1 − 0,2) × P_mới (P_mới = chặng sản xuất của máy mới từ API); bán lại = N − (1 − 0,2) × P_cũ × R ÷ L
  (P_cũ = kg × tỷ lệ sản xuất của loại); tái chế không trừ; cả hai = trừ cả hai (có thể âm: "tránh được nhiều hơn phát sinh").
  0,2 = `REFURBISHED_EMBODIED`, tỷ lệ = `stage_shares.json`, L = `CategoryParams`; test đối chiếu thẳng với các file đó.
- Ví dụ: MacBook Air 13 (145 kg, sản xuất 108,75) + laptop cũ 277,2 kg bán lại 2/4 năm → refurbished 58; đổi máy 61,84; cả hai −25,16.

### So sánh `/compare` (2026-11-24, bản thiết kế "Khám phá hợp nhất (1).pdf")

- Thanh trên "So sánh › Bảng so sánh". Đầu trang: "So sánh n/4", chip gợi ý "+ món" (vừa xem + sản phẩm liên quan của món đầu;
  bỏ món đang so và bản trùng tên ở cửa hàng khác; trùng tên ngắn thì ghi thêm cấu hình), "Tìm thêm" (ô tìm), "Xóa tất cả".
- Thẻ xanh "Nên chọn" + mục "1 Tính như thế nào" (`components/compare/CompareHero.jsx`), số từ `lib/compareMath.js` (`recommend`,
  có test): món CO₂ thấp nhất (hoà thì rẻ hơn, rồi điểm xanh cao hơn), so với **món đứng thứ hai**; CO₂ giảm = (thứ hai − chọn) ÷ thứ hai;
  giá = chọn − thứ hai (đắt hơn thì ghi "+… đắt hơn"); so với trung vị loại (`/api/categories/{cat}/stats`). Huy hiệu chỉ khi đúng
  duy nhất. Chỉ hiệu số và phần trăm, không tính lại CO₂. Khác loại hoặc khác phạm vi CO₂, hay < 2 món có số → "Chưa chọn hộ".
- Thẻ từng món: thanh CO₂ (cùng thang khi cùng loại) + vạch trung vị; 3 thẻ phép tính (trừ, chia). Mục "2 Bảng so sánh chi tiết"
  giữ bảng cũ, kết luận của API. Có nút robot Hỏi AI (điền sẵn "So sánh A và B…").
- `variantOf` ghi cả đời chip Apple (M4 · 24GB/512GB) để phân biệt MacBook cùng cỡ.
- Bảng chi tiết: đầu cột chỉ có ảnh, tên, "Thêm vào giỏ thử" (giá đã có ở hàng Giá; bỏ nút Remove, xoá bằng "Xóa tất cả" hoặc khay
  ở Find products); bỏ ghi chú độ tin cậy và câu kết luận dưới bảng (trùng thẻ "Nên chọn"). Dòng phép tính chỉ xuống dòng
  trước dấu phép tính hoặc "=" (`CalcLine`), không cắt giữa con số.
- **Chatbot Hỏi AI ở mọi trang** (T33, 09/12/2026): xem mục "Bong bóng Hỏi AI" bên dưới.

### Bong bóng Hỏi AI (T33, 09/12/2026) — thay trang `/assistant`

- `GlobalAskAi` (`components/find/AskAiDock.jsx`) gắn một lần ở `App.jsx`, ngoài `<Routes>` nên không bị dựng lại khi đổi trang.
  Bấm robot → cửa sổ chat: máy tính là khung cố định góc phải dưới (rộng 460 px, cao ≤ 720 px và ≤ chiều cao cửa sổ,
  cuộn bên trong); điện thoại (< 640 px) là sheet toàn màn hình (khóa cuộn trang sau). z-50: dưới pop-up sách CO₂ /
  teardown (z-[60]). Esc đóng, Tab không thoát khỏi cửa sổ, đóng thì focus về nút robot.
- Câu trả lời hiện **trong cửa sổ** (`components/find/ChatAnswer.jsx`), dựng từ cùng page spec của `POST /api/assistant`:
  cảnh báo (mã → câu dễ đọc qua `warningText` trong `PageRenderer.jsx`, dạng `mã` hoặc `mã:chi tiết` như `no_spec_data:battery`;
  mã lạ thì giữ nguyên; `number_check_failed` không hiện), tóm tắt (đã thay placeholder ở backend). Từ 14/12/2026 không còn
  khung "Tôi hiểu bạn đang cần" (`PlanPanel`) và dòng `page.meta` (model · ms · số câu sai số) ở cả `ChatAnswer` lẫn `PageRenderer`;
  backend vẫn trả `plan` và `meta` trong page spec,
  danh sách món đề xuất gọn (ảnh, tên → `/product/:id`, kg = `co2e_kg` của dòng sản phẩm, giá, lý do), nút So sánh / Thêm vào
  giỏ thử (nút Chia sẻ đã bỏ 14/12/2026 vì dẫn sang trang `/assistant/:id` cũ), "Chi tiết" mở các phần còn lại bằng `SECTION_COMPONENTS` (công thức, vòng
  đời, biểu đồ, thống kê, tiết kiệm, nguồn). Không tính lại số nào. Dòng công thức (`expression`, backend chỉ gửi tiếng Việt) hiện bản tiếng Anh
  theo `method` khi trang ở tiếng Anh (`formulaExpression` trong `co2/FormulaCard.jsx`).
- Hỏi tiếp: câu gõ sau một câu trả lời được gửi kèm `parent_id` = id câu trả lời trước (backend đã hỗ trợ sẵn: ghép
  "câu cũ — câu mới"); dòng "Hỏi tiếp câu: …" có nút "Câu mới" để hỏi riêng; "Cuộc trò chuyện mới" xóa hết. Câu do một trang
  đưa vào (`openAskAi`) luôn hỏi riêng, không kèm `parent_id`.
- Cuộc trò chuyện lưu `sessionStorage` khóa `spf.askai.chat.v1` (`lib/askAi.js`, tối đa 12 lượt; đầy quota thì lượt cũ chỉ giữ id
  và tải lại bằng `GET /api/assistant/{id}`), nên còn nguyên khi đổi trang / tải lại, mất khi đóng tab. Lịch sử câu hỏi vẫn ghi
  `localStorage` `spf.assistant.history` như trước. Bấm link trong chat: máy tính giữ cửa sổ mở; điện thoại thu sheet lại.
- Cửa sổ trống: lời giới thiệu, 5 câu ví dụ, "Chọn nhanh bằng vài lần chạm" (`NeedPicker` + `composeQuery`, chuyển từ trang
  `/assistant` cũ), "Câu hỏi gần đây" (mở lại câu trả lời cũ vào chat). Giọng nói (`VoiceInput`) cạnh nút gửi.
- Mở từ trang khác: `openAskAi(text, { send })` (`lib/askAi.js`). Trang sản phẩm "Ask the AI about it" → điền sẵn câu;
  sách CO₂ **không còn nút hỏi AI** (đã bỏ 09/12/2026 theo yêu cầu; nếu chat mở khi sách đang mở thì `Co2BookModal` nghe
  sự kiện `spf:ask-ai` và đóng sách); ô hỏi ở `/` →
  hỏi ngay; nút "Ask AI" ở `/`, thẻ "Ask AI" (Overview `GoFurther`), `/search`,
  `/compare` tự gợi ý câu đang tìm / các món đang so sánh. WebMCP `ask_ai_page` hiện câu trả lời trong cửa sổ và trả link chia sẻ.
- `/assistant` (cả `?q=…` và `&go=1`) → chuyển sang `/search`, mở cửa sổ, điền câu (gửi luôn nếu `go=1`). `/assistant/:id` vẫn
  là trang đầy đủ cho link chia sẻ / MCP; nút "← Hỏi câu khác" mở bong bóng.
- Đã bỏ (trang `/assistant` cũ): lưới chọn thiết bị cỡ lớn + thanh "YOUR REQUEST" (thay bằng bộ chọn gọn trong chat),
  `WhatFits.jsx` (3 món gợi ý từ `/api/search` theo lựa chọn), khối "Bạn vừa xem" (sản phẩm xem gần đây), nút "Xóa lịch sử"
  và danh sách lịch sử đầy đủ (chat chỉ hiện 5 câu gần nhất), yêu cầu mẫu mở sẵn.
- Test: `components/find/__tests__/AskAiChat.test.jsx` (câu trả lời thật của staging, `fixtures/assistant_*.json`, lệnh chụp ghi ở
  đầu file; quét mã nguồn: không còn địa chỉ `/assistant` ngoài App, Assistant, AssistantPage, AppShell, `lib/askAi.js`, api) và
  `src/lib/__tests__/askAi.test.js`.

### Phương pháp CO₂ `/method` (2026-11-24, bản thiết kế "CO₂ method.pdf")

- `pages/Method.jsx` + `components/co2/MethodLadder.jsx` (thay MethodExplorer/MethodFlow/MathBits đã xoá). Thanh trên: chỉ tiêu đề trang.
- Đầu trang: "Một con số CO₂ được tính như thế nào", nút "Xem công thức chung", thẻ "Ví dụ đang xem · Đổi".
- "Thử với sản phẩm của bạn" (`?case=`): Công thức (ký hiệu) · ví dụ thật (`?product=`) · Có số công bố / Có sản phẩm tương tự
  (sản phẩm thật nguồn `manufacturer` / `neighbor_average`, ưu tiên cùng loại với ví dụ) · Không có dữ liệu (**minh họa**: trong danh
  mục hiện tại mọi sản phẩm đã tính đều dừng ở bậc 1–3) · "Nhập số liệu của riêng bạn" (cùng quy tắc, ghi rõ là minh họa).
  "Chạy minh họa" kiểm tra từng bậc (850 ms/bậc) rồi mới hiện kết quả.
- Thang 4 bậc khớp `etl-worker` (`carbon_estimator.py`): 1 đúng model 0,9 · 2 trung bình mẫu cosine ≥ 0,66 (≤ 5) 0,5 ·
  3 trung vị loại × (s ÷ s₀)^b 0,35 · ∅ để trống. Số trong ô lấy từ `formula.steps` của API, không tính lại.
- Thẻ Kết quả: kg, Ước tính/Hãng công bố, "Bậc n của 4", tin cậy, "Xem phép tính đầy đủ ↓" (#calc), ▶ thế giới CO₂, sách CO₂.
- Bên dưới: phép tính đầy đủ + vòng đời, "Những điều cần biết", "Chi tiết kỹ thuật" (mở sẵn, tên tiếng Việt theo thiết kế).
  Có nút robot Hỏi AI như Find products.

### Find products = tìm kiếm + Hỏi AI + sách CO₂ (2026-11-24, bản thiết kế "Khám phá hợp nhất.pdf")

- Menu: Overview · CO₂ world · **Find products** · CO₂ method · Compare (số món) · Cart & test orders · System. Mục "CO₂ book" và
  "Ask AI" bỏ khỏi menu (Hỏi AI là bong bóng ở mọi trang, T33); `/story`, `/story/:id`, `/assistant/:id` vẫn chạy và làm sáng mục Find products
  (`NAV[].also` trong `AppShell.jsx`). Tab điện thoại: Overview · World · Find · Compare · Cart.
- Trang `/search` (`SearchResults.jsx`): ô tìm hiểu câu ("Laptop dưới 20 triệu, CO₂ thấp" → loại + giá + CO₂ thấp; nút ✦; câu gõ chữ gửi `relax=true`, khi db-search tự nới thì `components/find/RelaxedNotice.jsx` ghi "Chỉ n sản phẩm chứa đủ mọi từ… / Không có kết quả khớp cho …" (vi/en) kèm các nút "Bỏ …"),
  chip danh mục (Laptop, Màn hình, Máy tính bảng trước), menu giá (dải 10/20/30/50 triệu) và sắp xếp ("CO₂ thấp" = `complete`),
  thẻ `components/find/FindCard.jsx` (tên ngắn `lib/shortName.js` + dòng cấu hình, ≈kg lớn, giá hoặc "—", nút **CO₂ book** →
  pop-up `components/story/Co2BookModal.jsx` (mọi lối vào sách CO₂ khác — trang sản phẩm "Read as a book", Trade-in, thang phương pháp, Overview, trợ lý, kệ sách — cũng mở pop-up này qua `Co2BookLink.jsx`) (cùng `StoryBook` của `/story/:id`, không rời trang Find; pop-up gần kín màn hình, sách và nút Trước/Sau vừa khít cửa sổ, không thanh cuộn nào: trang dài hơn giấy thì chữ tự thu nhỏ vừa trang (`Flipbook` `fit`, CSS zoom ≥ 0,5), tự lật ngay khi mở; trong pop-up mở sách món khác thì đổi sách tại chỗ), nút so sánh), khay `CompareBar.jsx` (n/4, bỏ từng món, → `/compare`), nút robot `AskAiDock.jsx` (cửa sổ chat, câu trả lời hiện ngay trong cửa sổ;
  "Hỏi AI về câu này" điền sẵn câu đang tìm). Thanh trên của trang này là breadcrumb "Find products › …", không có ô tìm/biểu tượng.
- **Tìm bằng ảnh (T17)** `components/find/PhotoSearch.jsx`: nút ảnh trong ô tìm ("Search with a photo") + nút máy ảnh trên màn hình cảm ứng (`<input type=file accept=image/* capture=environment>`); ảnh xem trước, "Bỏ ảnh", tiêu đề "Results for your photo", kết quả là thẻ Find bình thường (không có nút "Inside the machine" vì `/query` chưa trả `has_specs`); lỗi loại tệp / quá lớn / không đọc được / máy chủ (có Thử lại). Ảnh không nằm trong URL nên kết quả ảnh là trạng thái trang; gõ chữ rồi tìm thì bỏ ảnh. Đã xóa `SearchBar`, `Header`, `ImageButton`, `ImpagePopup` (không trang nào dùng) và khóa `search.image.*`.
- Ảnh sản phẩm: CDN cửa hàng trả 403 khi có Referer localhost (trình duyệt báo `ERR_BLOCKED_BY_ORB`) → `<img referrerPolicy="no-referrer">`.

### Bản thiết kế "CO₂ formula redesign (4).pdf" trang 2–9 (2026-11-24) — bố cục hiện hành

Mỗi trang bám theo một trang PDF; ô [PRICE]/[STORE]/[CO₂] trong bản vẽ được điền bằng dữ liệu thật.
- **Font/khung**: tiêu đề serif Fraunces (`--font-display`), chữ Be Vietnam Pro; nút ngôn ngữ EN/VI không cờ.
- **p2 Overview `HowCalculated`**: `components/co2/ThreeSteps.jsx` (tìm mẫu giống → cộng → chia, ô kết quả xanh đậm),
  nút "See the N similar products" / "The other methods and their order". Ký hiệu toán: `co2/MathBits.jsx`.
- **p3 CO₂ world `/world/:id`**: thẻ đầu (tên serif, chip kg/điểm xanh/độ tin cậy/công thức/so với loại, link Book mode · Method),
  thẻ bản đồ (thanh công cụ What if / Guided explanation / ? + − ⤢, chân thẻ là thanh chặng), dưới là
  `GreenPanel lifestyleOnly` + `InsightCard`. Cảnh đi vào và ‹ › vẫn như cũ. Thay cho bố cục cũ ở mục dưới.
- **p4 Sách CO₂ `/story`**: `components/story/BookShelf.jsx` — tìm kiếm, kệ 3 cuốn của sản phẩm thật (xanh nhất mỗi loại,
  huy hiệu "Lowest CO₂ of N" khi greener_than_pct ≥ 99,5), ô danh mục. Flipbook `/story/:id` giữ nguyên.
- **p5 Phương pháp `/method`**: `MethodFlow.jsx` là thang 4 bậc (1/2/3/∅, Yes/No/Not needed, thanh độ tin cậy, bậc của sản phẩm
  mở ra với số thật), cột phải: Result, Green score, "Step into each stage", Read book / Enter world. Đầu trang: "Worked example · Change".
- **p6 Find products `/search`**: không còn cột lọc bên trái; chip danh mục có số đếm + "More filters" (ngăn kéo `SearchFilters`),
  chú thích "About the photos". Không gõ chữ thì sắp xếp `complete` (db-search `SORTS["complete"]`: đủ giá + CO₂ + ảnh riêng trước,
  rồi lần lượt món CO₂ thấp nhất của từng loại — `row_number() OVER (PARTITION BY category)`; chỉ sắp xếp, không lọc).
  Không còn ghim sản phẩm (đã bỏ `DEMO_PINNED_IDS`, 05/12/2026): `p.id` chỉ dùng để phá thế hòa cuối cùng (`tests/test_default_order.py`).
  Thẻ `common/ProductCard.jsx`: vùng ảnh xám, nhãn "Full info" (`hasFullInfo`: giá + CO₂ + ảnh riêng), nơi bán, viên CO₂ + nguồn ngắn,
  giá, nút so sánh/giỏ tròn. `ProductThumb tone="soft"`: ảnh thay thế ghi "Photo: <mẫu>" (cùng hãng, cùng loại, giá gần nhất).
- **p7 Ask AI `/assistant`**: đã thay bằng bong bóng Hỏi AI (T33, 09/12/2026); `/assistant` chỉ còn chuyển tiếp. Trang cũ (lưới thiết bị,
  thanh "YOUR REQUEST", `WhatFits.jsx`) xem `git show 200b9aa:frontend/src/pages/Assistant.jsx`.

- **Flipbook**: mọi cách đổi trang (góc trang, phím, nút Prev/Next, chấm trang, Autoplay, link trong sách) đều lật trang 3D;
  điện thoại lật từng trang (lá trang lật sang trái). `prefers-reduced-motion` thì đổi trang không hiệu ứng.
- **Ảnh thật trước**: mọi cách sắp xếp của db-search, khi bằng nhau, đặt sản phẩm có ảnh riêng trước (`_OWN_PHOTO`, chỉ sắp xếp);
  "Lowest CO₂" vẫn theo đúng CO₂ nên món không ảnh mà CO₂ thấp hơn vẫn đứng trước. Ask AI "What fits" lọc `has_image=true`.
- **CO₂ world đã đối chiếu API** (55051, laptop xanh nhất): kg, điểm xanh, độ tin cậy, các chặng (cộng lại = tổng), tuổi thọ
  (khớp `CategoryParams` ở `etl-worker/green/co2_formula.py`), món xanh hơn đều đúng. Ô "Materials" ghi "in production →"
  (đã gộp trong Production); thẻ AI insight ghi "Median of N in its category" (trung vị catalogue, khác trung vị báo cáo hãng
  trong công thức).

- **AI bằng GPT** (24/11): `OPENAI_API_KEY` trong `.env` gốc → assistant chạy `openai:gpt-5.4-mini` (`/api/health`).
  Bộ kiểm tra số (`page_spec.fill_text`) coi "CO2"/"CO2e" là ký hiệu, chấp nhận `{{…green_score}}/5`, nhận tên trường
  savings (`lifecycle_kg_saved`, `trees_year`), gộp "%%"; câu bị bỏ được ghi log `assistant: dropped a sentence`.
  Prompt gửi `placeholders` dạng tên → giá trị in ra. Smoke e2e với GPT thật: ALL OK, failures=0.
- **Khởi động lại dịch vụ**: luôn dùng `--no-deps` (thiếu nó Docker tạo lại cả database). db-search, ranking, etl-worker
  có `pool_pre_ping=True` nên tự nối lại khi database khởi động lại.

### Giao diện đã được duyệt — không thiết kế lại (2026-11-24, phần world đã thay bằng p3 ở trên)

- **CO₂ world** giữ đúng bố cục người dùng duyệt (bản gốc: `git show 31fd3bc:frontend/src/pages/World.jsx`):
  thẻ trái (tên, chip kg/điểm xanh/độ tin cậy/công thức/so với loại, "Book mode · Method", gợi ý bấm),
  bong bóng kg trên vòng lặp, thanh dưới `Materials | Production … | Total`, nhãn "Circular lifecycle", panel Sống xanh.
  Số từng chặng = tổng × tỷ lệ điển hình của loại khi `basis ≠ "formula"`: bong bóng ghi thêm "estimate", thanh dưới có title giải thích.
- **Sách CO₂** `/story/:id`: bìa cứng xanh, chiều cao theo màn hình (`useBookHeight`), hình có trần chiều cao
  (`.sb-paper svg[role=img]`), chừa chỗ số trang/góc lật; điện thoại: trang cao theo nội dung (không cuộn trong trang).
- **Ngôn ngữ**: chỉ còn **EN và VI** (bỏ tiếng Pháp 08/12/2026: `fr.json` đã xóa, `SUPPORTED_LANGS = ["en", "vi"]`, `tri(lang)(vi, en)`; "fr" đã lưu hoặc `?lang=fr` → tiếng Anh; assistant `/api/assistant`, `/api/compare`, `/api/explain` coi lang khác en/vi là en). Tiếng Anh mặc định; `?lang=` chỉ áp dụng lượt xem đó, không lưu (khóa `spf.lang.v3`). Test: `frontend/src/i18n/__tests__/noFrench.test.jsx`.

### CO₂ là trọng tâm (2026-11-23)

- **Overview** mở bằng `components/dashboard/Co2Spotlight.jsx` (cuốn sách CO₂ mở sẵn của một sản phẩm thật),
  rồi `HowCalculated` (công thức), sau đó mới tới tìm sản phẩm.
- **Sách CO₂** `/story/:id` (flipbook) có lại lối vào: menu bên trái, Overview, trang sản phẩm, khung đầu CO₂ world,
  trang Phương pháp. Các trang chặng trong sách theo cùng nguyên tắc: chỉ in kg từng chặng khi `basis = "formula"`.
- **CO₂ world**: bấm vật thể (mỏ, nhà máy, tàu, nhà, nhà máy điện, trạm tái chế) → phóng vào cảnh; ‹ › / vuốt / ←→ để nhảy
  qua lại; Esc để lùi. Lời trong cảnh theo tỷ lệ điển hình.
- **Phương pháp CO₂**: `components/co2/MethodFlow.jsx` — sơ đồ quyết định 3 câu hỏi → 3 cách tính → kết quả, đường
  của sản phẩm được tô sáng (mũi tên SVG có marker). `MethodExplorer.jsx` bọc sơ đồ bằng chính bộ cảnh của CO₂ world
  (`SceneNavigator` + `SceneView`, `?scene=`), nên bấm ô nào cũng bước vào cảnh tương ứng.

### Giải thích CO₂ dùng chung (2026-11-23)

- `frontend/src/lib/co2Formula.js` — `co2Explanation(co2, lang)` trả về: phương pháp, công thức
  (dạng ký hiệu + thế số, token hóa để tô màu biến), danh sách biến {nhãn, giá trị, đơn vị, ghi chú},
  nguồn tham chiếu, giới hạn. `category_model` **bỏ hệ số cỡ màn hình** khi `slope/screen_inch` null.
- `components/co2/Co2Explainer.jsx` — lớp 1 luôn hiện công thức + kết quả; lớp 2 (bấm "Xem cách tính"):
  nguồn dữ liệu → giá trị → thay số → kết quả & giới hạn + điểm xanh. Dùng ở Overview, trang sản phẩm,
  trang Phương pháp.
- `components/co2/WhyConsider.jsx` — "Vì sao đáng cân nhắc" (`POST /api/explain` topic `insight`),
  có nhãn khi là câu soạn từ dữ liệu (chưa có khóa AI). Dùng ở Overview, kết quả tìm, sản phẩm, so sánh.
- `components/co2/LifecycleJourney.jsx` + `lib/lifecycleText.js` — 4 giai đoạn, mỗi giai đoạn trả lời
  *là gì / vì sao phát thải / bạn làm được gì*. Khi `lifecycle.basis = "typical_share"` (toàn bộ catalogue
  hiện nay) thì **chỉ hiện tỷ lệ điển hình của loại**, không gán kg cho sản phẩm.
- `lib/needs.js` + `components/assistant/NeedPicker.jsx` (dùng trong bong bóng Hỏi AI) — chọn nhanh thiết bị / mục đích / ngân sách /
  ưu tiên; `composeQuery` ghép thành câu mà parser backend hiểu (3 ngôn ngữ), `toSearchParams` ghép
  thành bộ lọc `/search`.
- `lib/categories.js` — một thứ tự danh mục cho cả site; `searchCategory()` đổi khóa CO₂ (`computer_monitor`)
  sang slug tìm kiếm (`monitors`). Thanh đo trong thẻ danh mục là **thang tuyến tính riêng từng loại**.
- `components/ui/DeviceIcon.jsx` + `deviceIconPaths.js` — 48 icon 24px (2 lớp, currentColor) trích từ
  bộ icon của dự án.
- `components/common/ProductThumb.jsx` + `lib/standInImage.js` — ảnh thật → ảnh cùng hãng cùng loại
  (nhãn "Ảnh minh họa") → icon thiết bị.

- **Thế giới CO₂** `/world`, `/world/:id` (trải nghiệm chính): **vòng khép kín** ① Sản xuất → ② Vận chuyển → ③ Sử dụng → ④ Thu hồi & tái chế → mũi tên "vật liệu thu hồi" quay về mỏ/nhà máy. Góc trái `FormulaHud.jsx`: công thức của đúng sản phẩm (ký hiệu + thế số + dải chấm các mẫu giống, rồi điểm xanh 5·ln(U/c)/ln(U/L)); thanh dưới là phương trình Sản xuất + Vận chuyển + Sử dụng + Thải bỏ = Tổng. Bên phải `GreenPanel.jsx` (≥1280px; nhỏ hơn là nút "Sống xanh"): chọn thiết bị ít CO₂ (món xanh hơn), dùng lâu hơn (CO₂/năm = tổng ÷ số năm, mô phỏng), mang đi tái chế (cảnh tái chế), "Nhận định AI" (`POST /api/explain` topic `insight`), vòng tuần hoàn. Khung nhìn ban đầu `home()` canh vòng lặp vào vùng trống giữa các thẻ. Helper `src/lib/co2Formula.js`. Trang Overview: `components/dashboard/FormulaSteps.jsx` (4 bước tính với từng thành phần tô màu + ví dụ thật). Bản đồ SVG kéo/phóng to, 5 chặng có xe/tàu/máy bay, bong bóng CO₂ theo kg, bấm vật thể bất kỳ → khung giải thích (`POST /api/explain`, câu soạn sẵn hoặc AI), nút "❓ hỏi bất kỳ chỗ nào", mô phỏng nếu-thì (nơi sản xuất, tàu/máy bay, lưới VN/điện mặt trời, số năm, máy tân trang; tính tương đối với số chính thức), tour "▶ Xem giải thích từng bước" kết thúc bằng phép tính hiện từng số. **Đi vào cảnh** (`components/world/scenes/`): bấm vật thể → phóng vào cảnh toàn màn hình của chặng (nguyên liệu, nhà máy, vận chuyển, sử dụng, thải bỏ, công thức, so với cùng loại); vòng sáng trong cảnh → cảnh con (chip, màn hình, pin, vỏ; tàu vs máy bay; lưới điện VN với hệ số IPCC; số năm dùng; rác điện tử; tái chế); kéo/vuốt ngang hoặc ←/→ sang chặng kế bên; Esc/thanh đường dẫn để lùi; `?scene=production/chip`. Deep link: `?focus=transport`, `?ask=factory`, `?origin=VN&mode=air&grid=solar&years=6&refurb=1&sim=1`, `?tour=1&step=6`. Code: `src/pages/World.jsx`, `components/world/`. Hình minh họa AI (tùy chọn): `python scripts/demo/generate_illustrations.py --yes` → `frontend/public/illustrations/` (chưa tạo; cần OPENAI_API_KEY).
- **Sách lật CO₂** `/story` (tìm sản phẩm) và `/story/:id` (12 trang: bìa, con số nghĩa là gì, bản đồ 5 chặng bấm được, sản xuất, vận chuyển, sử dụng, thải bỏ, công thức thế số, so với cùng loại, WEFE/đô thị thông minh, hành động, nguồn). `?p=N` mở thẳng trang N, `?auto=1` tự lật. Code: `src/pages/Story.jsx`, `components/story/` (Flipbook, Illustrations = SVG động theo dữ liệu, storyText = lời kể vi/en). Ví dụ demo: `/story/55051` (màn hình MSI 27", 544,4 kg = 491,5 × 1,108).
- API: `src/api/client.js`; **mock**: `VITE_MOCK_API=1` → `src/api/mock.js` (chỉ là dự phòng khi không có backend). Khi bật, mọi trang có dải `MockBanner` "DỮ LIỆU MẪU" (`components/common/States.jsx`, gắn ở `App.jsx`). `vite build` với `VITE_MOCK_API=1` bị chặn (`frontend/mockGuard.js`); muốn build dự phòng ngoại tuyến có chủ đích thì đặt thêm `ALLOW_MOCK_BUILD=1`.
- `src/webmcp.js`: WebMCP (`navigator.modelContext`), 5 tool, không hỗ trợ thì bỏ qua.
- Chữ: `src/i18n/vi.json`, `en.json` (+178 key). Định dạng/màu điểm xanh: `src/lib/format.js`.

## 7. MCP / ChatGPT ([demo/mcp-chatgpt.md](demo/mcp-chatgpt.md))
Tool: `search_products`, `get_product_co2`, `compare_products`, `explain_co2_method`, `create_test_order` (không bao giờ gọi confirm; tham số tùy chọn `carbon_offset` = đóng góp bù carbon mô phỏng, mặc định false, xem mục đơn thử). `search_products` thêm 2 tham số tùy chọn (09/12/2026, mặc định = hành vi cũ): `min_price_vnd`, `catalogue` (kết quả `/query` sau lọc ít hơn `limit`, hoặc không lọc được theo loại → bổ sung từ `GET /api/search` lọc loại + giá trong DB, CO₂ thấp trước, `retrieval: "catalogue"`). Chatbot của trang dùng 4 tool chỉ đọc qua `assistant/mcp_agent.py`. Rate limit `MCP_RATE_LIMIT_PER_MIN`, timeout 15 s, log JSON. Widget `ui://widget/products.html` (`text/html+skybridge`) + bản MCP Apps. Cần URL HTTPS công khai (ngrok/cloudflared) và tài khoản ChatGPT có Developer mode (nếu tài khoản hỗ trợ). Thanh toán thật trong ChatGPT ngoài phạm vi.

## 8. Biến môi trường chính
`.env` (root, từ `.env.example`): Airflow, `ANTHROPIC_API_KEY` (bí mật), `PUBLIC_WEB_URL`, `MCP_RATE_LIMIT_PER_MIN`.
`backend/.env.dev` (được commit, không để bí mật): Kafka topics, `POSTGRES_URL`, `*_URL` dịch vụ, `CO2E_*`, `CO2_GRID_EF`, `ASSISTANT_*`, `CHECKOUT_MODE=test`, `CARBON_OFFSET_*` (giá chứng chỉ + tỷ giá, mỗi số kèm nguồn và ngày; giá rỗng = tắt), `ASSISTANT_MCP_URL` (`http://mcp-server:8100/mcp`, rỗng = tắt tool) + `ASSISTANT_MCP_MAX_ROUNDS/MAX_CALLS/TIMEOUT_S`, `IMAGE_BACKBONE` (`marqo` | `b32`), `FAISS_IMAGE_MARQO_INDEX_PATH` (`/opt/faiss_index/images_marqo.faiss`), `MARQO_MODEL_DIR` (`/models/visual`). Compose: `CARBONSENSE_MODELS_DIR` (thư mục trọng số trên máy, mount chỉ đọc vào `/models` của clip-provider + etl-worker; staging dùng `./models`). Tùy chọn công cụ: `BIREFNET_ONNX`, `BIREFNET_THREADS`. Bảng đầy đủ: [co2-setup.md](co2-setup.md).

## 9. Test (không cần Docker)
| Lệnh | Số test |
|---|---|
| `etl-worker`: `pytest tests/test_exact_match.py tests/test_fallback.py tests/test_green.py tests/test_explain.py tests/test_rating_null.py tests/test_clean_db.py tests/test_display_name.py tests/test_fresh_stack.py tests/test_drop_products.py tests/test_product_spec.py tests/test_rebuild_image_index.py tests/test_build_marqo_image_index.py tests/test_manufacturer_matches.py` (công cụ Marqo cần Pillow) | 142 |
| Toàn hệ thống (Docker đang chạy): `python scripts/demo/smoke_e2e.py` | 18 bước |
| `ranking_system`: `pytest test_rrf.py test_evaluation.py test_hybrid.py test_image_search.py test_image_eval.py test_image_backbone_eval.py test_t18_eval.py test_text_embedding_eval.py test_marqo_search.py` (đánh giá ngoại tuyến + chế độ hybrid + tìm bằng ảnh + so sánh backbone ảnh + đo tìm chữ T18 + đánh giá embedding chữ + tìm ảnh Marqo, không cần catboost/khóa API; cần `search_query.py` của db-search trên PYTHONPATH, scikit-learn, faiss, Pillow) | 150 |
| Stack staging tách biệt web thật: `python -m pytest -q scripts/tests` (cần pyyaml) | 33 |
| `airflow/scrapers`: `python -m pytest -q tests` (cần scrapy 2.16.0; không cần mạng — 6 danh mục, robots.txt, giá FPT, điểm đánh giá, lọc hàng cũ, link ảnh, giới hạn mỗi loại, lọc phụ kiện / máy đọc sách, thông số kỹ thuật, API thông số FPT) | 97 |
| `assistant`: `pytest` (fake db-search + fake LLM + MCP server giả trong tiến trình; `test_api`/`test_explain_api` cần gói `anthropic`, `test_mcp_agent` cần `mcp`, chạy trong container image assistant: `-v …/assistant:/src -v …/etl-worker/green:/src/green:ro`; `test_carbon_offset.py` = bù carbon mô phỏng, `test_carbon_registry.py` = sổ mô phỏng; test Postgres chỉ chạy khi có `TEST_POSTGRES_URL` trỏ tới Postgres tạm; `test_sim_exchange.py` = sàn mô phỏng, `test_sim_auth.py` = đăng nhập số điện thoại chế độ thử) | 199 (198 + 1 bỏ qua) |
| `gateway`: `pytest tests` | 11 |
| `clip-provider`: `pytest tests` (trong image clip-provider, cần open_clip; test trọng số thật chỉ chạy khi `MARQO_MODEL_DIR` có tệp, không thì bỏ qua; `test_b32_weights.py` = ViT-B-32 đọc từ ổ mô hình) | 28 (27 + 1 bỏ qua) |
| `db-search`: `pytest tests` (cả thư mục; danh sách cũ 77 test bỏ sót `test_fitness.py`, `test_looks_like.py`; `test_relaxed_search.py` = tìm không rỗng T18b) | 103 |
| `mcp-server`: `pytest` (cài `requirements-dev.txt`: pytest-asyncio) | 27 |
| `frontend`: `npm run test` (vitest, chỉ file trong `__tests__`) + `npm run build` | 207 |
| `frontend`: `npx vitest run` (mọi file `*.test.*`, kể cả `src/lib/*.test.js`) | 263 |
- `etl-worker/tests/test_category_matcher.py`: 4 test `TestParserIntegration` **đã hỏng từ trước** (không liên quan CO₂).
- Số hãng do partner thu (12/2026): dựng bằng `scripts/research/build_partner_reference_seed.py`, đã gộp vào `carbon_reference.json`. Mẫu `exact_model_match` mang `product_urls` → bước B1 theo đúng tin bán (`green/manufacturer_matches.py`), trước luật trùng tên. Tính lại CO₂ không đụng FAISS: `python -m tools.recompute_co2` (chỉ báo cáo) / `--apply` (cần `pg_dump` trước). Kết quả và kiểm định: [research/partner-pcf-recompute.md](research/partner-pcf-recompute.md).
- Dọn database (T4, 06/12): `etl-worker/tools/clean_db.py` — audit chỉ đọc; `--apply` (cần `pg_dump` ngày hôm nay) bỏ trùng theo (URL, sàn), giá 0 → NULL, tạo unique index `ux_product_url_platform` + `ux_image_product_url`; sau đó `tools.backfill --keep-co2` dựng lại FAISS. Kết quả: [research/t4-db-cleanup.md](research/t4-db-cleanup.md). etl-worker không còn thêm lại vector FAISS/ảnh khi cào lại một sản phẩm.
- Đã chạy thật bằng Docker 23/11: dump 55.409 dòng → khử trùng còn 14.130, 7.389 có giá → backfill (`etl-worker/tools/backfill.py`) → 7.389/7.389 có CO₂ + FAISS. `scripts/demo/smoke_e2e.py`: 18/18 bước đạt (search, CO₂, related, stats, compare, trang AI, đơn thử, MCP).
- `npm run lint` hỏng sẵn vì repo không có `eslint.config.js`.

## 10. Bản đồ tài liệu
- `docs/co2-method/` — `01` bản nộp, `02` đặc tả kỹ thuật demo, `source/` tài liệu gốc 116 KB (có ảnh base64 ở cuối, đọc theo đoạn: dòng 1–537 nội dung, 539–1125 đặc tả).
- `docs/research/` — co2-formula, co2-fallback, co2-eeio-extension, co2-nhung-gi-moi, advisor-requirements (4 yêu cầu GVHD), results-co2-eval.
- `docs/demo/` — api-contract, mcp-chatgpt, video-script (3–5 phút, có phương án dự phòng mock).
- `scripts/research/` — `eval_co2_methods.py`, `audit_db_dump.py data/backups/pre_category_migration.dump`, `demo_queries.txt` (12 câu), `assistant_audit.py` + `assistant_audit_queries.txt` (31 câu T33 + 20 câu giá P01–P20, kiểm tra `price=around|max|min|range|cheapest|priciest`).

## 11. Việc còn mở (ưu tiên)
1. Đặt `OPENAI_API_KEY` (hoặc `ANTHROPIC_API_KEY`) trong `.env` rồi `docker compose -f docker-compose.dev.yml up -d assistant`; chạy `scripts/demo/generate_illustrations.py --yes` để có hình AI. Chi phí: [demo/chi-phi.md](demo/chi-phi.md). Trước đây: đặt `ANTHROPIC_API_KEY` trong `.env` để trang AI có lời giải thích do AI viết (hiện chạy chế độ câu mẫu); đo `number_check_failures` trên 12 câu demo.
2. A1: quét lại ngưỡng 0,66 với CLIP thật; A3: cào kWh/năm, công suất; A2: ≥5 số thật mỗi loại gia dụng.
3. A5: dấu "-" trong so khớp (còn 2 khớp nhầm), bỏ qua dung lượng 128/256GB. A6: `stage_share` thật thay tỷ lệ điển hình.
4. Thêm `assistant` + `mcp-server` vào `docker-compose.prod.*.yml` nếu demo trên máy chủ trường.
5. Đo `number_check_failures` và thời gian trang trên bộ 12 câu demo; quay video theo `docs/demo/video-script.md`.
