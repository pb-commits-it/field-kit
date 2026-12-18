import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export const POLICY_VERSION = "field.name-policy.v1";
export const DEFAULT_DENYLIST = join(homedir(), ".config/field-deployment/denylist.txt");
const suffixes = new Set(["inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "plc"]);
const words = (text: string): string[] => (text.toLowerCase().replaceAll("ß", "ss").normalize("NFKD").replace(/\p{M}/gu, "").match(/[\p{L}\p{N}]+/gu) ?? []).filter(w => !suffixes.has(w));
function distance(left: string, right: string): number {
  let row = Array.from({ length: right.length + 1 }, (_, i) => i);
  [...left].forEach((a, i) => { const next = [i + 1]; [...right].forEach((b, j) => next.push(Math.min(next[j] + 1, row[j + 1] + 1, row[j] + Number(a !== b)))); row = next; });
  return row.at(-1)!;
}
function phonetic(word: string): string {
  if (!word) return "";
  const codes = [...word].map(c => { const group = ["bfpv", "cgjkqsxz", "dt", "l", "mn", "r"].findIndex(g => g.includes(c)); return group < 0 ? "0" : String(group + 1); });
  return (word[0] + codes.slice(1).filter((c, i) => c !== "0" && c !== codes[i]).join("") + "000").slice(0, 4);
}
/** Reads the local list at check time and returns no identifying diagnostics. */
export function checkText(text: string, denylist = DEFAULT_DENYLIST): boolean {
  try {
    const body = new TextDecoder("utf-8", { fatal: true }).decode(readFileSync(denylist));
    const entries = body.split(/\r?\n/).filter(line => line.trim() && !line.trimStart().startsWith("#")).map(words);
    if (!entries.length || entries.some(e => !e.length)) return false;
    const tokens = words(text), compact = tokens.join("");
    for (const entry of entries) {
      const target = entry.join("");
      if (compact.includes(target)) return false;
      for (const size of new Set([entry.length, Math.max(1, entry.length - 1), entry.length + 1])) {
        for (let offset = 0; offset <= tokens.length - size; offset++) {
          const candidate = tokens.slice(offset, offset + size).join("");
          const tolerance = target.length >= 9 ? 2 : target.length >= 5 ? 1 : 0;
          if (Math.abs(candidate.length - target.length) <= tolerance && (distance(candidate, target) <= tolerance || target.length >= 5 && phonetic(candidate) === phonetic(target))) return false;
        }
      }
      if (entry.some(word => word.length >= 4 && tokens.includes(word))) return false;
    }
    return true;
  } catch { return false; }
}
