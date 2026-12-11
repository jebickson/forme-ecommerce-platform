import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { JSDOM } from "jsdom";

const runtime = new JSDOM("<!doctype html><body></body>");
globalThis.window = runtime.window;
globalThis.document = runtime.window.document;
const { default: mermaid } = await import("mermaid");
mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });

async function* files(directory) {
  for (const item of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, item.name);
    if (item.isDirectory()) yield* files(path);
    else if (item.name.endsWith(".html")) yield path;
  }
}

let count = 0;
for await (const path of files(process.argv[2] ?? ".local-backups/documentation-site")) {
  const html = await readFile(path, "utf8");
  if (!html.includes('class="shop-mermaid"')) continue;
  const page = new JSDOM(html);
  try {
    for (const block of page.window.document.querySelectorAll(".shop-mermaid")) {
      await mermaid.parse(block.textContent);
      count++;
    }
  } catch (error) {
    throw new Error(`Invalid Mermaid diagram in ${path}`, { cause: error });
  } finally {
    page.window.close();
  }
}
if (count < 24) throw new Error(`Expected at least 24 architecture and ER diagrams, found ${count}`);
console.log(`Validated ${count} Mermaid diagrams in the generated site.`);
