// Uploaded account pictures. The app squares, shrinks (at most 256 x 256) and re-encodes the picture before it
// sends it, which drops EXIF, GPS and any other hidden details. This side checks that again and refuses anything
// that isn't a plain PNG, JPEG or WebP of that size, or that carries anything past the picture itself (EXIF, XMP,
// text, thumbnails, trailing bytes). Its type is taken from
// the file's own bytes, never from what the upload said.

export const MAX_PICTURE = 100 * 1024;
export const MAX_SIDE = 256;

const ascii = (bytes, at, length) => String.fromCharCode(...bytes.slice(at, at + length));
const u16be = (b, at) => (b[at] << 8) | b[at + 1];
const u32be = (b, at) => ((b[at] << 24) >>> 0) + (b[at + 1] << 16) + (b[at + 2] << 8) + b[at + 3];
const u16le = (b, at) => b[at] | (b[at + 1] << 8);
const u24le = (b, at) => b[at] | (b[at + 1] << 8) | (b[at + 2] << 16);
const u32le = (b, at) => (b[at] | (b[at + 1] << 8) | (b[at + 2] << 16)) + b[at + 3] * 16777216;

// Only the chunks a plain picture needs are allowed; anything else (text, EXIF, time, private chunks) is refused,
// and so is anything after the end marker.
const PNG_CHUNKS = new Set(["IHDR", "PLTE", "IDAT", "IEND", "tRNS", "gAMA", "cHRM", "sRGB", "iCCP", "sBIT", "pHYs",
  "bKGD"]);

function png(bytes) {
  if (bytes.length < 33 || ascii(bytes, 12, 4) !== "IHDR") return null;
  let at = 8;
  for (;;) {
    if (at + 12 > bytes.length) return null; // no IEND
    const length = u32be(bytes, at);
    const kind = ascii(bytes, at + 4, 4);
    if (!PNG_CHUNKS.has(kind)) return { refused: "hidden_details" };
    at += 12 + length;
    if (kind === "IEND") break;
  }
  if (at !== bytes.length) return { refused: "hidden_details" };
  return { type: "image/png", width: u32be(bytes, 16), height: u32be(bytes, 20) };
}

// JPEG: tables, frame and scan markers only; APP0 only as a JFIF header with no thumbnail; APP2 only as an ICC
// profile; APP14 (Adobe colour) allowed. The file must end at its end marker.
function jpeg(bytes) {
  if (bytes.length < 4 || bytes[bytes.length - 2] !== 0xff || bytes[bytes.length - 1] !== 0xd9) {
    return { refused: "hidden_details" };
  }
  let at = 2;
  let size = null;
  while (at + 4 <= bytes.length) {
    if (bytes[at] !== 0xff) return null;
    const marker = bytes[at + 1];
    if (marker === 0xda) break; // the picture data itself runs to the end marker
    const length = u16be(bytes, at + 2);
    const data = at + 4;
    if (marker === 0xe0) {
      if (ascii(bytes, data, 5) !== "JFIF\0" || bytes[data + 12] !== 0 || bytes[data + 13] !== 0) {
        return { refused: "hidden_details" };
      }
    } else if (marker === 0xe2) {
      if (ascii(bytes, data, 12) !== "ICC_PROFILE\0") return { refused: "hidden_details" };
    } else if (marker >= 0xe1 && marker <= 0xef && marker !== 0xee) {
      return { refused: "hidden_details" };
    } else if (marker === 0xfe) {
      return { refused: "hidden_details" };
    } else if (!size && marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
      size = { width: u16be(bytes, at + 7), height: u16be(bytes, at + 5) };
    }
    at += 2 + length;
  }
  return size ? { type: "image/jpeg", ...size } : null;
}

const WEBP_CHUNKS = new Set(["VP8 ", "VP8L", "VP8X", "ALPH", "ICCP"]);

function webp(bytes) {
  if (bytes.length < 30 || ascii(bytes, 0, 4) !== "RIFF" || ascii(bytes, 8, 4) !== "WEBP") return null;
  if (u32le(bytes, 4) + 8 !== bytes.length) return { refused: "hidden_details" };
  let at = 12;
  let size = null;
  while (at + 8 <= bytes.length) {
    const kind = ascii(bytes, at, 4);
    const length = u32le(bytes, at + 4);
    const data = at + 8;
    if (!WEBP_CHUNKS.has(kind)) return { refused: "hidden_details" };
    if (!size && kind === "VP8X") size = { width: u24le(bytes, data + 4) + 1, height: u24le(bytes, data + 7) + 1 };
    if (!size && kind === "VP8 ") size = { width: u16le(bytes, data + 6) & 0x3fff, height: u16le(bytes, data + 8) & 0x3fff };
    if (!size && kind === "VP8L") {
      const bits = u32le(bytes, data + 1);
      size = { width: (bits & 0x3fff) + 1, height: ((bits >>> 14) & 0x3fff) + 1 };
    }
    at = data + length + (length % 2);
  }
  if (at !== bytes.length) return { refused: "hidden_details" };
  return size ? { type: "image/webp", ...size } : null;
}

// {type, width, height} for a picture we keep, or {refused: reason}.
export function checkPicture(bytes) {
  if (!bytes || bytes.length < 16) return { refused: "not_a_picture" };
  if (bytes.length > MAX_PICTURE) return { refused: "too_big" };
  let found = null;
  if (bytes[0] === 0x89 && ascii(bytes, 1, 3) === "PNG") found = png(bytes);
  else if (bytes[0] === 0xff && bytes[1] === 0xd8) found = jpeg(bytes);
  else if (ascii(bytes, 0, 4) === "RIFF") found = webp(bytes);
  if (!found) return { refused: "not_a_picture" };
  if (found.refused) return found;
  if (!found.width || !found.height || found.width > MAX_SIDE || found.height > MAX_SIDE) return { refused: "too_big" };
  return found;
}
