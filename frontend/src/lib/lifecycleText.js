// What each lifecycle stage is, why it emits, and what a shopper can actually do about it.
// Shared by the product page (LifecycleJourney) and the CO₂ world, so the same stage is never
// explained two different ways.
import { tri } from "../i18n/LanguageContext";

export const STAGE_KEYS = ["materials_production", "transport", "use", "end_of_life"];
export const STAGE_COLOR = {
  materials_production: "#2E7D4F", transport: "#3B8FD9", use: "#E0A526", end_of_life: "#8B5CF6",
};
export const STAGE_ICON = {
  materials_production: "pc_component", transport: "e_bike", use: "smart_plug", end_of_life: "recycle",
};

/** @param route the lifecycle route, for the origin country and the mode of transport */
export function stageText(key, lang, route = null) {
  const L3 = tri(lang);
  const origin = route ? (lang === "vi" ? route.origin_vi : route.origin_en) : null;
  const byAir = route?.mode === "air";
  const all = {
    materials_production: {
      name: L3("Nguyên liệu & sản xuất", "Materials & manufacturing"),
      what: L3("Khai thác kim loại, làm chip, màn hình, pin rồi lắp ráp thành máy.",
               "Mining metals, making the chips, screen and battery, then assembling the device."),
      why: L3("Làm chip và màn hình cần nhiệt độ rất cao và phòng sạch, nên tốn rất nhiều điện.",
              "Chips and screens need very high temperatures and clean rooms, which take a lot of electricity."),
      todo: L3("Dùng máy lâu hơn, hoặc mua hàng tân trang: phần này chỉ thải một lần.",
               "Keep the device longer, or buy refurbished: this part is emitted only once."),
    },
    transport: {
      name: L3("Vận chuyển", "Transport"),
      what: origin
        ? L3(`Chở từ ${origin} về Việt Nam, rồi bằng xe tải tới cửa hàng.`,
             `Shipped from ${origin} to Vietnam, then by truck to the shop.`)
        : L3("Chở từ nơi sản xuất về Việt Nam rồi tới cửa hàng.",
             "Shipped from where it was made to Vietnam and on to the shop."),
      why: byAir
        ? L3("Đi máy bay thải gấp nhiều lần tàu biển cho cùng quãng đường.",
             "Air freight emits many times more than sea freight over the same distance.")
        : L3("Tàu biển chở rất nhiều hàng một chuyến nên phần này thường nhỏ.",
             "A ship carries a huge load in one trip, so this part is usually small."),
      todo: L3("Gom đơn, tránh giao hỏa tốc và đổi trả nhiều lần.",
               "Group your orders and avoid express delivery and repeated returns."),
    },
    use: {
      name: L3("Sử dụng", "Use"),
      what: L3("Toàn bộ điện máy tiêu thụ trong những năm bạn dùng nó.",
               "All the electricity the device uses over the years you keep it."),
      why: L3("Lưới điện Việt Nam còn nhiều nhiệt điện than, nên mỗi kWh đều kèm CO₂.",
              "Vietnam's grid still leans on coal, so every kWh carries CO₂."),
      todo: L3("Bật chế độ tiết kiệm điện, giảm độ sáng, rút sạc khi đầy.",
               "Turn on power saving, lower the brightness, unplug the charger when full."),
    },
    end_of_life: {
      name: L3("Thải bỏ & tái chế", "End of life & recycling"),
      what: L3("Thu gom, tháo rời, thu hồi kim loại để làm sản phẩm mới.",
               "Collecting, taking apart and recovering metals for new products."),
      why: L3("Bản thân việc tái chế thải ít, nhưng vứt sai chỗ làm kim loại nặng ngấm vào đất và nước.",
              "Recycling itself emits little, but dumped e-waste leaks heavy metals into soil and water."),
      todo: L3("Mang tới điểm thu gom rác điện tử thay vì bỏ vào thùng rác chung.",
               "Take it to an e-waste collection point instead of the household bin."),
    },
  };
  return all[key] || null;
}

/**
 * Where a product's stage split comes from, in words (lc = lib/co2Formula lifecycle()).
 *  - formula: computed for this product;
 *  - manufacturer_report: printed in the manufacturer's report for this exact model;
 *  - category_reports: median of N manufacturer reports of the category (an estimate);
 *  - typical_share: typical shares of the category (an assumption).
 */
export function splitBasis(lc, lang) {
  const L3 = tri(lang);
  const n = lc?.reportsN;
  if (lc?.basis === "formula") {
    return { own: true, badge: null, short: null,
             note: L3("Số của từng giai đoạn được tính riêng cho sản phẩm này.", "Each stage was computed for this product.") };
  }
  if (lc?.basis === "manufacturer_report") {
    const page = lc.page ? L3(` (trang ${lc.page})`, ` (page ${lc.page})`) : "";
    return { own: true, badge: L3("Theo báo cáo hãng", "From the maker's report"), short: L3("theo báo cáo hãng", "from the maker's report"),
             note: L3(`Tỷ lệ từng giai đoạn lấy từ báo cáo của hãng cho đúng mẫu này${page}. Phần sử dụng do hãng tính theo điện và số năm dùng của hãng.`,
                      `The stage shares are those printed in the manufacturer's report for this exact model${page}. The use stage follows the manufacturer's own grid and lifetime.`) };
  }
  if (lc?.basis === "category_reports") {
    return { own: false, badge: L3("Ước tính", "Estimate"),
             short: L3(`trung vị ${n} báo cáo hãng cùng loại`, `median of ${n} manufacturer reports of this category`),
             note: L3(`Dữ liệu chỉ có một con số tổng cho sản phẩm này. Tỷ lệ dưới đây là trung vị của ${n} báo cáo hãng cùng loại — ước tính, không phải số đo của chính sản phẩm này.`,
                      `The catalogue holds one total for this product. The shares below are the median of ${n} manufacturer reports of its category — an estimate, not measurements of this product.`) };
  }
  return { own: false, badge: L3("Minh họa vòng đời", "Lifecycle illustration"), short: L3("điển hình của loại (giả định)", "typical for the category (assumption)"),
           note: L3("Dữ liệu chỉ có một con số tổng cho sản phẩm này. Tỷ lệ dưới đây là mức điển hình của loại, dùng để hình dung đâu là khâu nặng nhất — không phải số đo của chính sản phẩm này.",
                    "The catalogue holds one total for this product. The shares below are typical for its category and are here to show which stage usually weighs most — they are not measurements of this product.") };
}

/**
 * How to word a stage's size.
 *  - measured (the split belongs to this product: formula or its own report): its kilograms;
 *  - otherwise: the share for this kind of product, with where that share comes from (`source`).
 */
export function stageShareLine(key, { measured, kgText, pctText, source }, lang) {
  const L3 = tri(lang);
  if (measured && kgText) return `${kgText} kg CO₂e${pctText ? ` · ${pctText}` : ""}`;
  if (!pctText) return null;
  if (source) return L3(`khoảng ${pctText} (${source})`, `about ${pctText} (${source})`);
  return L3(`thường chiếm khoảng ${pctText} với loại này`,
            `usually about ${pctText} for this kind of product`);
}
