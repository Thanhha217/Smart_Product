# Stack staging — chạy song song với web thật (07/12/2026)

File: `docker-compose.staging.yml`. Dùng để cào dữ liệu mới (T5) và xem thử bản mới **trong lúc web thật đang đóng băng** (giám khảo chấm). Không có gì trong stack này đụng tới web thật:

| | Web thật (`docker-compose.dev.yml`) | Staging |
|---|---|---|
| Thư mục trên máy GPU | `~/smart/Smart_Product` (không `git pull` khi đóng băng) | `~/smart_latest` (`git pull` thoải mái) |
| Project compose | theo tên thư mục | `carbonsense-staging` |
| Tên container | `smartproductfinder-*`, `smart-product-finder-database` | `staging-*` |
| Image | `backend-etl-worker`, `frontend`, … | `carbonsense-staging-*` |
| Mạng / volume | mặc định của project | `carbonsense-staging-net`, `staging-pg`, `staging-kafka`, `staging-faiss` |
| Cổng mở ra ngoài | 5173, 8000/8800, 8100, … | **15173** (web), **18000** (API), **18100** (MCP) |
| Ollama (GPU) | có | **không** (`CO2E_USE_LLM=0`, `RANKING_LLM_EXPLANATIONS=0`) |
| Giới hạn RAM/CPU | không | mọi service |

Bên trong mạng staging, các service còn trả lời theo tên container của web thật (vd. `smart-product-finder-database`), nhờ vậy `backend/.env.dev` dùng nguyên; các tên đó chỉ có nghĩa trong mạng staging.
`scripts/tests/test_staging_compose.py` (27 test) kiểm tra các điều trên: không trùng cổng (kể cả 8000 của Viral, 8800 của gateway thật), tên container, image, volume; không Ollama; có giới hạn RAM.

## Dựng trên máy GPU

```bash
cd ~/smart_latest
git pull --ff-only
docker ps --format '{{.Names}}'                     # ghi lại danh sách container thật trước khi làm
ss -ltn | grep -E ':(15173|18000|18100)\b' || echo "cổng trống"
df -h ~                                             # cần ~15–20 GB

# Truy cập từ máy khác qua Tailscale: trình duyệt gọi API ở địa chỉ này (gắn vào bản build web)
export STAGING_PUBLIC_API_URL=http://<ip-tailscale-máy-gpu>:18000
export STAGING_PUBLIC_WEB_URL=http://<ip-tailscale-máy-gpu>:15173
docker compose -f docker-compose.staging.yml up -d --build
docker compose -f docker-compose.staging.yml ps
docker logs --tail 20 staging-etl-worker            # phải thấy "Seeded 1450 carbon reference products" và 5 dòng "Connected to Topic"
docker ps --format '{{.Names}}'                     # container thật vẫn y như trước
```

Cổng khác (nếu 15173/18000/18100 bận): `STAGING_WEB_PORT`, `STAGING_API_PORT`, `STAGING_MCP_PORT` (nhớ đổi cả `STAGING_PUBLIC_API_URL`).

## Cào dữ liệu (T5) — không cần Airflow

```bash
# thử nhanh: 5 sản phẩm mỗi sàn
CRAWL_ARGS="-s CLOSESPIDER_ITEMCOUNT=5" docker compose -f docker-compose.staging.yml --profile crawl run --rm --build crawler

# cào thật, giờ thấp điểm (đêm), từng sàn một; robots.txt và độ trễ của từng sàn vẫn giữ (TGDĐ 5 s/trang)
docker compose -f docker-compose.staging.yml --profile crawl run --rm crawler
# hoặc chọn sàn: SPIDERS="fpt_shop cellphone_s" docker compose ... run --rm crawler

# cào có giới hạn, chia đều 6 loại: tối đa N sản phẩm khác nhau mỗi loại, mỗi sàn
# (5 sàn × 6 loại × 30 = tối đa 900; sàn không bán loại nào thì ít hơn). Trang trùng URL chỉ gửi một lần;
# đủ cả 6 loại thì sàn đó dừng sớm (finish=category_cap trong file tóm tắt).
CRAWL_ARGS="-s MAX_ITEMS_PER_CATEGORY=30" docker compose -f docker-compose.staging.yml --profile crawl run --rm crawler
cat airflow/scrapers/logs/*_summary.txt             # mỗi sàn: số item, lý do kết thúc, thời gian
```

Crawler chạy các spider lần lượt, gửi vào Kafka staging; etl-worker staging tính CO₂ và ghi vào database staging + FAISS staging. Log từng sàn ở `airflow/scrapers/logs/` (không commit).

