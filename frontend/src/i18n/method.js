// Static bilingual content of /method (CO2 method explained for visitors and the jury).
// Figures from docs/co2-method (worked examples, leave-one-family-out test, 28-product test).

export const METHOD = {
  vi: {
    title: "Phương pháp tính CO₂ của CarbonSense AI",
    intro:
      "Mỗi sản phẩm được gán lượng phát thải vòng đời (kg CO₂e cả vòng đời, theo phạm vi cradle-to-grave mô tả trong ISO 14067; không phải số được chứng nhận). Hệ thống luôn ưu tiên số thật của hãng, chỉ ước lượng khi không có, ghi rõ nguồn và điểm tin cậy nội bộ của mọi con số. AI chỉ dùng để tìm sản phẩm giống nhau, không tự đoán ra số. Không đủ căn cứ thì để trống.",
    chainTitle: "Chuỗi tính: bước nào ra số trước thì dừng",
    chain: [
      { key: "manufacturer", label: "1. Trùng đúng mẫu", sub: "tên chứa nguyên tên mẫu (≥ 3 từ)" },
      { key: "neighbor_average", label: "2. Trung bình mẫu giống", sub: "OpenCLIP, cosine ≥ 0,66" },
      { key: "fallback", label: "3. Dự phòng", sub: "theo điện · mức giữa của loại · theo giá" },
      { key: "none", label: "4. Để trống", sub: "không đoán" },
    ],
    methods: [
      {
        key: "manufacturer", name: "Đúng model", label: "manufacturer · 0,9",
        when: "Tên sản phẩm chứa nguyên tên một mẫu có báo cáo của hãng (EPD/PCF).",
        formula: "CO₂ = số hãng công bố",
        example: "MacBook Air 13\" M3 → 135 kg CO₂e (số của Apple).",
        accuracy: "Bằng số của hãng.",
      },
      {
        key: "neighbor_average", name: "Trung bình sản phẩm tương tự", label: "neighbor_average · 0,5",
        when: "Có ít nhất 1 mẫu giống với cosine ≥ 0,66 trong 568 mẫu tham chiếu (6 loại hàng) có số của hãng đã đối chiếu với tài liệu gốc.",
        formula: "CO₂ = trung bình CO₂ của ≤ 5 mẫu giống nhất (ưu tiên cùng loại, bỏ mẫu ngoài [trung vị ÷ 8; trung vị × 8])",
        example: "Dell Latitude 5450: (290 + 321 + 312 + 349 + 391) ÷ 5 = 332,6 kg.",
        accuracy: "Sai ~20%, Spearman 0,95 (16 sản phẩm thuộc loại đã có mẫu).",
      },
      {
        key: "lifecycle_formula", name: "Công thức điện năng vòng đời", label: "lifecycle_formula · 0,25–0,35",
        when: "Đồ điện gia dụng (máy lạnh, tủ lạnh, máy giặt, tivi, quạt, nồi cơm…).",
        formula: "CO₂ = sản xuất + năm × (kWh/năm × 0,6187 + rò rỉ ga) + thải bỏ",
        example:
          "Máy lạnh Daikin Inverter 1,5 HP, nhãn 820 kWh/năm: 450 + 10 × 820 × 0,6187 + 121,5 + 141,5 ≈ 5.786 kg (≈ 6.297 kg nếu dùng 0,681 của nghiên cứu ĐH Bách khoa).",
        accuracy: "Chưa đủ số thật để kiểm định; tivi 75\" ra 1.972 kg, Samsung công bố 982–2.388 kg.",
      },
      {
        key: "category_model", name: "Mô hình danh mục", label: "category_model · 0,35",
        when: "Đồ điện tử thuộc loại có ≥ 4 mẫu.",
        formula: "CO₂ = trung vị loại (hoặc của hãng nếu ≥ 3 mẫu) × (inch ÷ inch chuẩn)^b; màn hình b = 0,81 (23,8\"), laptop b = 0,53 (14\")",
        example: "Màn hình Samsung 27\": 491,5 × (27 ÷ 23,8)^0,81 = 544 kg. Laptop Acer 15,6\": 255 × (15,6 ÷ 14)^0,53 = 270 kg.",
        accuracy: "Sai trung vị 20,9% khi chạy lại trong repo (màn hình 13,8%, điện thoại 13,7%, laptop 22,6%).",
      },
      {
        key: "eeio_price", name: "Giá × hệ số US EPA", label: "eeio_price · 0,15",
        when: "Loại không có công thức và không có mẫu (quần áo, sách, mỹ phẩm…).",
        formula: "CO₂ = giá ÷ 25.900 × (292,655 ÷ 336,940) × hệ số ngành",
        example: "Áo thun 199.000 đ → 7,68 USD → 6,67 USD (2022) × 0,12 = 0,8 kg.",
        accuracy: "Rất thô, chỉ gồm sản xuất và vận chuyển; là cách cuối cùng.",
      },
    ],
    useTitle: "Dùng con số: điểm xanh và xếp hạng",
    greenScore: "Điểm xanh = 5 × ln(U ÷ CO₂) ÷ ln(U ÷ L), giới hạn 0–5 (L, U: khoảng hợp lý của loại; theo Kalisvaart 2025).",
    rrf: "Điểm xếp hạng = 1 ÷ (60 + hạng nhu cầu) + 0,2 × 1 ÷ (60 + hạng CO₂). Nhu cầu là chính, CO₂ phá thế hòa; sản phẩm chưa có số nhận hạng CO₂ ở giữa (theo Vestrum 2026).",
    rrfNote: "Chỉ dùng thứ tự, không dùng số kg: con số sai một ít thì kết quả vẫn đúng nếu thứ tự đúng.",
    resultsTitle: "Kết quả thử nghiệm",
    resultsHead: ["Thử nghiệm", "Cách làm", "Kết quả chính"],
    results: [
      ["28 sản phẩm có số thật", "16 thuộc loại đã có mẫu, 12 thuộc loại chưa có", "Loại đã có mẫu: sai 20–22%, không lệch quá 2 lần, Spearman 0,95. Bỏ ngưỡng 0,66: 9/12 sản phẩm loại mới lệch quá 2 lần"],
      ["Che từng dòng máy (568 mẫu đã đối chiếu, 6 loại hàng, 12/12/2026)", "Đoán mỗi sản phẩm từ các mẫu còn lại, bỏ cả dòng máy", "Mức giữa của loại: sai 20,7% (chỉ lấy trung vị: 19,4%)"],
      ["Che từng dòng máy (kho cũ 1.450 mẫu, gồm số chưa đối chiếu)", "Như trên", "Mức giữa của loại: sai 20,9% (chỉ lấy trung vị: 24,1%)"],
      ["So với AI đoán số (Qwen)", "Cùng bộ thử", "AI sai TB 77,2 kg; trung bình mẫu giống 68,0 kg. AI đoán chuột ~76 kg, thật < 5 kg"],
      ["10.000 sản phẩm", "1.450 mẫu + 8.550 sản phẩm Amazon", "7.406 có số (74%); để trống 2.594"],
    ],
    limitsTitle: "Giới hạn",
    limits: [
      "Các cách tính không cùng phạm vi: số của hãng dùng lưới điện nước ngoài, cách theo giá không tính điện lúc dùng → chỉ nên so trong cùng loại; nguồn số luôn hiện cạnh con số.",
      "Tên tiếng Việt cho kết quả kém hơn tên tiếng Anh (OpenCLIP học chủ yếu bằng tiếng Anh).",
      "Công thức đồ gia dụng chưa đủ số thật để kiểm định; tham số vẫn là giả định.",
      "Tỷ lệ theo giai đoạn (khi hãng không tách) và tuyến vận chuyển là giả định minh họa.",
    ],
    gridNote: "Lưới điện Việt Nam: 0,6187 kg CO₂/kWh (năm 2024, Công văn 11232/BNNMT-BĐKH ngày 30/09/2026 của Bộ Nông nghiệp và Môi trường; năm 2023: 0,6592). Nghiên cứu của ĐH Bách khoa Hà Nội (Vietnam News, 4/2025) cho 0,681, chỉ dùng để thử độ nhạy.",
  },
  en: {
    title: "How CarbonSense AI computes CO₂",
    intro:
      "Every product gets a lifecycle footprint (kg CO₂e over the whole life, the cradle-to-grave scope described in ISO 14067; not a certified footprint). The system always prefers the manufacturer's own figure, estimates only when there is none, and labels the source and an internal confidence score of every number. AI only finds similar products; it never invents a number. Without enough evidence the value stays empty.",
    chainTitle: "Calculation chain: the first step that yields a number wins",
    chain: [
      { key: "manufacturer", label: "1. Exact model", sub: "name contains a reference name (≥ 3 words)" },
      { key: "neighbor_average", label: "2. Similar products", sub: "OpenCLIP, cosine ≥ 0.66" },
      { key: "fallback", label: "3. Fallback", sub: "electricity · category model · price" },
      { key: "none", label: "4. Leave empty", sub: "no guessing" },
    ],
    methods: [
      {
        key: "manufacturer", name: "Exact model", label: "manufacturer · 0.9",
        when: "The product name contains the name of a model with a manufacturer report (EPD/PCF).",
        formula: "CO₂ = manufacturer figure",
        example: "MacBook Air 13\" M3 → 135 kg CO₂e (Apple's figure).",
        accuracy: "Same as the manufacturer's figure.",
      },
      {
        key: "neighbor_average", name: "Average of similar products", label: "neighbor_average · 0.5",
        when: "At least one of the 568 reference products (six categories) checked against the manufacturer document has cosine ≥ 0.66.",
        formula: "CO₂ = mean of ≤ 5 most similar references (same category first, outside [median ÷ 8; median × 8] removed)",
        example: "Dell Latitude 5450: (290 + 321 + 312 + 349 + 391) ÷ 5 = 332.6 kg.",
        accuracy: "~20% error, Spearman 0.95 (16 products in covered categories).",
      },
      {
        key: "lifecycle_formula", name: "Electricity lifecycle formula", label: "lifecycle_formula · 0.25–0.35",
        when: "Home appliances (air conditioners, fridges, washing machines, TVs, fans, rice cookers…).",
        formula: "CO₂ = manufacturing + years × (kWh/year × 0.6187 + refrigerant leakage) + end of life",
        example: "Daikin Inverter 1.5 HP AC, label 820 kWh/year: 450 + 10 × 820 × 0.6187 + 121.5 + 141.5 ≈ 5,786 kg (≈ 6,297 kg with the 0.681 study figure).",
        accuracy: "Not yet validated; a 75\" TV gives 1,972 kg vs Samsung's 982–2,388 kg.",
      },
      {
        key: "category_model", name: "Category model", label: "category_model · 0.35",
        when: "Electronics in a category with ≥ 4 references.",
        formula: "CO₂ = category (or brand, if ≥ 3 refs) median × (inch ÷ ref inch)^b; monitors b = 0.81 (23.8\"), laptops b = 0.53 (14\")",
        example: "Samsung 27\" monitor: 491.5 × (27 ÷ 23.8)^0.81 = 544 kg. Acer 15.6\" laptop: 255 × (15.6 ÷ 14)^0.53 = 270 kg.",
        accuracy: "Median error 20.9% in the in-repo re-run (monitors 13.8%, phones 13.7%, laptops 22.6%).",
      },
      {
        key: "eeio_price", name: "Price × US EPA factor", label: "eeio_price · 0.15",
        when: "No formula and no references (clothing, books, cosmetics…).",
        formula: "CO₂ = price ÷ 25,900 × (292.655 ÷ 336.940) × industry factor",
        example: "T-shirt 199,000 ₫ → 7.68 USD → 6.67 USD (2022) × 0.12 = 0.8 kg.",
        accuracy: "Very rough, production and delivery only; last resort.",
      },
    ],
    useTitle: "Using the number: green score and ranking",
    greenScore: "Green score = 5 × ln(U ÷ CO₂) ÷ ln(U ÷ L), clamped to 0–5 (L, U: plausible range of the category; Kalisvaart 2025).",
    rrf: "Ranking score = 1 ÷ (60 + relevance rank) + 0.2 × 1 ÷ (60 + CO₂ rank). Relevance dominates, CO₂ breaks ties; products without a number get the middle CO₂ rank (Vestrum 2026).",
    rrfNote: "Only the order is used, not the kg: a slightly wrong number still gives the right ranking if the order is right.",
    resultsTitle: "Experimental results",
    resultsHead: ["Experiment", "Setup", "Main result"],
    results: [
      ["28 products with real figures", "16 in covered categories, 12 in new ones", "Covered: 20–22% error, none off by > 2×, Spearman 0.95. Without the 0.66 gate 9/12 new-category products are off by > 2×"],
      ["Leave one product family out (568 checked refs, six categories, 12/12/2026)", "Predict each product from the others, whole family removed", "Category model: 20.7% error (plain median: 19.4%)"],
      ["Leave one product family out (earlier 1,450 refs, incl. unchecked figures)", "Same", "Category model: 20.9% error (plain median: 24.1%)"],
      ["Versus an LLM guessing (Qwen)", "Same test set", "LLM mean error 77.2 kg vs 68.0 kg for the neighbour average; it guessed ~76 kg for a mouse (< 5 kg real)"],
      ["10,000 products", "1,450 refs + 8,550 Amazon products", "7,406 with a number (74%); 2,594 left empty"],
    ],
    limitsTitle: "Limitations",
    limits: [
      "Sources differ in scope: manufacturer figures use foreign grids, the price method excludes use-phase electricity → compare within a category; the source is shown next to every number.",
      "Vietnamese names score worse than English names (OpenCLIP is trained mostly on English).",
      "The appliance formula is not yet validated against enough real figures; its parameters are assumptions.",
      "Stage shares (when the manufacturer gives no split) and transport routes are illustrative assumptions.",
    ],
    gridNote: "Vietnamese grid: 0.6187 kg CO₂/kWh (2024, Official Letter 11232/BNNMT-BĐKH of 30/09/2026, Ministry of Agriculture and Environment; 2023: 0.6592). A Hanoi University of Science and Technology study (Vietnam News, 04/2025) gives 0.681, used only as a sensitivity check.",
  },
};

