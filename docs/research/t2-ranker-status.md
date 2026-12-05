# T2 — Huấn luyện lại mô hình xếp hạng: trạng thái (05/12/2026)

T2 **chưa xong**. Code đã sẵn sàng; còn chặn bởi 3 việc cần người quyết định hoặc cần làm trước (xem cuối file).

## Đã làm

| Bước | Trạng thái | File |
|---|---|---|
| 1. Ứng viên FAISS thật (pool 50, chỉ `final_price > 0`) | Đã chạy | `evaluation/export_candidates.py` |
| 2. Giám khảo LLM gán nhãn 0–3 | Code sẵn, **chưa chạy** (trả phí) | `evaluation/llm_judge.py`, `evaluation/run_eval.py --paid` |
| 3. Bộ ~200 cặp cho người gán | Script sẵn, **chưa tạo file** (xem lý do) | `evaluation/sample_human_pairs.py` |
| 4. Train GroupKFold 5 fold theo truy vấn | Code sẵn, chờ nhãn | `evaluation/train_ranker.py` |
| 5. Chỉ thay mô hình khi NDCG@10 mới ≥ cũ và người đã gán đủ bộ kiểm tra | Code sẵn | `evaluation/gate.py` |
| `dataset_creator.py` | Đánh dấu deprecated (cảnh báo khi chạy); xóa hẳn chờ Q3 | |

Thay đổi chính:
- `run_eval.py` không gọi API trả phí nếu thiếu cờ `--paid`; khi thiếu thì báo số cặp chưa có nhãn trong cache.
- `llm_judge.py` ghi số token của từng lần gọi; `results.json` có mục `api_usage` để tính chi phí thật.
- `train_ranker.py` chấm cả mô hình đang chạy trên cùng fold; `train_cv.json` có `old_model`, `human_labels`, `replace_running_model`, `decision`.

## Số đo bộ ứng viên hiện tại

Lệnh (05/12/2026, database Docker local, FAISS hiện có):

```
# trong container ranking-system
python -m evaluation.export_candidates --queries query_list.txt --pool 50 --out evaluation/out/candidates.jsonl
# trên máy
python -m evaluation.pool_stats --candidates evaluation/out/candidates.jsonl \
    --json docs/research/data/t2-candidate-pool-2026-12-05.json
```

| Chỉ số | Giá trị |
|---|---|
| Truy vấn | 40 (`query_list.txt`) |
| Cặp (truy vấn, sản phẩm) | 2.000 |
| Sản phẩm khác nhau | 950 |
| Dòng không có giá | 0 |
| Tên khác nhau trung bình / 50 ứng viên | 13,75 |
| Tỷ lệ bản trùng tên | 72,5 % |
| Top-1 FAISS phổ biến nhất | "Đồng hồ thông minh KR 3…" — đứng đầu 7/40 truy vấn, kể cả "máy tính xách tay giá rẻ", "laptop đồ họa mỏng nhẹ" |

Chi tiết từng truy vấn: `docs/research/data/t2-candidate-pool-2026-12-05.json`.

## Vì sao dừng

1. **Bộ ứng viên chưa dùng được để gán nhãn.** 72,5 % là bản trùng (lỗi T4), nên người gán sẽ chấm lặp cùng một sản phẩm. Sau T4 (xóa trùng + dựng lại FAISS) phần lớn id sẽ đổi, nhãn gán bây giờ sẽ phí. → Tạo file 200 cặp **sau T4**. Truy vấn tiếng Việt bị kéo về một chiếc đồng hồ là vấn đề tên tiếng Việt với CLIP (T12/A4).
2. **Giám khảo LLM tốn tiền API**: cần người dùng đồng ý và chọn nhà cung cấp (code hiện dùng Anthropic `claude-opus-5-5`; `.env` có cả khóa OpenAI).
3. **Bộ truy vấn:** `evaluation/eval_queries.txt` (40 câu) toàn là đồ gia dụng, ngoài phạm vi 6 danh mục → không dùng. Đang dùng `query_list.txt` (40 câu đồ điện tử), nhưng đây chính là bộ câu đã train mô hình cũ, nên so sánh cũ/mới sẽ nghiêng về mô hình cũ. Nếu muốn so công bằng cần một bộ câu mới mà mô hình cũ chưa thấy — người dùng quyết định.

## Chạy tiếp khi đủ điều kiện

```
python -m evaluation.sample_human_pairs              # sau T4; người điền cột label 0-3
python -m evaluation.run_eval --human evaluation/human_labels.csv --paid
python -m evaluation.train_ranker --human evaluation/human_labels.csv --save models/catboost_ranker_model.txt
```
