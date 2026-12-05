# Thí nghiệm: lấy ứng viên kiểu hybrid (FAISS + từ khóa/danh mục) — 05/12/2026

**Kết luận:** lấy ứng viên kết hợp FAISS (ngữ nghĩa) với tìm kiếm từ khóa/danh mục của db-search, rồi xếp lại bằng CatBoost có thêm đặc trưng khớp truy vấn, nâng NDCG@10 từ **0,539 (hệ thống đang chạy) lên 0,772** (kiểm định hoán vị cặp, p = 0,0035). Số câu không có sản phẩm đúng nào trong 50 ứng viên giảm từ **10/39 xuống 1/39**. Đây là thí nghiệm ngoại tuyến, **chưa đưa vào web**.

Nhãn do GPT-5 gán (`gpt-5-2025-08-07`), **chưa có người kiểm chứng** (bộ 200 cặp người gán chờ sau T4).

## Bối cảnh

- Hệ thống hiện tại lấy ứng viên **chỉ bằng ngữ nghĩa**: câu tìm → vector CLIP → FAISS top-50 (`ranking_system/ranker.py`). Khớp từ khóa (`_build_name_boosts`) chỉ xếp lại trong 50 ứng viên đó, không kéo thêm sản phẩm.
- Vector sản phẩm = CLIP(tên + mô tả) (`etl-worker/data/process/data_transformer.py`). CLIP đọc tiếng Việt kém và giới hạn ~77 token → nhiều câu tiếng Việt bị kéo về cùng vài sản phẩm "trung tính" (ví dụ "Đồng hồ thông minh KR 3" đứng đầu cho "máy tính xách tay giá rẻ").
- db-search (`/search`, trang Find products) đã hiểu câu theo danh mục/hãng/ngân sách (vi/en/fr), nhưng không được dùng trong khâu xếp hạng.

## Cách làm

Bộ câu: `ranking_system/evaluation/queries_6cat.txt` — 39 câu thuộc 6 danh mục (31 câu từ `query_list.txt` sau khi bỏ 9 câu tìm hàng catalogue không bán, + 8 câu mới viết trước khi xem kết quả).

1. **FAISS:** top-50 theo cosine CLIP, giá > 0 (như hệ thống hiện tại).
2. **Từ khóa/danh mục:** db-search `/search?q=…&has_price=true`, thứ tự relevance, top-50. Nếu không ra kết quả (23/39 câu), tìm lại chỉ với danh mục/hãng/ngân sách hiểu được từ câu.
3. **Hybrid:** gộp hai danh sách bằng RRF (k = 60), lấy top-50.
4. GPT-5 gán nhãn 0–3 cho mọi ứng viên mới (mỗi (câu, tên, giá) một lần).
5. CatBoost (YetiRank, seed 42) xếp lại trong từng bộ ứng viên, GroupKFold 5 fold theo câu.
6. **So sánh công bằng giữa các bộ ứng viên khác nhau:** NDCG@10 của mọi hệ thống dùng chung một "xếp hạng lý tưởng" cho mỗi câu = mọi sản phẩm đã chấm của câu đó ở cả hai bộ. Bản trùng tính một lần. CI 95 % bootstrap; p-value: kiểm định hoán vị cặp theo câu.

## Kết quả (39 câu, `data/2026-12-05/hybrid/compare.json`)

| Hệ thống | NDCG@10 | CI 95 % | P@10 | Câu có SP đúng trong top-10 |
|---|---|---|---|---|
| **Đang chạy** (FAISS + CatBoost cũ + CO₂ RRF) | **0,539** | 0,423–0,648 | 0,582 | 72 % |
| FAISS thuần | 0,545 | 0,438–0,658 | 0,610 | 74 % |
| FAISS + CatBoost mới (7 + 4 đặc trưng khớp truy vấn) | 0,567 | 0,461–0,678 | 0,610 | 74 % |
| Chỉ từ khóa (db-search) | 0,631 | 0,522–0,738 | 0,613 | 90 % |
| Hybrid (chưa xếp lại) | 0,726 | 0,652–0,792 | 0,769 | 97 % |
| Hybrid + CatBoost mới (7 đặc trưng) | 0,680 | 0,599–0,755 | 0,782 | 95 % |
| **Hybrid + CatBoost mới (7 + 4 đặc trưng khớp truy vấn)** | **0,772** | **0,699–0,842** | **0,823** | **97 %** |
| Hybrid + CatBoost mới (3 còn dữ liệu + 4 khớp truy vấn) | 0,769 | 0,696–0,838 | 0,818 | 97 % |

