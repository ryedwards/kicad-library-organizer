// Records which sources dist/ was built from, so KPL (kpl.cmd) knows when the committed build is current
// and never needs Node.js just to run. Same fingerprint as ui_fingerprint() in app/backend/kpl/cli.py.
import { createHash } from "node:crypto";
import { readFileSync, readdirSync, statSync, writeFileSync, existsSync } from "node:fs";
import { join, relative, sep } from "node:path";

const fe = new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const TOP = ["index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json"];
const walk = (d) => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? walk(join(d, n)) : [join(d, n)]));
const files = [...walk(join(fe, "src")), ...TOP.map((n) => join(fe, n)).filter((f) => existsSync(f))]
  .map((f) => relative(fe, f).split(sep).join("/")).sort();
const h = createHash("sha256");
for (const f of files) {
  h.update(f + "\0");
  h.update(readFileSync(join(fe, f)).toString("latin1").replace(/\r\n/g, "\n"), "latin1");
  h.update("\0");
}
writeFileSync(join(fe, "dist", ".source-hash"), h.digest("hex") + "\n");
