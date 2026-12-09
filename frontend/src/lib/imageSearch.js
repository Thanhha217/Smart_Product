// Photo search on the Find page (T17): check the chosen file, shrink it in the browser, hand back base64.
//
// Limits (also in docs/PROJECT_NOTES.md):
// - files over MAX_INPUT_BYTES (15 MB) are refused before being opened (phone photos are usually 2–8 MB);
// - the picture is redrawn at most MAX_SIDE px on its long side as JPEG (quality JPEG_QUALITY): CLIP
//   looks at 224 × 224 px, so nothing it uses is lost, and the upload stays far below the gateway's
//   limit (MAX_IMAGE_BASE64_CHARS = 2,000,000 base64 characters, ≈ 1.5 MB);
// - if the browser cannot redraw it (no canvas), a file up to MAX_RAW_BYTES is sent as it is.
export const MAX_INPUT_BYTES = 15 * 1024 * 1024;
export const MAX_RAW_BYTES = 1400 * 1024;
export const MAX_SIDE = 1024;
export const JPEG_QUALITY = 0.9;

export class ImageInputError extends Error {
  constructor(code) {
    super(code);
    this.code = code; // "type" | "too_large" | "unreadable"
  }
}

/** null when the file can be used, else the error code. */
export function checkImageFile(file) {
  if (!file) return "type";
  if (!String(file.type || "").startsWith("image/")) return "type";
  if (file.size > MAX_INPUT_BYTES) return "too_large";
  return null;
}

/** Width and height that fit inside maxSide × maxSide, keeping the aspect ratio (never enlarged). */
export function fitWithin(width, height, maxSide = MAX_SIDE) {
  if (!width || !height) return { width: 0, height: 0 };
  const scale = Math.min(1, maxSide / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

/** "data:image/jpeg;base64,AAAA" -> "AAAA" */
export function stripDataUrl(dataUrl) {
  const s = String(dataUrl || "");
  const i = s.indexOf(",");
  return i >= 0 ? s.slice(i + 1) : s;
}

function readAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("read failed"));
    reader.readAsDataURL(file);
  });
}

async function decode(file) {
  if (typeof createImageBitmap === "function") return createImageBitmap(file);
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.decoding = "async";
    img.src = url;
    await img.decode();
    return img;
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function redraw(file) {
  const picture = await decode(file);
  const { width, height } = fitWithin(picture.width, picture.height);
  if (!width) throw new Error("empty picture");
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext && canvas.getContext("2d");
  if (!ctx) throw new Error("no canvas");
  ctx.fillStyle = "#fff"; // transparent PNGs: white, as on the shops' product photos
  ctx.fillRect(0, 0, width, height);
  ctx.drawImage(picture, 0, 0, width, height);
  if (typeof picture.close === "function") picture.close();
  return { base64: stripDataUrl(canvas.toDataURL("image/jpeg", JPEG_QUALITY)), width, height };
}

/**
 * The base64 JPEG to send to POST /query. Throws ImageInputError("type" | "too_large" | "unreadable").
 * `redrawFn` is replaceable for tests (jsdom has no canvas).
 */
export async function prepareImage(file, { redrawFn = redraw } = {}) {
  const problem = checkImageFile(file);
  if (problem) throw new ImageInputError(problem);
  try {
    const out = await redrawFn(file);
    if (out?.base64) return out;
  } catch {
    // fall through: the browser could not redraw it
  }
  if (file.size <= MAX_RAW_BYTES) {
    try {
      return { base64: stripDataUrl(await readAsDataUrl(file)), width: null, height: null };
    } catch {
      // unreadable below
    }
  }
  throw new ImageInputError("unreadable");
}
