// Photo search on the Find page (T17). Two buttons in the search bar — "Search with a photo" (choose a
// file) and, on touch screens, "Take a photo" (opens the back camera: capture="environment") — then a
// preview with a Clear button above the results. The photo is shrunk in the browser (lib/imageSearch.js)
// and sent to POST /query; the products come back in the ranker's order and are shown as Find cards.
// A photo cannot live in the address bar, so photo results are page state, not URL state.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { MAX_INPUT_BYTES, prepareImage } from "../../../lib/imageSearch";
import Icon from "../ui/Icon";

const MB = Math.round(MAX_INPUT_BYTES / (1024 * 1024));

/** Texts of the photo search in (vi, en). */
export function photoText(L3) {
  return {
    upload: L3("Tìm bằng ảnh", "Search with a photo"),
    camera: L3("Chụp ảnh để tìm", "Take a photo to search"),
    title: L3("Kết quả cho ảnh của bạn", "Results for your photo"),
    clear: L3("Bỏ ảnh", "Clear photo"),
    preview: L3("Ảnh bạn đã chọn", "The photo you chose"),
    working: L3("Đang tìm sản phẩm giống ảnh…", "Looking for products like your photo…"),
    how: L3("Sản phẩm được xếp theo độ giống của ảnh sản phẩm trên sàn với ảnh của bạn (CLIP). Hãy xem tên và cấu hình trước khi chọn.",
      "Products are ordered by how much their shop photos look like yours (CLIP picture similarity). Check the name and configuration before choosing."),
    none: L3("Không tìm thấy sản phẩm nào giống ảnh này", "No product looks like this photo"),
    noneBody: L3("Thử ảnh khác: chụp rõ cả máy, nền đơn giản, đủ sáng.", "Try another photo: the whole device, a plain background, good light."),
    retry: L3("Thử lại", "Try again"),
    errorHint: L3("Bấm nút ảnh trong ô tìm để chọn ảnh khác, hoặc Bỏ ảnh để quay lại tìm bằng chữ.",
      "Use the photo button in the search bar to choose another photo, or Clear photo to search with words."),
    count: (n) => L3(`${n} sản phẩm gần nhất`, `${n} closest products`),
    errors: {
      type: L3("Hãy chọn một tệp ảnh (JPG, PNG, WebP…).", "Please choose an image file (JPG, PNG, WebP…)."),
      too_large: L3(`Ảnh lớn hơn ${MB} MB. Hãy chọn ảnh nhỏ hơn.`, `The image is larger than ${MB} MB. Please choose a smaller one.`),
      unreadable: L3("Không đọc được ảnh này. Hãy thử ảnh JPG hoặc PNG khác.", "This image could not be read. Please try another JPG or PNG."),
      server: L3("Chưa tìm được bằng ảnh lúc này. Hãy thử lại.", "Photo search is not available right now. Please try again."),
    },
  };
}

function errorCode(error) {
  if (error?.code === "type" || error?.code === "too_large" || error?.code === "unreadable") return error.code;
  if (error?.status === 413 || error?.status === 400) return "unreadable";
  return "server";
}

/** State of one photo search: idle → preparing → loading → success | error. */
export function usePhotoSearch({ prepare = prepareImage, search = api.searchByImage } = {}) {
  const [state, setState] = useState({ status: "idle", items: [], error: null, name: "", preview: null });
  const seq = useRef(0);
  const last = useRef(null);
  const previewRef = useRef(null);

  const setPreview = (url) => {
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = url;
  };
  useEffect(() => () => setPreview(null), []);

  const run = useCallback(async (file) => {
    const id = ++seq.current;
    last.current = file;
    let preview = null;
    try { preview = file && URL.createObjectURL ? URL.createObjectURL(file) : null; } catch { preview = null; }
    setPreview(preview);
    setState({ status: "preparing", items: [], error: null, name: file?.name || "", preview });
    try {
      const { base64 } = await prepare(file);
      if (id !== seq.current) return;
      setState((s) => ({ ...s, status: "loading" }));
      const items = await search(base64);
      if (id !== seq.current) return;
      setState((s) => ({ ...s, status: "success", items: Array.isArray(items) ? items : [] }));
    } catch (error) {
      if (id !== seq.current) return;
      setState((s) => ({ ...s, status: "error", error: errorCode(error) }));
    }
  }, [prepare, search]);

  const clear = useCallback(() => {
    seq.current += 1;
    last.current = null;
    setPreview(null);
    setState({ status: "idle", items: [], error: null, name: "", preview: null });
  }, []);

  const retry = useCallback(() => { if (last.current) run(last.current); }, [run]);

  return { ...state, active: state.status !== "idle", start: run, clear, retry };
}

