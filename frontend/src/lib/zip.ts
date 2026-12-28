/** Small ZIP archives made in the browser. The files are stored as they are: a few kilobytes do not need squeezing. */

const TABLE = Uint32Array.from({ length: 256 }, (_, index) => {
  let value = index;
  for (let bit = 0; bit < 8; bit += 1) value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
  return value;
});

const crc32 = (data: Uint8Array) => (data.reduce((sum, byte) => TABLE[(sum ^ byte) & 255] ^ (sum >>> 8), 0xffffffff) ^ 0xffffffff) >>> 0;

/** Numbers of 2 or 4 bytes, the lowest first. */
function bytes(...fields: Array<[size: 2 | 4, value: number]>): Uint8Array<ArrayBuffer> {
  const view = new DataView(new ArrayBuffer(fields.reduce((sum, [size]) => sum + size, 0)));
  let at = 0;
  for (const [size, value] of fields) {
    if (size === 2) view.setUint16(at, value, true);
    else view.setUint32(at, value, true);
    at += size;
  }
  return new Uint8Array(view.buffer);
}

const DAY = (1 << 5) | 1; // 1 January 1980: the same files always give the same archive
const UTF8 = 1 << 11;

export function zip(files: Record<string, string | Uint8Array<ArrayBuffer>>): Blob {
  const encoder = new TextEncoder();
  const parts: Uint8Array<ArrayBuffer>[] = [];
  const index: Uint8Array<ArrayBuffer>[] = [];
  let at = 0;
  let indexSize = 0;
  for (const [path, content] of Object.entries(files)) {
    const name = encoder.encode(path);
    const data = typeof content === "string" ? encoder.encode(content) : content;
    const common: Array<[2 | 4, number]> = [[2, 20], [2, UTF8], [2, 0], [2, 0], [2, DAY], [4, crc32(data)], [4, data.length], [4, data.length], [2, name.length], [2, 0]];
    const head = bytes([4, 0x04034b50], ...common);
    const entry = bytes([4, 0x02014b50], [2, 20], ...common, [2, 0], [2, 0], [2, 0], [4, 0], [4, at]);
    parts.push(head, name, data);
    index.push(entry, name);
    at += head.length + name.length + data.length;
    indexSize += entry.length + name.length;
  }
  const count = Object.keys(files).length;
  return new Blob([...parts, ...index, bytes([4, 0x06054b50], [2, 0], [2, 0], [2, count], [2, count], [4, indexSize], [4, at], [2, 0])], { type: "application/zip" });
}
