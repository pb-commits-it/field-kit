import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export const POLICY_VERSION = "field.name-policy.v3";
export const DEFAULT_DENYLIST = join(homedir(), ".config/field-deployment/denylist.txt");
const suffixes = new Set(["inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "plc"]);
function words(text: string): string[] {
  const tokens = text.normalize("NFKC").toLowerCase().replaceAll("ß", "ss").replaceAll("ς", "σ").normalize("NFKD").replace(/\p{M}/gu, "").match(/[\p{L}\p{N}]+/gu) ?? [];
  return tokens.filter(w => !suffixes.has(w)).map(token => {
    for (const suffix of [...suffixes].sort((a, b) => b.length - a.length)) {
      if (token.endsWith(suffix) && token.length - suffix.length >= 5) return token.slice(0, -suffix.length);
    }
    return token;
  });
}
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
function entries(denylist: string): string[][] {
  const body = new TextDecoder("utf-8", { fatal: true }).decode(readFileSync(denylist));
  const list = body.split(/\r?\n/).filter(line => line.trim() && !line.trimStart().startsWith("#")).map(words);
  if (!list.length || list.some(entry => !entry.length)) throw new Error("Unusable policy");
  return list;
}
function boundaryMatch(tokens: string[], target: string): boolean {
  for (let start = 0; start < tokens.length; start++) {
    let joined = "";
    for (let end = start; end < tokens.length; end++) {
      joined += tokens[end];
      if (joined === target) return true;
      if (joined.length >= target.length) break;
    }
  }
  return false;
}
/** Content mode never applies phonetic or edit-distance matching to arbitrary text. */
export function checkText(text: string, denylist = DEFAULT_DENYLIST): boolean {
  try {
    const tokens = words(text);
    return !entries(denylist).some(entry => boundaryMatch(tokens, entry.join("")));
  } catch { return false; }
}
/** Fuzzy candidate resemblance blocks clearance pending a private human decision. */
export function checkCandidate(candidate: string, denylist = DEFAULT_DENYLIST): "pass" | "fail" | "review" {
  try {
    const list = entries(denylist), tokens = words(candidate), compact = tokens.join("");
    if (!compact) return "fail";
    let review = false;
    for (const entry of list) {
      const target = entry.join("");
      if (boundaryMatch(tokens, target) || target.length >= 5 && compact.includes(target)) return "fail";
      if (entry.some(word => word.length >= 4 && tokens.includes(word))) return "fail";
      const targets = new Set([target, ...entry.filter(w => w.length >= 5)]);
      const candidates = new Set([compact, ...tokens.filter(w => w.length >= 4)]);
      for (const comparable of targets) for (const proposed of candidates) {
        const tolerance = comparable.length >= 9 ? 2 : comparable.length >= 5 ? 1 : 0;
        if (Math.abs(proposed.length - comparable.length) <= tolerance && distance(proposed, comparable) <= tolerance) review = true;
        if (comparable.length >= 5 && phonetic(proposed) === phonetic(comparable)) review = true;
      }
    }
    return review ? "review" : "pass";
  } catch { return "fail"; }
}