So với hệ thống đang chạy (kiểm định hoán vị cặp, 39 câu):

| | p | Hơn / thua / bằng (số câu) |
|---|---|---|
| Hybrid (chưa xếp lại) | 0,0103 | 21 / 15 / 3 |
| Hybrid + CatBoost (7 + 4) | 0,0035 | 22 / 14 / 3 |
| Hybrid + CatBoost (3 + 4) | 0,0033 | 22 / 14 / 3 |

Câu không có sản phẩm đúng nào trong 50 ứng viên: FAISS **10/39** → hybrid **1/39** (còn lại: "laptop màn hình oled").

### Nơi hybrid thắng và thua (Hybrid + CatBoost 7+4 so với đang chạy)

| Thắng nhiều nhất | NDCG@10 | Thua nhiều nhất | NDCG@10 |
|---|---|---|---|
| máy tính xách tay giá rẻ | 0,00 → 1,00 | 4k monitor for macbook | 0,87 → 0,26 |
| máy tính bảng cũ thanh lý | 0,00 → 1,00 | premium flagship smartphone | 0,96 → 0,35 |
| refurbished ipad | 0,00 → 1,00 | nubia gaming phone | 0,86 → 0,38 |
| máy tính bảng học sinh | 0,00 → 0,96 | laptop màn hình oled | 0,73 → 0,36 |
| laptop đồ họa mỏng nhẹ | 0,00 → 0,90 | macbook air m3 16gb | 0,95 → 0,71 |
| samsung galaxy tab s9 | 0,16 → 1,00 | tai nghe bluetooth nhét tai dưới 1 triệu | 0,67 → 0,44 |

Câu thua chủ yếu là câu mô tả (thường tiếng Anh) mà tìm từ khóa phải lùi về "chỉ danh mục/hãng" và đổ vào sản phẩm chung chung: "4k monitor for macbook" bị hiểu là danh mục laptop (từ "macbook"); "nubia" không có trong danh sách hãng. Hướng sửa (chưa làm, cần bộ câu kiểm tra riêng để tránh khớp quá mức với bộ này): giảm trọng số danh sách từ khóa khi phải lùi, bổ sung hãng thiếu, xử lý câu có cả hai danh mục.

## Chi phí API (GPT-5, giá $1,25 / 1M token vào, $10 / 1M token ra, truy cập 05/12/2026)

| Đợt | Lần gọi | Token vào / ra | Chi phí |
|---|---|---|---|
| Ứng viên hybrid mới | 619 | 300.553 / 243.509 | $2,81 |

Tổng chi phí GPT-5 cho T2 + thí nghiệm đến nay: $2,12 (bộ câu cũ) + $0,61 (8 câu mới) + $2,81 (hybrid) ≈ **$5,54**.

Nguồn giá: https://platform.openai.com/docs/models/gpt-5, https://openai.com/index/introducing-gpt-5-for-developers/.

## Giới hạn

- Nhãn từ một mô hình (GPT-5), chưa kiểm chứng bằng người; 39 câu là mẫu nhỏ (CI rộng).
- Bộ ứng viên hiện vẫn chứa bản trùng (T4); số đo dùng mỗi (câu, tên, giá) một lần.
- Database là bản Docker local (dump cũ), không phải database đang chạy trên máy GPU.

## Lệnh tái lập

```
# trong container ranking-system (cần db-search, clip-provider, database đang chạy)
python -m evaluation.export_candidates --queries evaluation/queries_6cat.txt --pool 50 --out evaluation/out6/candidates.jsonl
python -m evaluation.export_hybrid     --queries evaluation/queries_6cat.txt --pool 50 --out evaluation/outh/candidates.jsonl
# trên máy (nhãn đã có trong labels.jsonl thì không tốn tiền; thiếu thì thêm --paid)
python -m evaluation.run_eval --candidates evaluation/outh/candidates.jsonl --out evaluation/outh --judge-only
# container ranking-system + scikit-learn, gắn db-search vào /db-search
python -m evaluation.experiment_features --out evaluation/out6_39 --dump-top evaluation/out6_39/cv_top.json --tag faiss+
python -m evaluation.experiment_features --out evaluation/outh    --dump-top evaluation/outh/cv_top.json    --tag hybrid+
# so sánh
python -m evaluation.compare_retrieval --faiss evaluation/out6_39 --hybrid evaluation/outh \
    --cv evaluation/out6_39/cv_top.json --cv evaluation/outh/cv_top.json
```
