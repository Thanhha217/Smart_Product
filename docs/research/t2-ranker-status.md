# T2 — Huấn luyện lại mô hình xếp hạng (05/12/2026)

**Trạng thái:** mô hình mới đã train và đo, **chưa thay mô hình đang chạy**. Thiếu bộ ~200 cặp do người gán để kiểm chứng nhãn GPT-5 (T2 bước 3). Mọi số dưới đây là **nhãn do GPT-5 gán, chưa có người kiểm chứng**.

## Kết quả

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

### 3. Chi phí API thực tế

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
