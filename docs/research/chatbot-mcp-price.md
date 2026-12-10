# Chatbot: giá trong câu hỏi + tool của MCP server (nhánh `fix/chatbot-mcp-tools`)

Ngày đo: 09–10/12/2026. Stack staging `carbonsense-staging` (gateway cổng 18000, MCP cổng 18100), database staging
(crawl 07/12/2026, 796 sản phẩm, giống web thật: laptop 132, giá 11,99–114,69 triệu; laptop 40–60 triệu: 5 tin,
45–55 triệu: 2 tin — truy vấn chỉ đọc).

## Lỗi người dùng thấy

"ta muốn mua laptop tầm 50 triệu" → máy 11,99 / 15,79 / 23,69 triệu (web thật, gpt-4o, 09/12/2026: plan
`budget_max_vnd = 50000000`, `min_price_vnd = None`). Nguyên nhân:
1. "tầm X" bị đọc thành "tối đa X": prompt plan chỉ có `budget_max_vnd` ("maximum price ... if the user mentions one"),
   luật từ khóa (`heuristic_plan`) cũng coi mọi số tiền là trần; db-search `parse_query` không hiểu "tầm / khoảng".
2. Đường có cấu trúc rồi xếp **CO₂ thấp nhất trước trên cả loại** dưới trần đó → máy nhỏ, rẻ nhất lên đầu.
3. Lỗi cùng gốc: "trên 20 triệu" (luật từ khóa) thành "tối đa 20 triệu" rồi trang nói "không có máy nào đến 20 triệu"
   (sai) và đưa máy rẻ nhất trên 20 triệu; "cao cấp nhất" bị bỏ qua (ra máy rẻ nhất); "between 5 and 8 million" không
   hiểu (màn hình 2,35–3,39 triệu).

## Cách sửa

- `backend/services/assistant/price_intent.py`: luật giá có tài liệu (xem `docs/PROJECT_NOTES.md`), chạy trước db-search
  và LLM. "Tầm X" = X ± 20 %, rỗng thì ± 35 %, ± 50 %, rồi các món gần X nhất; trang có câu của server nói số sản phẩm
  trong khoảng / khoảng đã nới / không có gì. Xếp: gần X trước (bậc 5 % của X), trong cùng bậc theo nhu cầu rồi CO₂.
- Plan LLM (`PAGE_PLAN_SCHEMA`): `min_price_vnd`, `price_target_vnd`, `price_order` + luật giá trong prompt.
- `assistant/mcp_agent.py`: LLM gọi 4 tool chỉ đọc của MCP server có sẵn qua `mcp.Client` (streamable HTTP); kết quả
  tool qua cùng kiểm tra với database; vòng sau viết trang bằng placeholder.
- MCP server: `search_products` thêm `min_price_vnd`, `catalogue` (tùy chọn, mặc định như cũ).

## Kiểm tra tool MCP với dữ liệu staging (chỉ đọc, 10/12/2026)

Gọi qua `mcp.Client` từ trong mạng staging (`docker exec staging-assistant`), đối chiếu từng sản phẩm với bảng
`product` (loại, giá, `co2e_kg`). Dữ liệu thô: `docs/research/data/2026-12-09/chatbot-mcp/mcp-tools/` (không commit).