// Two-level page: plain answers first, then the technical sections (collapsed).
// RESULT_SOURCE marks each results row: "repo" = re-run by scripts/research/eval_co2_methods.py,
// "doc" = reported in docs/co2-method and not re-run here.
export const RESULT_SOURCE = ["doc", "repo", "doc", "doc"];
// Methods with no product in the current (electronics) catalogue.
export const NOT_IN_CATALOGUE = ["lifecycle_formula", "eeio_price"];

export const METHOD_EXTRA = {
  en: {
    basicTitle: "The essentials",
    basics: [
      ["What does the number mean?", "Kilograms of CO₂-equivalent for one unit of the product over its whole life: materials and production, transport, use and end of life. A price-based estimate covers production and delivery only, and its badge says so."],
      ["Where does it come from?", "Each product shows one of three sources: a figure published by the manufacturer for this exact model; the average of the most similar products that have a manufacturer figure; or the typical level of the category, adjusted for brand and screen size. When none applies, no number is shown."],
      ["How accurate is an estimate?", "In a test re-run in this repository (568 manufacturer figures checked against the report, six categories, each product family left out in turn) the category estimate was off by 20.7 % at the median. Inside a category it ranks two products in the right order only about 52 % of the time, so it is used to break ties, not to decide between close products."],
      ["What is the confidence percentage?", "An internal score fixed by the method (0.9 for a manufacturer figure, 0.5 for the similar-products average, 0.35 for the category level). It says how much evidence there is; it is not a measured accuracy."],
      ["What is the green score?", "A 0–5 score inside the category: 5 means at the low-CO₂ end of the category’s plausible range, 0 at the high end."],
      ["Does the AI make up numbers?", "No. AI is used to find similar products (OpenCLIP image-and-text similarity) and to word the explanations. The text is written with placeholders that are filled from the database; a sentence containing any other number is removed."],
      ["Is this certified to a standard?", "No. It follows the cradle-to-grave scope described in ISO 14067, but it is not a certified product footprint."],
    ],
    techTitle: "Technical details",
    techLead: "Formulas, tests and limits, for readers who want to check the figures.",
    confidenceNote: "The number after each method name is its internal confidence score, not an accuracy.",
    exampleNote: "Worked examples come from the method document; they illustrate the formula and are not live catalogue products.",
    notUsed: "Not used in the current catalogue (electronics only).",
    sourceCol: "Where the result comes from",
    fromRepo: "Re-run in this repository",
    fromDoc: "From the method document, not re-run here",
  },
  vi: {
    basicTitle: "Những điều cần biết",
    basics: [
      ["Con số nghĩa là gì?", "Số kg CO₂ tương đương cho một sản phẩm trên cả vòng đời: vật liệu và sản xuất, vận chuyển, sử dụng và thải bỏ. Ước tính theo giá bán chỉ gồm sản xuất và giao hàng, và nhãn của nó ghi rõ điều đó."],
      ["Số lấy từ đâu?", "Mỗi sản phẩm hiện một trong ba nguồn: số hãng công bố cho đúng mẫu đó; trung bình của các sản phẩm giống nhất có số của hãng; hoặc mức điển hình của loại, điều chỉnh theo hãng và kích thước màn hình. Không có nguồn nào phù hợp thì không hiện số."],
      ["Ước tính chính xác đến đâu?", "Trong phép thử chạy lại trong repo này (568 số của hãng đã đối chiếu với báo cáo, 6 loại hàng, lần lượt bỏ ra từng dòng máy), ước tính theo loại sai 20,7 % ở trung vị. Trong cùng một loại, nó chỉ xếp đúng thứ tự hai sản phẩm khoảng 52 % số lần, nên chỉ dùng để phá thế hòa, không dùng để phân định hai sản phẩm gần nhau."],
      ["Phần trăm tin cậy là gì?", "Một điểm nội bộ do phương pháp đặt sẵn (0,9 cho số của hãng, 0,5 cho trung bình mẫu giống, 0,35 cho mức của loại). Nó cho biết có bao nhiêu căn cứ; đây không phải độ chính xác đo được."],
      ["Điểm xanh là gì?", "Điểm 0–5 trong danh mục: 5 là đầu CO₂ thấp của khoảng hợp lý của danh mục, 0 là đầu cao."],
      ["AI có bịa số không?", "Không. AI dùng để tìm sản phẩm giống nhau (độ giống ảnh-chữ OpenCLIP) và để viết lời giải thích. Câu chữ được viết bằng chỗ trống, điền số từ cơ sở dữ liệu; câu nào chứa số khác sẽ bị bỏ."],
      ["Có chứng nhận theo chuẩn không?", "Không. Cách tính theo phạm vi cradle-to-grave mô tả trong ISO 14067, nhưng không phải dấu chân carbon sản phẩm được chứng nhận."],
    ],
    techTitle: "Chi tiết kỹ thuật",
    techLead: "Công thức và giới hạn, cho ai muốn kiểm tra lại con số.",
    confidenceNote: "Số sau tên mỗi phương pháp là điểm tin cậy nội bộ, không phải độ chính xác.",
    exampleNote: "Ví dụ tính lấy từ tài liệu phương pháp; chỉ để minh họa công thức, không phải sản phẩm đang bán.",
    notUsed: "Chưa dùng trong danh mục hiện tại (chỉ có đồ điện tử).",
    sourceCol: "Nguồn của kết quả",
    fromRepo: "Đã chạy lại trong repo",
    fromDoc: "Theo tài liệu phương pháp, chưa chạy lại ở đây",
  },
};