Đo kết quả (chỉ đọc):
```bash
docker exec staging-database psql -U postgres -d smart_product_finder -c \
  "select pl.name, c.slug, count(*), count(p.final_price) có_giá, count(p.co2e_kg) có_co2, max(to_timestamp(p.scraped_at)) cào_lúc
   from product p join platform pl on pl.id=p.platform_id join category c on c.id=p.category_id group by 1,2 order by 1,2;"
```

## Tắt / xoá staging

```bash
docker compose -f docker-compose.staging.yml stop          # tạm dừng, giữ dữ liệu
docker compose -f docker-compose.staging.yml down          # xoá container staging, giữ volume (chỉ project carbonsense-staging)
```
`down` ở đây chỉ tác động project `carbonsense-staging`; **không bao giờ** chạy `down` với `docker-compose.dev.yml` trên máy GPU.

## Chạy thử trên laptop (07/12/2026)

`up -d --build` → 10 container `staging-*`, chỉ mở 15173/18000/18100; etl-worker nạp 1.450 mẫu CO₂, tạo sẵn `ux_product_url_platform` + `ux_image_product_url`. Crawler thử (`CLOSESPIDER_ITEMCOUNT=5`, đủ 5 sàn):

| Sàn | Kết quả | Nguyên nhân |
|---|---|---|
| CellphoneS | 15 tin gửi vào Kafka → etl-worker đọc hết 15 (lag 0) → **8 sản phẩm** (7 tin là cùng URL xuất hiện ở nhiều từ khóa tìm → cập nhật dòng cũ, không thêm dòng); 8/8 có giá và CO₂; 6/8 có điểm đánh giá, 2 chưa có → NULL | chạy đúng |
| FPT Shop | 0 | **IP laptop bị FPT chặn** (HTTP 403 cả trang chủ, API và trang sản phẩm, kể cả gọi thẳng không qua Docker) |
| TGDĐ, ĐMX | 0 | **IP laptop bị chặn/bóp** (bắt tay SSL hết giờ 20 s, kể cả robots.txt, gọi thẳng không qua Docker) |
| Phong Vũ | chưa chạy | dừng sớm để giữ ổ đĩa laptop |

Hai sàn bị chặn là do IP của laptop sau 2 ngày thử (06–07/12), không phải lỗi code: hôm 06/12 cùng code cào được cả hai. Máy GPU có IP khác — chạy thử 5 sản phẩm/sàn ở đó trước khi cào thật.
Web staging (`localhost:15173`) trả 200; `/api/search` cho "iphone", "tai nghe", "laptop" trả đúng sản phẩm vừa cào (sản phẩm chưa có đánh giá: rating rỗng, không phải 0).

Lỗi tìm ra khi chạy thử và đã sửa: database mới chưa có extension `unaccent`; db-search tạo nó lúc khởi động nhưng khởi động trước khi Postgres nhận kết nối → `/api/search` lỗi 500. Sửa: các service dùng database chờ Postgres `healthy`; db-search thử lại 10 lần. (Web thật không gặp vì database cũ đã có extension.)

## Chạy thử trên máy GPU (07/12/2026) và các lỗi đã sửa

Cào thử 5 sản phẩm/sàn: cả 5 sàn đều cào được (FPT 15, CellphoneS 15, ĐMX 21, TGDĐ 21, Phong Vũ 7 tin). Kafka nhận 79 tin, nhưng database chỉ có 72 sản phẩm: 7 tin CellphoneS bị mất. Bốn lỗi, sửa ở nhánh `fix/etl-fresh-stack`:

| # | Lỗi | Sửa |
|---|---|---|
| 1 | Năm consumer dùng chung group `etl-worker-group`, mỗi cái nghe một topic. Kafka mới tinh chưa có topic, nên mỗi topic crawler tạo ra lại kéo cả group rebalance; group không ổn định cho tới khi restart etl-worker | etl-worker tạo trước các topic còn thiếu (`ensure_topics`); mỗi topic có group riêng `etl-worker-<topic>`; chờ Kafka (tối đa `KAFKA_BROKER_WAIT_S`=300 s) thay vì chết vì `NoBrokersAvailable` |
| 2 | Hai luồng cùng tạo category `smartphones` trên database trống → `UniqueViolation ix_category_slug`, tin thứ hai bị bỏ | `get_or_create` có khóa trong tiến trình; nếu vẫn trùng (tiến trình khác) thì rollback và dùng dòng đã có |
| 3 | clip-provider tải lại model OpenCLIP (~600 MB, ~35 phút) mỗi lần dựng; tin tới trong lúc đó gọi CLIP lỗi → bị bỏ qua và mất (offset đã commit) | model lưu trong volume `staging-clip-cache` (`HF_HOME`); clip-provider nạp model ngay khi khởi động, chỉ tải một lần dù nhiều request tới cùng lúc; etl-worker **chờ** CLIP (lỗi kết nối, 502/503/504) tối đa `CLIP_WAIT_S`=3600 s, tin nằm yên trong Kafka |
| 4 | Spider gửi giá dạng chuỗi `"0"`, parser so với số `0.0` nên không nhận ra "không có giá"; thử với Postgres thật: sản phẩm vào database với giá **0** (không phải NULL) | `price_or_none`: chuỗi/số → float; 0, âm, rỗng, chữ → không có giá. Cả hai giá đều trống → không lưu, log `Skipped (no price on the shop page): <url>` |