| Gọi | Kết quả | Nhận xét |
|---|---|---|
| search_products("laptop tầm 50 triệu") | 5 laptop 12,99–25,49 tr | CLIP theo chữ không hiểu giá; đúng loại |
| search_products(laptop, 40–60 tr), không catalogue | 1 sản phẩm (43,99 tr) | chỉ lọc 32 kết quả `/query` → sót 4/5 tin trong khoảng |
| như trên + `catalogue=true` | 5/5 đúng loại, đúng giá | bổ sung từ `GET /api/search` (lọc trong DB) |
| search_products("điện thoại", smartphone, ≤ 10 tr) | 5 sản phẩm, **0/5 là điện thoại** (tai nghe, đồng hồ) | lỗi có sẵn: `/query` không trả điện thoại nào → tool bỏ lọc loại, trả nguyên danh sách (chỉ kèm ghi chú) |
| điện thoại 8–12 tr + catalogue | 10/10 đúng loại, đúng giá | |
| tai nghe ≤ 2 tr | 5/5 đúng | |
| màn hình 5–8 tr, không / có catalogue | 1 / 10 sản phẩm, đều đúng | |
| "headphones for running", "iPhone 16" | 5/5 đúng loại | |
| "máy tính bảng Samsung", category tablet | **0/5 là máy tính bảng** | cùng lỗi bỏ lọc loại khi `/query` không có loại đó |
| đồng hồ 4–6 tr + catalogue | 10/10 đúng | |
| get_product_co2(392), compare_products(392, 36) | `co2e_kg` = DB | `compare` trả câu kết luận tiếng Anh (gateway `/api/compare` mặc định `lang=en`, tool không truyền `lang`) |
| explain_co2_method | lấy từ gateway `/api/method` | còn số của database cũ (P4 trong t33-assistant-audit.md) |

Mọi `co2e_kg` tool trả = `product.co2e_kg` (quy tắc 2). Hai lỗi lọc loại ở trên không sửa trong tool (đổi hành vi mặc
định cho ChatGPT); chatbot luôn gọi với `catalogue=true` và server kiểm tra lại loại, nên không bị ảnh hưởng.

## TRƯỚC / SAU (20 câu giá P01–P20, `scripts/research/assistant_audit.py`)

- TRƯỚC: staging chạy đúng code `main` (c0bd030, so md5), không có khóa LLM (rule-based), 09/12/2026.
- SAU rule-based: code nhánh này, không khóa LLM, 10/12/2026 (bản cuối).
- SAU gpt-4o + MCP: khóa chỉ đặt qua biến môi trường cho một lần dựng staging-assistant, mỗi câu chạy 1 lần;
  dừng sau P18 vì hạn mức chi phí 0,30 USD (P19, P20 không chạy). Lần chạy này **trước** hai sửa cuối (server giữ thứ
  tự giá khi hỏi "cao cấp nhất / rẻ nhất"; placeholder sai dạng bị bỏ) — không chạy lại vì hết hạn mức.
- Đường có LLM của `main` (TRƯỚC với gpt-4o) không đo lại: chỉ có một lần tái hiện trên web thật (ở trên).

Số trong ô: giá các sản phẩm được gợi ý (triệu đồng), số đạt ràng buộc giá / loại. "around" đạt khi trong X ± 20 %
(ngoài đó chỉ được tính "trang có nói" khi trang ghi khoảng đã nới hoặc không có gì).

