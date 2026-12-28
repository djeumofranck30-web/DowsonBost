import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it } from "vitest";
import { extensionFiles } from "./extension";
import { zip } from "./zip";

const bytesOf = (blob: Blob) =>
  new Promise<Uint8Array>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer));
    reader.readAsArrayBuffer(blob);
  });

it("makes an archive that other programs open, with the address of the site", async () => {
  const files = extensionFiles("https://jobs.example", new Uint8Array([137, 80, 78, 71]));
  expect(Object.keys(files)).toEqual(expect.arrayContaining(["manifest.json", "read.js", "popup.html", "icon.png", "_locales/fr/messages.json", "_locales/pt/messages.json"]));
  const path = join(mkdtempSync(join(tmpdir(), "zip-")), "extension.zip");
  writeFileSync(path, await bytesOf(zip(files)));
  const read = "import json,sys,zipfile; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; print(json.dumps({n: z.read(n).decode('latin-1') for n in z.namelist()}))";
  const found = JSON.parse(execFileSync("python3", ["-I", "-c", read, path], { encoding: "utf8" })) as Record<string, string>;
  expect(Object.keys(found)).toEqual(Object.keys(files));
  expect(found["site.js"]).toContain('"https://jobs.example"');
  expect(found["read.js"]).toBe(Buffer.from(readFileSync("extension/read.js")).toString("latin1"));
});
