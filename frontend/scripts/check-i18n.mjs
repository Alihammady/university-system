// Fails when the English and Arabic catalogs do not have exactly the same keys (ADR-011),
// or when a t("key") used in the code is missing from the English catalog.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const flatten = (obj, prefix = "") =>
  Object.entries(obj).flatMap(([key, value]) =>
    value && typeof value === "object" ? flatten(value, `${prefix}${key}.`) : [`${prefix}${key}`],
  );
const en = new Set(flatten(JSON.parse(readFileSync("messages/en.json", "utf8"))));
const ar = new Set(flatten(JSON.parse(readFileSync("messages/ar.json", "utf8"))));
const problems = [];
for (const key of en) if (!ar.has(key)) problems.push(`missing in ar: ${key}`);
for (const key of ar) if (!en.has(key)) problems.push(`missing in en: ${key}`);

const files = [];
const walk = (dir) => readdirSync(dir).forEach((name) => {
  const path = join(dir, name);
  statSync(path).isDirectory() ? walk(path) : /\.tsx?$/.test(name) && files.push(path);
});
walk("src");
for (const file of files) {
  const source = readFileSync(file, "utf8");
  // Each declaration applies until the next declaration of the same variable.
  const declarations = [...source.matchAll(/const (\w+) = useTranslations\("([\w.]+)"\)/g)];
  declarations.forEach((m, i) => {
    const next = declarations.slice(i + 1).find((d) => d[1] === m[1]);
    const region = source.slice(m.index, next ? next.index : source.length);
    for (const use of region.matchAll(new RegExp(`\\b${m[1]}\\("([\\w.]+)"`, "g"))) {
      const key = `${m[2]}.${use[1]}`;
      if (!en.has(key)) problems.push(`${file}: unknown key ${key}`);
    }
  });
}
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`i18n OK: ${en.size} keys in en and ar`);
