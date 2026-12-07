# T4 trên máy GPU — các lệnh theo thứ tự

> **⛔ CHƯA ĐƯỢC CHẠY (07/12/2026):** web trên máy GPU đang được giám khảo chấm — không `git pull`, không rebuild/restart, không đổi database đang phục vụ web. Chỉ chạy runbook này **sau khi nhóm gỡ lệnh đóng băng**. Trong lúc chờ, dữ liệu mới (T5) đi vào một stack riêng có database sạch (unique index có sẵn từ đầu), nên không cần T4.

Chạy trong Git Bash (hoặc WSL) ở `~/smart/Smart_Product`, **sau khi PR `fix/db-dedupe` đã merge vào main**.
Máy dùng chung với Viral prediction: không đụng cổng 8000, không `docker compose down`, không `prune`, chỉ thao tác từng service của Smart_Product.

Thời gian: ~15 phút (dựng lại FAISS ~7 phút cho ~7.400 sản phẩm). Web vẫn chạy trong lúc làm; khoảng 10 phút etl-worker dừng (không nhận sản phẩm cào mới — hiện không có crawl nào chạy).

## 0. Chuẩn bị

```bash
cd ~/smart/Smart_Product
export MSYS_NO_PATHCONV=1                     # Git Bash: không đổi /tmp/... thành đường dẫn Windows
docker ps --format '{{.Names}}\t{{.Status}}'  # chỉ thao tác trên các container smartproductfinder-* / smart-product-finder-database
git status --short                            # phải sạch (hoặc chỉ có file máy riêng đã exclude)
git pull --ff-only origin main
git log --oneline -3                          # phải thấy "Docs: T4 database cleanup report ..."

# Lệnh compose đang dùng trên máy này — thêm các file -f bạn vẫn dùng (override / tunnel) nếu có
DC="docker compose -f docker-compose.dev.yml"
DB=smart-product-finder-database
D=$(date +%F)
OUT=docs/research/data/$D/t4-gpu
mkdir -p "$OUT" data/backups
df -h .                                       # cần trống > 1 GB
```

## 1. Sao lưu (luật 12) — database và chỉ mục FAISS

```bash
docker exec $DB sh -c "pg_dump -U postgres -Fc smart_product_finder > /tmp/before_t4.dump"
docker cp $DB:/tmp/before_t4.dump data/backups/${D}_before_t4.dump
docker exec $DB rm /tmp/before_t4.dump
ls -la data/backups/${D}_before_t4.dump       # phải vài MB trở lên, không phải 0
docker exec -i $DB pg_restore --list < data/backups/${D}_before_t4.dump | grep -c "TABLE DATA"   # > 0: bản dump đọc được

FAISS_VOL=$(docker volume ls -q | grep -i faiss | head -1); echo "$FAISS_VOL"
docker run --rm -v "$FAISS_VOL":/f -v "$PWD/data/backups":/b alpine \
  sh -c "cp /f/products.faiss /b/${D}_products.faiss && cp /f/images.faiss /b/${D}_images.faiss"
ls -la data/backups/${D}_*.faiss
```

## 2. Số TRƯỚC (chỉ đọc)

```bash
NET=$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' $DB); echo "$NET"
docker run -d --name t4-run --network "$NET" --memory 1g -v "$PWD:/repo" -w /repo/backend/services/etl-worker \
  --env-file backend/.env.dev -e BACKUP_DIR=/repo/data/backups -e PYTHONIOENCODING=utf-8 \
  python:3.12-slim sleep infinity
docker exec t4-run pip install -q sqlalchemy "psycopg[binary]"

docker exec t4-run python -m tools.clean_db --out /repo/$OUT/before.json | head -20
docker exec smartproductfinder-backend-etl-worker python -c \
  "import faiss; print('FAISS vectors:', faiss.read_index('/opt/faiss_index/products.faiss').ntotal)" | tee "$OUT/faiss_before.txt"
```

Nếu `POSTGRES_URL` trên máy này không nằm trong `backend/.env.dev` (vd. dùng `backend/.env`), đổi `--env-file` cho đúng file mà compose đang dùng.

