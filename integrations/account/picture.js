// Uploaded account pictures. The app squares, shrinks (at most 256 x 256) and re-encodes the picture before it
// sends it, which drops EXIF, GPS and any other hidden details. This side checks that again and refuses anything
// that isn't a plain PNG, JPEG or WebP of that size, or that still carries EXIF/XMP data. Its type is taken from
// the file's own bytes, never from what the upload said.

export const MAX_PICTURE = 100 * 1024;
export const MAX_SIDE = 256;

const ascii = (bytes, at, length) => String.fromCharCode(...bytes.slice(at, at + length));
const u16be = (b, at) => (b[at] << 8) | b[at + 1];
const u32be = (b, at) => ((b[at] << 24) >>> 0) + (b[at + 1] << 16) + (b[at + 2] << 8) + b[at + 3];
const u16le = (b, at) => b[at] | (b[at + 1] << 8);
const u24le = (b, at) => b[at] | (b[at + 1] << 8) | (b[at + 2] << 16);
const u32le = (b, at) => (b[at] | (b[at + 1] << 8) | (b[at + 2] << 16)) + b[at + 3] * 16777216;

function png(bytes) {
  if (bytes.length < 33 || ascii(bytes, 12, 4) !== "IHDR") return null;
  let at = 8;
  while (at + 8 <= bytes.length) {
    const length = u32be(bytes, at);
    const kind = ascii(bytes, at + 4, 4);
    if (["eXIf", "iTXt", "tEXt", "zTXt"].includes(kind)) return { refused: "hidden_details" };
    if (kind === "IEND") break;
    at += 12 + length;
  }
  return { type: "image/png", width: u32be(bytes, 16), height: u32be(bytes, 20) };
}

function jpeg(bytes) {
  let at = 2;
  let size = null;
  while (at + 4 <= bytes.length) {
    if (bytes[at] !== 0xff) return null;
    const marker = bytes[at + 1];
    if (marker === 0xd9 || marker === 0xda) break; // end, or the picture data itself
    const length = u16be(bytes, at + 2);
    if (marker === 0xe1 || (marker >= 0xe2 && marker <= 0xef && marker !== 0xe2) || marker === 0xfe) {
      return { refused: "hidden_details" }; // EXIF/XMP (APP1), other app blocks, comments; ICC (APP2) is fine
    }
    if (!size && marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
      size = { width: u16be(bytes, at + 7), height: u16be(bytes, at + 5) };
    }
    at += 2 + length;
  }
  return size ? { type: "image/jpeg", ...size } : null;
}

function webp(bytes) {
  if (bytes.length < 30 || ascii(bytes, 0, 4) !== "RIFF" || ascii(bytes, 8, 4) !== "WEBP") return null;
  let at = 12;
  let size = null;
  while (at + 8 <= bytes.length) {
    const kind = ascii(bytes, at, 4);
    const length = u32le(bytes, at + 4);
    const data = at + 8;
    if (kind === "EXIF" || kind === "XMP ") return { refused: "hidden_details" };
    if (!size && kind === "VP8X") size = { width: u24le(bytes, data + 4) + 1, height: u24le(bytes, data + 7) + 1 };
    if (!size && kind === "VP8 ") size = { width: u16le(bytes, data + 6) & 0x3fff, height: u16le(bytes, data + 8) & 0x3fff };
    if (!size && kind === "VP8L") {
      const bits = u32le(bytes, data + 1);
      size = { width: (bits & 0x3fff) + 1, height: ((bits >>> 14) & 0x3fff) + 1 };
    }
    at = data + length + (length % 2);
  }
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
