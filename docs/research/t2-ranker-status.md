# T2 — Huấn luyện lại mô hình xếp hạng (05/12/2026)

**Trạng thái:** mô hình mới đã train và đo, **chưa thay mô hình đang chạy**. Thiếu bộ ~200 cặp do người gán để kiểm chứng nhãn GPT-5 (T2 bước 3). Mọi số dưới đây là **nhãn do GPT-5 gán, chưa có người kiểm chứng**.

> **Cập nhật:** thí nghiệm lấy ứng viên hybrid (FAISS + từ khóa/danh mục) nâng NDCG@10 từ 0,539 (đang chạy) lên 0,772 — xem [hybrid-retrieval.md](hybrid-retrieval.md). Bộ câu chính giờ là 39 câu (bỏ thêm "phụ kiện điện thoại giá sỉ").

## Bộ đánh giá chính: 40 câu trong phạm vi 6 danh mục (`evaluation/queries_6cat.txt`)

Quy tắc (05/12/2026): câu đánh giá phải tìm một sản phẩm thuộc 6 danh mục đang bán. Từ `query_list.txt` bỏ 8 câu tìm hàng catalogue không có (anker power bank, mechanical gaming keyboard, portable ssd 1tb, tempered glass screen protector, gậy tripod chụp ảnh điện thoại, loa bluetooth bass mạnh, bao da ipad air, usb c hub for laptop) và thêm 8 câu mới, viết **trước khi** xem kết quả: màn hình 27 inch 2K cho đồ họa · màn hình gaming 144Hz giá rẻ · đồng hồ thông minh theo dõi giấc ngủ · apple watch series 10 · tai nghe chống ồn sony · tai nghe bluetooth nhét tai dưới 1 triệu · samsung galaxy tab s9 · điện thoại xiaomi dưới 5 triệu. Câu "phụ kiện điện thoại giá sỉ" (tìm phụ kiện) tạm giữ, chờ người dùng quyết định.

Nhãn GPT-5 cho 8 câu mới: 130 lần gọi, 54.025 token vào / 54.220 token ra, **≈ $0,61**. 32 câu cũ dùng lại nhãn đã có (FAISS trả đúng ứng viên cũ). File: `data/2026-12-05/t2-6cat/`.

| | NDCG@10 | Ghi chú |
|---|---|---|
| FAISS (cosine) | 0,577 (CI 0,454–0,702) | |
| CatBoost cũ | 0,578 (CI 0,456–0,695) | không khác FAISS (p = 0,98) |
| CatBoost cũ + CO₂ RRF (đang chạy) | 0,586 (CI 0,457–0,705) | |
| Câu không có ứng viên liên quan | 10/40 | đúng 10 câu tiếng Việt FAISS lấy sai; cả 8 câu mới đều có ứng viên liên quan |

GroupKFold 5 fold, 571 dòng (mỗi (câu, tên, giá) một dòng), cùng fold:

| Mô hình | NDCG@10 | Câu có ứng viên liên quan | p so với "mới, 7 đặc trưng" |
|---|---|---|---|
| Cũ (đang chạy) | 0,573 ± 0,102 | | |
| Mới, 7 đặc trưng | 0,631 ± 0,095 | 0,798 | — |
| Mới, 7 + 4 khớp truy vấn | 0,664 ± 0,110 | 0,848 | 0,087 |
| Mới, 3 còn dữ liệu + 4 khớp truy vấn | **0,677 ± 0,116** | **0,860** | **0,009** |

Mới (7 đặc trưng) hơn cũ ở 3/5 fold, thua ở 2/5. Đặc trưng khớp truy vấn cải thiện ở cả hai bộ câu và cả hai biến thể, nhưng mức ý nghĩa thống kê đổi theo bộ câu (bộ cũ: biến thể 7+4 có p = 0,011; bộ mới: biến thể 3+4 có p = 0,009) → với 40 câu, chênh lệch giữa hai biến thể chưa phân định được.

## Kết quả trên bộ câu cũ (`query_list.txt`, giữ để đối chiếu)

### 1. Chất lượng xếp hạng hiện tại (bộ ứng viên như người dùng thấy, gồm cả bản trùng)

40 truy vấn × 50 ứng viên = 2.000 cặp; CI 95 % bootstrap. File: `data/2026-12-05/t2/results.json`, `results_table.tex`, `fig_ndcg.png`.

