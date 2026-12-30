// The licences of every package behind the dashboard (F1).
// The addresses the page contacts (F2) are checked by a browser test in tests/layout.spec.ts.
// Hosting plans, billing code and keys (F3, F4) are checked for the whole project by tests/test_free_only.py.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const lock = readFileSync(resolve(import.meta.dirname, "../package-lock.json"), "utf8");
const problems = [];

// Every package, both those that reach the visitor and the build tools
const OPEN = new Set(["MIT", "MIT-0", "ISC", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "MPL-2.0", "OFL-1.1", "CC0-1.0", "BlueOak-1.0.0", "Python-2.0", "CC-BY-4.0", "Unlicense"]);
const isOpen = licence => licence.replace(/[()]/g, "").split(" OR ").some(option => option.split(" AND ").every(name => OPEN.has(name.trim())));
const packages = Object.entries(JSON.parse(lock).packages).filter(([path]) => path);
for (const [path, { license }] of packages) if (!license || !isOpen(license)) problems.push(`${path}: licence "${license ?? "none"}" is not on the open-source list`);

if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`Free-only check passed: ${packages.length} packages, all open source.`);