## 3. Kiểm tra các id đang dùng trong demo có bị gộp không

```bash
docker exec t4-run python -c "
from sqlalchemy import create_engine; import os
from tools.clean_db import duplicate_map
e = create_engine(os.environ['POSTGRES_URL'].strip().strip('\"\''))
with e.connect() as c: m = duplicate_map(c)
print('rows to drop:', len(m))
for i in (55051, 3247): print(i, '-> giữ nguyên' if i not in m else f'-> bị gộp vào {m[i]}')
" | tee "$OUT/demo_ids.txt"
```

Nếu 55051 hoặc 3247 "bị gộp": link demo cũ (`/story/55051`, `/product/3247`) sẽ không mở được — dừng ở đây và báo lại, đừng chạy bước 4.

## 4. Dọn database

```bash
$DC build backend-etl-worker                  # image mới (loader không thêm trùng); chưa khởi động lại
$DC stop backend-etl-worker                   # để worker không ghi đè FAISS bằng chỉ mục cũ trong RAM

docker exec t4-run python -m tools.clean_db --apply \
  --backup-confirmed ${D}_before_t4.dump --out /repo/$OUT/after.json | tail -40
```

Script tự từ chối nếu không thấy `data/backups/${D}_before_t4.dump`. Mọi thay đổi trong một transaction: lỗi giữa chừng thì database y nguyên.

## 5. Dựng lại FAISS, bật lại etl-worker và ranking

```bash
$DC run --rm --no-deps backend-etl-worker python -m tools.backfill --keep-co2 2>&1 | tee "$OUT/backfill.log" | tail -3
# dòng cuối phải là "Done: N vectors ...; CO2 for N/N"

$DC up -d --no-deps backend-etl-worker
docker logs --tail 20 smartproductfinder-backend-etl-worker   # không được có "Unique index not created"
$DC up -d --no-deps --build ranking-system                    # bỏ sản phẩm giá NULL; RANKER_MODE vẫn "faiss"

docker exec smartproductfinder-backend-etl-worker python -c \
  "import faiss; print('FAISS vectors:', faiss.read_index('/opt/faiss_index/products.faiss').ntotal)" | tee "$OUT/faiss_after.txt"
docker exec t4-run python -m tools.clean_db --out /repo/$OUT/after_check.json | head -12
```

## 6. Kiểm tra web

```bash
python scripts/demo/smoke_e2e.py --gateway http://localhost:8800 | tee "$OUT/smoke.txt" | tail -5   # 8800, KHÔNG phải 8000 (cổng của Viral)
```

Mở web, tìm thử "laptop dưới 20 triệu" và "tai nghe bluetooth": không còn một sản phẩm hiện nhiều lần.

## 7. Dọn và gửi kết quả

```bash
docker rm -f t4-run
git status --short                            # chỉ có thư mục $OUT mới; KHÔNG commit ở thư mục deploy
```

Gửi lại các file trong `docs/research/data/<ngày>/t4-gpu/` (before.json, after.json, after_check.json, faiss_before/after.txt, demo_ids.txt, backfill.log tail, smoke.txt) để commit từ máy laptop. Bản sao lưu `data/backups/<ngày>_*` để nguyên trên máy GPU, không commit.

## Hoàn tác (chỉ khi có sự cố)

```bash
$DC stop backend-etl-worker
docker cp data/backups/${D}_before_t4.dump $DB:/tmp/restore.dump
docker exec $DB sh -c "psql -U postgres -d smart_product_finder -c 'DROP INDEX IF EXISTS ux_product_url_platform; DROP INDEX IF EXISTS ux_image_product_url;' \
  && pg_restore -U postgres -d smart_product_finder --clean --if-exists --no-owner /tmp/restore.dump"
docker run --rm -v "$FAISS_VOL":/f -v "$PWD/data/backups":/b alpine \
  sh -c "cp /b/${D}_products.faiss /f/products.faiss && cp /b/${D}_images.faiss /f/images.faiss"
$DC up -d --no-deps backend-etl-worker
```

Lưu ý: image etl-worker mới vẫn chạy đúng trên database chưa dọn (chỉ in cảnh báo không tạo được unique index).