| Hệ thống | NDCG@10 | CI 95 % | P@10 | MRR | MAP |
|---|---|---|---|---|---|
| FAISS (cosine) | 0,475 | 0,348–0,599 | 0,445 | 0,483 | 0,478 |
| CatBoost cũ | 0,457 | 0,332–0,587 | 0,450 | 0,489 | 0,460 |
| CatBoost cũ + CO₂ RRF (đang chạy) | 0,469 | 0,335–0,603 | 0,445 | 0,469 | 0,454 |

CatBoost cũ **không tốt hơn** FAISS thuần (kiểm định hoán vị cặp, NDCG@10: p = 0,68). Con số "95 %" cũ không đúng; không dùng.

### 2. Mô hình mới vs cũ, GroupKFold 5 fold theo truy vấn (`data/2026-12-05/t2/train_cv.json`)

Cùng fold, cùng 599 dòng đã bỏ bản trùng (mỗi (truy vấn, tên, giá) một dòng):

| | NDCG@10 trung bình ± std | Fold 1–5 |
|---|---|---|
| Mô hình mới | **0,511 ± 0,138** | 0,497 · 0,722 · 0,466 · 0,299 · 0,569 |
| Mô hình cũ | 0,449 ± 0,140 | 0,488 · 0,666 · 0,466 · 0,237 · 0,387 |

Mới ≥ cũ ở 5/5 fold (4 hơn, 1 bằng). Mô hình cũ đã được train trên chính 40 câu này (`query_list.txt`) nên so sánh nghiêng về mô hình cũ; mô hình mới vẫn hơn. Chạy lại 2 lần (seed 42) ra cùng số.

Tham số: CatBoostRanker YetiRank, 500 vòng, lr 0,05, depth 6, seed 42; 7 đặc trưng `product_featurer.compute_features`.

### 3. Chẩn đoán: NDCG thấp đến từ đâu (`data/2026-12-05/t2/diagnose.json`)

Lệnh: `python -m evaluation.diagnose --out evaluation/out` (không gọi API).

- **18/40 truy vấn không có ứng viên liên quan nào (nhãn ≥ 2) trong 50 ứng viên FAISS** → NDCG = 0 với mọi bộ xếp hạng. Đây là lỗi tầng lấy ứng viên, không phải tầng xếp hạng.
  - 8 câu là hàng catalogue không có hoặc ngoài 6 danh mục: bàn phím cơ, sạc dự phòng Anker, SSD, kính cường lực, tripod, loa bluetooth, bao da iPad, hub USB-C.
  - 10 câu đúng phạm vi nhưng FAISS lấy sai (chủ yếu câu tiếng Việt: "máy tính xách tay giá rẻ", "máy tính bảng học sinh", "laptop đồ họa mỏng nhẹ"…): CLIP đọc tiếng Việt kém (T12/A4) + bản trùng chiếm chỗ (T4).
- Trên 22 câu có ứng viên liên quan, NDCG@10 ≈ 0,80–0,84 (FAISS 0,837; CatBoost cũ 0,804): tầng xếp hạng làm khá tốt.
- **3/7 đặc trưng gần như không có dữ liệu**: seller_rating hằng số ở 40/40 câu, days_for_return 39/40, warranty 39/40 (khớp nghi ngờ của T20); free_delivery hằng số ở 21/40.
- Nhãn GPT ở các câu thất bại kiểm tra bằng mắt là đúng (ví dụ đồng hồ thông minh cho "máy tính xách tay giá rẻ" → 0). Độ tin cậy nhãn vẫn cần bộ 200 cặp người gán để đo.

### 4. Thí nghiệm: thêm đặc trưng khớp truy vấn (`data/2026-12-05/t2/experiment_features.json`)

4 đặc trưng mới (`evaluation/query_features.py`, dùng bộ hiểu câu `db-search/search_query.parse_query` cho cả câu tìm và tên sản phẩm): đúng loại, đúng hãng, tỷ lệ từ của câu có trong tên, giá trong ngân sách. Cùng 5 fold, cùng tham số:

| Bộ đặc trưng | NDCG@10 | Câu có ứng viên liên quan | p so với 7 hiện tại |
|---|---|---|---|
| 7 hiện tại | 0,511 ± 0,138 | 0,809 | — |
| **7 + 4 khớp truy vấn** | **0,568 ± 0,179** | **0,876** | **0,011** |
| 3 còn dữ liệu + 4 khớp truy vấn | 0,560 ± 0,192 | 0,866 | 0,063 |