Về 7 tin CellphoneS: cả 7 đều có giá `"0"`. Lỗi 4 không làm mất tin (nó lưu với giá 0), nên tin bị mất là do lỗi 2 (2 tin) và gần như chắc chắn do lỗi 3 (CLIP chưa sẵn sàng). Xác nhận bằng log:
`docker logs staging-etl-worker 2>&1 | grep -E "skipped|UniqueViolation" | head`.
Sau bản sửa, 7 tin này sẽ bị bỏ **có chủ đích** (sàn không ghi giá) và có dòng log riêng.

Cập nhật staging sau khi merge (dữ liệu giữ nguyên; group Kafka mới đọc lại tin còn trong Kafka, mỗi URL chỉ cập nhật dòng cũ nên không sinh trùng):
```bash
cd ~/smart_latest && git pull --ff-only
docker compose -f docker-compose.staging.yml up -d --no-deps --build clip-provider etl-worker
docker logs --tail 30 staging-etl-worker   # 5 dòng "Connected to Topic ... (group etl-worker-...)"
```
Lần dựng này còn tải model một lần nữa (volume mới), các lần sau thì không.

### Lần chạy thứ hai (07/12/2026, 07:37–08:16 UTC): mỗi tin bị xử lý hai lần

Sau bản sửa trên, `grep -c "Skipped (no price"` ra **14** thay vì 7: vẫn đúng 7 URL, mỗi URL hai lần (database không trùng: 72 dòng, 72 `product_url`). Container không restart; log Kafka ghi `explicit LeaveGroup` ở cả 5 group.

| # | Lỗi | Sửa (nhánh `fix/etl-slow-message-rebalance`) |
|---|---|---|
| 5 | kafka-python lấy tối đa `max_poll_records`=500 tin mỗi lần `poll()` và chỉ poll lại khi xử lý xong cả lô. Quá `max_poll_interval_ms`=300 s mà chưa poll lại thì consumer **tự rời group**, offset chưa commit, vào lại group thì xử lý lại cả lô. Lần này một tin chờ clip-provider tải model 38 phút (request không có timeout, bị treo chứ không retry) | `max_poll_records`=1 (`KAFKA_MAX_POLL_RECORDS`); `max_poll_interval_ms` = `CLIP_WAIT_S` + 900 s (`KAFKA_MAX_POLL_INTERVAL_MS`); mỗi consumer **chờ clip-provider báo `model_loaded`** trước lần poll đầu (lúc đó chưa vào group nên không bị tính giờ); mọi request tới CLIP có timeout `CLIP_REQUEST_TIMEOUT_S`=300 s, hết giờ thì retry như lỗi kết nối |

Tái hiện trên Kafka staging thật, thời gian thu nhỏ (interval 10 s thay 300 s; script `backend/services/etl-worker/tools/poll_interval_repro.py`, chạy 07/12/2026 08:26 UTC, 6 tin mỗi kịch bản, topic tạm đã xóa):

```
old-defaults   max_poll_records=500 max_poll_interval_ms=10000  per_message= 4.0s  processed=10 distinct=6 repeated_offsets=[0, 1, 2, 3]
one-per-poll   max_poll_records=1   max_poll_interval_ms=10000  per_message= 4.0s  processed= 6 distinct=6 repeated_offsets=[]
long-wait-old  max_poll_records=500 max_poll_interval_ms=10000  per_message=10.0s  processed= 8 distinct=6 repeated_offsets=[0, 1]
long-wait-new  max_poll_records=1   max_poll_interval_ms=15000  per_message=10.0s  processed= 6 distinct=6 repeated_offsets=[]
```
Chạy lại: `docker run --rm --network carbonsense-staging-net -v "$PWD/backend/services/etl-worker:/src:ro" -w /src --entrypoint python carbonsense-staging-etl-worker -m tools.poll_interval_repro --bootstrap kafka:9092`

