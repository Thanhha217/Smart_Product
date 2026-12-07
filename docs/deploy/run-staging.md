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

## Chưa có

- Airflow (cào định kỳ): scheduler đang lỗi, chưa đưa vào staging. Lần cào đầu chạy tay bằng service `crawler`.
- Ảnh sản phẩm tải về và `images.faiss` (T6), thông số kỹ thuật (T7).
- Chuyển web thật sang staging: chỉ sau khi giám khảo chấm xong (xem CLAUDE.md, mục FREEZE).