function coarsePointer() {
  try { return Boolean(window.matchMedia?.("(pointer: coarse)")?.matches); } catch { return false; }
}

/** The buttons inside the search bar. `onFile` receives the chosen File. */
export function PhotoButtons({ onFile, texts, active = false }) {
  const uploadRef = useRef(null);
  const cameraRef = useRef(null);
  const [camera] = useState(coarsePointer);
  const pick = (e) => {
    const file = e.target.files?.[0];
    e.target.value = ""; // choosing the same file again must fire change again
    if (file) onFile(file);
  };
  const btn = `grid h-10 w-10 shrink-0 sm:h-12 sm:w-12 place-items-center rounded-[12px] border transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2E7D4F] ${active ? "border-[#1B4332] bg-[#E4F1E6] text-[#1B4332]" : "border-[#E1DCCD] bg-white text-[#1B4332] hover:border-[#2E7D4F]"}`;
  return (
    <>
      <button type="button" className={btn} onClick={() => uploadRef.current?.click()} aria-label={texts.upload} title={texts.upload}
              data-testid="photo-upload">
        <Icon name="image" size={20} />
      </button>
      <input ref={uploadRef} type="file" accept="image/*" className="sr-only" tabIndex={-1} aria-hidden="true"
             onChange={pick} data-testid="photo-input" />
      {camera && (
        <>
          <button type="button" className={btn} onClick={() => cameraRef.current?.click()} aria-label={texts.camera} title={texts.camera}
                  data-testid="photo-camera">
            <Icon name="camera" size={20} />
          </button>
          <input ref={cameraRef} type="file" accept="image/*" capture="environment" className="sr-only" tabIndex={-1}
                 aria-hidden="true" onChange={pick} data-testid="camera-input" />
        </>
      )}
    </>
  );
}

/** Preview + title + Clear, shown above photo results. */
export function PhotoHeader({ photo, texts, count }) {
  const busy = photo.status === "preparing" || photo.status === "loading";
  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 rounded-[18px] border border-[#E6E2D6] bg-white p-3 sm:flex-nowrap sm:gap-4" data-testid="photo-header">
      {photo.preview
        ? <img src={photo.preview} alt={texts.preview} className="h-16 w-16 shrink-0 rounded-[12px] border border-[#E8E4D8] bg-[#F3EFE4] object-contain sm:h-20 sm:w-20" />
        : <span className="grid h-16 w-16 shrink-0 sm:h-20 sm:w-20 place-items-center rounded-[12px] bg-[#F3EFE4] text-[#6B7468]"><Icon name="image" size={28} /></span>}
      <div className="min-w-0 flex-1">
        <h2 className="font-display text-[18px] font-semibold leading-tight text-[#1E2B22] sm:text-[20px]">{texts.title}</h2>
        <p className="truncate text-[13.5px] text-[#6B7468]" title={photo.name}>
          {photo.name}{photo.status === "success" && count !== null ? ` · ${texts.count(count)}` : ""}
        </p>
        <p className="mt-1 text-[13px] leading-snug text-[#55604F]">{busy ? texts.working : texts.how}</p>
      </div>
      <button type="button" className="btn-secondary w-full shrink-0 justify-center sm:w-auto" onClick={photo.clear} data-testid="photo-clear">
        <Icon name="close" size={14} className="mr-1 inline" />{texts.clear}
      </button>
    </div>
  );
}