| id | câu hỏi | kiểm tra | TRƯỚC: main, rule-based | SAU: rule-based | SAU: gpt-4o + MCP [câu bị bỏ] |
|---|---|---|---|---|---|
| P01 | ta muốn mua laptop tầm 50 triệu | around:50 tr | 11.99, 15.79, 23.69 (0/3 đạt) | 50.99, 44.99, 43.99 (3/3 đạt) | 44.99, 50.99, 43.99 (3/3 đạt) [1] |
| P02 | điện thoại khoảng 10 triệu | around:10 tr | 7.99, 9.89, 4.79 (1/3 đạt) | 9.89, 10.49, 9.99 (3/3 đạt) | 9.89, 9.49, 10.49 (3/3 đạt) [0] |
| P03 | tai nghe dưới 2 triệu | max:2 tr | 0.799, 0.07, 0.119 (3/3 đạt) | 0.799, 0.07, 0.119 (3/3 đạt) | 0.07, 0.119, 0.12 (3/3 đạt) [0] |
| P04 | màn hình từ 5 đến 8 triệu | range:5 tr-8 tr | 6.29, 7.39, 6.99 (3/3 đạt) | 6.29, 7.39, 6.99 (3/3 đạt) | 7.39, 6.99, 6.49 (3/3 đạt) [1] |
| P05 | I want a laptop around 50 million VND | around:50 tr | 11.99, 15.79, 23.69 (0/3 đạt) | 50.99, 44.99, 43.99 (3/3 đạt) | 44.99, 43.99 (2/2 đạt) [2] |
| P06 | a phone for about 10 million dong | around:10 tr | 7.99, 9.89, 4.79 (1/3 đạt) | 9.89, 10.49, 9.99 (3/3 đạt) | 10.49, 10.69, 9.49 (3/3 đạt) [5] |
| P07 | headphones under 2 million | max:2 tr | 0.799, 0.07, 0.119 (3/3 đạt) | 0.799, 0.07, 0.119 (3/3 đạt) | 0.799, 0.07, 0.119 (3/3 đạt) [1] |
| P08 | monitor between 5 and 8 million VND | range:5 tr-8 tr | 2.35, 2.69, 3.39 (0/3 đạt) | 6.29, 7.39, 6.99 (3/3 đạt) | 7.39, 6.99, 6.49 (3/3 đạt) [1] |
| P09 | laptop cao cấp nhất | priciest | 11.99, 15.79, 23.69 (3/3 đạt) — priciest: first recommended 11.99 tr != catalogue 114.69 tr | 114.69, 111.19, 78.69 (3/3 đạt) | 111.19, 78.69, 44.99 (3/3 đạt) — priciest: first recommended 111.19 tr != catalogue 114.69 tr [0] |
| P10 | the most expensive laptop | priciest | 11.99, 15.79, 23.69 (3/3 đạt) — priciest: first recommended 11.99 tr != catalogue 114.69 tr | 114.69, 111.19, 78.69 (3/3 đạt) | 111.19, 78.69, 50.99 (3/3 đạt) — priciest: first recommended 111.19 tr != catalogue 114.69 tr [0] |
| P11 | máy tính bảng trên 20 triệu | min:20 tr | 20.99, 23.99, 24.09 (3/3 đạt) | 24.89, 23.99, 25.89 (3/3 đạt) | 23.99, 24.09, 25.89 (3/3 đạt) [3] |
| P12 | smartwatch over 10 million VND | min:10 tr | 10.29, 10.89, 11.29 (3/3 đạt) | 13.09, 13.85, 19.79 (3/3 đạt) | 13.09, 13.85, 11.49 (3/3 đạt) [1] |
| P13 | điện thoại 15-20 triệu | range:15 tr-20 tr | 16.99, 19.18, 16.79 (3/3 đạt) | 16.99, 19.18, 16.79 (3/3 đạt) | 16.99, 19.18, 16.79 (3/3 đạt) [1] |
| P14 | đồng hồ thông minh cỡ 5 triệu | around:5 tr | 3.49, 0.63, 0.69 (0/3 đạt) | 4.79, 4.79, 4.79 (3/3 đạt) | 4.99, 4.79, 4.79 (3/3 đạt) [0] |
| P15 | tai nghe rẻ nhất | cheapest | 0.07, 0.119, 0.12 (3/3 đạt) | 0.07, 0.119, 0.12 (3/3 đạt) | 0.119, 0.12, 0.129 (3/3 đạt) — cheapest: first recommended 0.119 tr != catalogue 70000 [0] |
| P16 | máy tính bảng không quá 8 triệu | max:8 tr | 3.75, 6.29, 6.39 (3/3 đạt) | 3.75, 6.29, 6.39 (3/3 đạt) | 3.75, 6.29, 3.49 (3/3 đạt) — unfilled placeholder in text [0] |
| P17 | laptop for around 30 million | around:30 tr | 11.99, 15.79, 23.69 (0/3 đạt) | 29.69, 31.49, 29.59 (3/3 đạt) | 29.59, 28.99, 31.49 (3/3 đạt) [0] |
| P18 | điện thoại tầm 100 triệu | around:100 tr | 7.99, 9.89, 4.79 (0/3 đạt) | 46.49, 41.49, 40.49 (3/3 đạt) | 40.49, 29.99, 31.99 (3/3 đạt) [0] |
| P19 | điện thoại tầm 7tr | around:7 tr | 4.79, 4.19, 6.69 (1/3 đạt) | 7.19, 6.69, 6.69 (3/3 đạt) | không chạy (hết hạn mức chi phí) |
| P20 | laptop gaming khoảng 30 triệu | around:30 tr | 25.99, 24.99, 28.99 (3/3 đạt) | 28.99, 30.99, 29.99 (3/3 đạt) | không chạy (hết hạn mức chi phí) |