Tốt hơn ở 5/5 fold. Lệnh: `python -m evaluation.experiment_features --out evaluation/out` (container ranking-system + scikit-learn, gắn `db-search` vào `/db-search`). **Chưa đưa vào service đang chạy**: cần sửa `ranker.py` để tính cùng đặc trưng lúc phục vụ, và vẫn chờ nhãn người trước khi thay mô hình.

Trần của tầng xếp hạng với bộ ứng viên hiện tại: 13 câu có nhãn cao nhất = 0 luôn cho NDCG = 0, nên trung bình tối đa ≈ 27/40. Muốn vượt qua phải sửa tầng lấy ứng viên (T4 xóa trùng, lấy ứng viên kết hợp FAISS + từ khóa + danh mục, mô hình văn bản đa ngôn ngữ T12).

### 5. Chi phí API thực tế

| | |
|---|---|
| Model | `gpt-5-2025-08-07` (OpenAI Responses API, reasoning effort medium, structured output) |
| Số lần gọi | 599 (mỗi (truy vấn, tên, giá) một lần; 2.000 cặp có 72,5 % bản trùng) |
| Token vào / ra (gồm 135.296 token suy luận) | 250.549 / 180.366 |
| Giá (OpenAI, truy cập 05/12/2026) | $1,25 / 1M token vào, $10 / 1M token ra |
| **Tổng** | **≈ $2,12** |
| Thời gian | 331 s (8 luồng) |

Nguồn giá: https://platform.openai.com/docs/models/gpt-5 và https://openai.com/index/introducing-gpt-5-for-developers/ (truy cập 05/12/2026). Lưu ý: OpenAI đánh dấu `gpt-5` là deprecated; nhãn đã lưu trong `labels.jsonl` nên chạy lại train/đánh giá không cần gọi lại API.

Phân bố nhãn (599 cặp): 0 = 284, 1 = 60, 2 = 162, 3 = 93.

## Bộ ứng viên

| Chỉ số | Giá trị |
|---|---|
| Sản phẩm khác nhau | 950 |
| Dòng không có giá | 0 |
| Tên khác nhau trung bình / 50 ứng viên | 13,75 |
| Tỷ lệ bản trùng tên | 72,5 % (lỗi T4) |
| Top-1 FAISS phổ biến nhất | "Đồng hồ thông minh KR 3…" — đứng đầu 7/40 truy vấn tiếng Việt không liên quan (T12/A4) |

File: `data/t2-candidate-pool-2026-12-05.json`.

## Còn thiếu để xong T2

1. **Bộ ~200 cặp người gán** (bắt buộc, không để AI điền). Tạo sau T4 vì 72,5 % ứng viên là bản trùng và id sẽ đổi khi xóa trùng. Nhãn GPT lưu theo (truy vấn, tên, giá) nên vẫn dùng lại được sau T4.
2. **Bộ truy vấn**: `evaluation/eval_queries.txt` toàn đồ gia dụng (ngoài phạm vi) nên không dùng. Muốn so sánh hoàn toàn công bằng cần bộ câu mới mà mô hình cũ chưa thấy — người dùng quyết định.
3. Sau khi có nhãn người: chạy lại `run_eval --human` (đo độ khớp GPT/người) và `train_ranker --human --save`; mô hình chỉ được thay khi người đã gán đủ và NDCG@10 mới ≥ cũ.

## Lệnh tái lập

```
# 1. Ứng viên (trong container ranking-system, có FAISS + Postgres)
python -m evaluation.export_candidates --queries query_list.txt --pool 50 --out evaluation/out/candidates.jsonl
# 2. Nhãn GPT-5 (trả phí; cần OPENAI_API_KEY). Đã có labels.jsonl thì bỏ qua --paid, không tốn tiền
python -m evaluation.run_eval --candidates evaluation/out/candidates.jsonl --out evaluation/out --paid --workers 8
# 3. Train + so sánh (container ranking-system + scikit-learn)
python -m evaluation.train_ranker --out evaluation/out --old models/catboost_ranker_model.txt --human evaluation/human_labels.csv
# Thống kê bộ ứng viên
python -m evaluation.pool_stats --candidates evaluation/out/candidates.jsonl
```
