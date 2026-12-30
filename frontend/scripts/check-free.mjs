// The free-only check: licences (F1), hosting plans (F3) and billing code or keys (F4).
// The addresses the page contacts (F2) are checked by a browser test in tests/layout.spec.ts.
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "../..");
const read = file => readFileSync(resolve(root, file), "utf8");
const problems = [];

// F1: every package, both those that reach the visitor and the build tools
const OPEN = new Set(["MIT", "MIT-0", "ISC", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "MPL-2.0", "OFL-1.1", "CC0-1.0", "BlueOak-1.0.0", "Python-2.0", "CC-BY-4.0", "Unlicense"]);
const isOpen = licence => licence.replace(/[()]/g, "").split(" OR ").some(option => option.split(" AND ").every(name => OPEN.has(name.trim())));
const packages = Object.entries(JSON.parse(read("frontend/package-lock.json")).packages).filter(([path]) => path);
for (const [path, { license }] of packages) if (!license || !isOpen(license)) problems.push(`${path}: licence "${license ?? "none"}" is not on the open-source list`);

// F3: hosting and GitHub Actions
for (const [, plan] of read("render.yaml").matchAll(/^\s*plan:\s*(\S+)/gm)) if (plan !== "free") problems.push(`render.yaml: plan "${plan}"`);
if (/^\s*(databases|disk|keyvalue|scaling|numInstances):|type:\s*(pserv|worker|cron|redis|keyvalue)/m.test(read("render.yaml"))) problems.push("render.yaml: a paid add-on");
for (const file of readdirSync(resolve(root, ".github/workflows"))) {
  for (const [, runner] of read(`.github/workflows/${file}`).matchAll(/runs-on:\s*(.+)/g)) if (runner.trim() !== "ubuntu-latest") problems.push(`${file}: runner "${runner.trim()}"`);
}

// F4: billing code, and keys of any kind
const FORBIDDEN = [/\b(stripe|paypal|braintree|paddle|razorpay)\b/i, /\b(sk|pk)_live_\w+/, /\bsk-[A-Za-z0-9_-]{20,}/, /\bgsk_[A-Za-z0-9]{20,}/, /\bhf_[A-Za-z0-9]{20,}/, /\bgh[pousr]_[A-Za-z0-9]{20,}/, /\bAKIA[A-Z0-9]{16}\b/];
const files = execFileSync("git", ["ls-files", "--cached", "--others", "--exclude-standard"], { cwd: root, encoding: "utf8" }).split("\n")
  .filter(file => file && !file.startsWith("docs/") && !/package-lock\.json$|check-free\.mjs$|test_free_only\.py$/.test(file));
for (const file of files) {
  let content;
  try { content = read(file); } catch { continue; }   // deleted but not committed yet
  for (const pattern of FORBIDDEN) if (pattern.test(content)) problems.push(`${file}: matches ${pattern}`);
}

if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`Free-only check passed: ${packages.length} packages, ${files.length} files.`);