## Phụ kiện và máy đọc sách lọt vào 6 loại (lần cào 07/12/2026)

Xem lại database staging (bản dump `2026-12-07_staging_after_t5.dump`): 7 sản phẩm không thuộc 6 loại.

| id | Sàn | Nằm trong | Tên |
|---|---|---|---|
| 78 | FPT Shop | smartwatches | Dây đeo đo nhịp tim Garmin HRM-600 Size XS-S |
| 243 | CellphoneS | laptops | Dán màn hình laptop Kasr |
| 248 | CellphoneS | laptops | RAM Laptop Transcend DDR5 4800MHz 32GB |
| 633, 637, 638, 647 | Thế Giới Di Động | uncategorized | Máy đọc sách Boox / Kindle (danh sách máy tính bảng của TGDĐ có cả máy đọc sách) |

Crawler đã sửa (nhánh `fix/cellphones-accessories`, `scrapers/base/accessory.py`): CellphoneS bỏ sản phẩm thuộc danh mục `phu-kien...`, tên bắt đầu bằng từ phụ kiện, hoặc trang có breadcrumb "Phụ kiện"; FPT bỏ thêm theo tên; TGDĐ/ĐMX bỏ thẻ `data-cate` "Máy đọc sách"/"Phụ kiện" và tên phụ kiện.

Xóa 7 dòng cũ khỏi staging (đã chạy thử trên bản sao của dump: 789 → 782 sản phẩm, 1.089 → 1.079 ảnh):
```bash
cd ~/smart_latest && git pull --ff-only
docker compose -f docker-compose.staging.yml up -d --no-deps --build etl-worker
D=$(date +%F)
docker exec staging-database pg_dump -U postgres -Fc smart_product_finder > data/backups/${D}_staging_before_drop.dump
ls -la data/backups/${D}_staging_before_drop.dump                      # phải > 0
docker cp data/backups/${D}_staging_before_drop.dump staging-etl-worker:/tmp/
docker exec -e BACKUP_DIR=/tmp staging-etl-worker python -m tools.drop_products --ids 78 243 248 633 637 638 647
docker exec -e BACKUP_DIR=/tmp staging-etl-worker python -m tools.drop_products --ids 78 243 248 633 637 638 647   --apply --backup-confirmed ${D}_staging_before_drop.dump
docker exec staging-etl-worker python -m tools.backfill --keep-co2    # dựng lại products.faiss không có 7 sản phẩm
```
`images.faiss` không được dựng lại ở bước này (vector ảnh của 7 sản phẩm còn lại nhưng không trỏ tới sản phẩm nào); T6 dựng lại chỉ mục ảnh.

## Cào lại để lấy thông số kỹ thuật (T7, sau khi merge `feature/product-specs`)

```bash
cd ~/smart_latest && git pull --ff-only
docker compose -f docker-compose.staging.yml up -d --no-deps --build etl-worker    # tạo bảng product_spec
docker exec staging-database psql -U postgres -d smart_product_finder -c "\d product_spec"
CRAWL_ARGS="-s MAX_ITEMS_PER_CATEGORY=30" nohup docker compose -f docker-compose.staging.yml   --profile crawl run --rm --build crawler > ~/crawl_specs_$(date +%F).out 2>&1 &
```
Cùng URL thì cập nhật dòng cũ và thêm thông số; sàn có thể đổi thứ tự danh sách nên vài sản phẩm mới có thể vào thêm. Đo sau khi etl-worker xử lý hết:
```bash
docker exec staging-database psql -U postgres -d smart_product_finder -c   "select pl.name san, c.slug loai, count(distinct p.id) sp, count(distinct s.product_id) co_thong_so, count(s.id) so_dong,
          count(distinct s.product_id) filter (where s.spec_key ~* '(khối|trọng) lượng') co_khoi_luong,
          count(distinct s.product_id) filter (where s.spec_key ~* 'sản xuất tại|xuất xứ') co_xuat_xu
   from product p join platform pl on pl.id=p.platform_id join category c on c.id=p.category_id
   left join product_spec s on s.product_id=p.id group by rollup(1,2) order by 1,2;"
```

## Chưa có

- Airflow (cào định kỳ): scheduler đang lỗi, chưa đưa vào staging. Lần cào đầu chạy tay bằng service `crawler`.
- Ảnh sản phẩm tải về và `images.faiss` (T6), thông số kỹ thuật (T7).
- Chuyển web thật sang staging: chỉ sau khi giám khảo chấm xong (xem CLAUDE.md, mục FREEZE).