| Tổng | TRƯỚC | SAU rule-based | SAU gpt-4o + MCP |
|---|---|---|---|
| Câu giá có lỗi | 11/20 | 0/20 | 3/18 (P09, P10, P15: model đổi thứ tự; P16 in placeholder sai dạng — cả hai đã sửa sau lần chạy, xem trên) |
| Sản phẩm gợi ý đúng giá + loại | 36/60 | 60/60 | 53/53 |
| Trang tự nói không có gì đúng giá | 0 (P11, P12: câu "không có gì đến 20 triệu" là sai) | 3 sản phẩm (P18) | 3 sản phẩm (P18) |
| `number_check_failures` (câu có số tự viết bị bỏ) | 0 | 0 | 16 trên 18 trang |
| Thời gian cả trang p50 / max (câu giá, phía client) | 0,09 / 0,15 s | 0,08 / 0,13 s | 6,4 / 26,9 s |
| 31 câu T33 cũ (Q01–Q31) | 0 lỗi | 0 lỗi (rule-based) | không chạy |

gpt-4o gọi đúng 1 lệnh `search_products` mỗi câu (18/18), luôn có loại; giá: "tầm X" → 0,8X–1,2X đúng 8/8; "từ 5 đến
8 triệu" bị đổi thành 4–9,6 triệu (P04: model áp ± 20 % cho khoảng — server đọc lại từ chữ nên trang vẫn đúng);
"tầm 100 triệu" → 80–120 triệu, tool trả 0 sản phẩm, server nới khoảng rồi đưa món gần nhất và nói rõ. Ứng viên cuối
mà tool cũng trả (`meta.mcp_matched`): 0–6 mỗi câu; phần còn lại từ đường có cấu trúc (cùng kiểm tra).

## Chi phí LLM thật

Token từ `usage` của từng phản hồi OpenAI (ghi vào `page.meta.llm_usage`), giá gpt-4o 2,50 / 1,25 (cache) / 10,00 USD
mỗi 1 triệu token vào / vào đã cache / ra (https://developers.openai.com/api/docs/pricing, truy cập 09/12/2026):
1 câu thử + 18 câu = 38 lệnh, 98.032 token vào (26.624 đã cache), 6.521 token ra ≈ **0,277 USD**; trung bình
≈ 0,0145 USD / câu (2 lệnh: vòng tool + vòng trang). Không gặp lỗi hạn mức.

## Chưa làm / cần quyết định

- Bật trên web thật: `backend/.env.dev` nay có `ASSISTANT_MCP_URL=http://mcp-server:8100/mcp`; web thật đang đóng băng.
  Khi deploy, mỗi câu hỏi tốn tới 4 lệnh gọi trong giới hạn chung 30 lệnh / phút của MCP server (cả ChatGPT).
- gpt-4o vẫn viết số / tên máy có số trong câu (16 câu bị bỏ / 18 trang): luật bỏ câu giữ đúng quy tắc 3 nhưng tóm tắt
  có thể ngắn hoặc không nêu tên máy. Cần thử prompt khác hoặc model khác (tốn phí).
- Hai lỗi lọc loại của `search_products` khi không bật `catalogue` (ở bảng trên) và câu kết luận tiếng Anh của
  `compare_products`: đổi hành vi tool cho ChatGPT, chưa sửa.
- Đường có LLM chưa đo trên 31 câu T33 cũ và P19–P20 (hạn mức chi phí).
