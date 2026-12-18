import { createHash } from "node:crypto";
import { existsSync, lstatSync, realpathSync } from "node:fs";
import { isAbsolute, relative, resolve, sep } from "node:path";

export type JsonObject = Record<string, any>;
export function canonical(value: unknown): string {
  if (typeof value === "number" && !Number.isFinite(value)) throw new Error("Non-finite JSON");
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    const object = value as JsonObject;
    return `{${Object.keys(object).sort().map(key => `${JSON.stringify(key)}:${canonical(object[key])}`).join(",")}}`;
  }
  const encoded = JSON.stringify(value);
  if (encoded === undefined) throw new Error("Unsupported JSON");
  return encoded;
}
export const digest = (value: Uint8Array | string): string => createHash("sha256").update(value).digest("hex");
export function parseJson(data: Uint8Array | string): any {
  const text = typeof data === "string" ? data : new TextDecoder("utf-8", { fatal: true }).decode(data);
  const parsed: unknown = JSON.parse(text);
  const tokens = text.match(/"(?:\\.|[^"\\])*"|[{}[\]:,]|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null/g) ?? [];
  const stack: (Set<string> | null)[] = [];
  tokens.forEach((token, index) => {
    if (token === "{") stack.push(new Set());
    else if (token === "[") stack.push(null);
    else if (token === "}" || token === "]") stack.pop();
    else if (token.startsWith('"') && tokens[index + 1] === ":") {
      const keys = stack.at(-1);
      const key: string = JSON.parse(token);
      if (!keys || keys.has(key)) throw new Error("Duplicate JSON key");
      keys.add(key);
    }
  });
  canonical(parsed);
  return parsed;
}
export function safePath(root: string, name: string): string {
  if (!name || isAbsolute(name) || /[\\%:]/.test(name) || name.split("/").some(p => !p || p === "." || p === "..")) throw new Error("Invalid path");
  let target = resolve(root);
  for (const segment of name.split("/")) {
    target = resolve(target, segment);
    if (existsSync(target) && lstatSync(target).isSymbolicLink()) throw new Error("Symlink path");
  }
  if (existsSync(target) && relative(realpathSync(root), realpathSync(target)).startsWith(`..${sep}`)) throw new Error("Escaped path");
  return target;
}
const privateKeys = new Set(["environment", "env", "launchenv", "credentials", "password", "secret", "apikey", "accesstoken", "authorization", "endpoint", "endpointurl", "hostpath", "privatepath", "localpath", "rawrunroot"]);
export function rejectPrivate(value: unknown): void {
  if (Array.isArray(value)) value.forEach(rejectPrivate);
  else if (value && typeof value === "object") {
    Object.entries(value).forEach(([key, child]) => {
      if (privateKeys.has(key.toLowerCase().replace(/[^a-z0-9]/g, ""))) throw new Error("Private field");
      rejectPrivate(child);
    });
  } else if (typeof value === "string" && /\/Users\/|\/home\/|file:\/\/|[A-Z]:\\Users\\/.test(value)) throw new Error("Private location");
}
export function references(value: unknown): Set<string> {
  const result = new Set<string>();
  if (Array.isArray(value)) value.forEach(v => references(v).forEach(r => result.add(r)));
  else if (value && typeof value === "object") {
    const object = value as JsonObject;
    if ("file" in object) {
      if (Object.keys(object).length !== 1 || typeof object.file !== "string") throw new Error("Invalid reference");
      result.add(object.file);
    } else Object.values(object).forEach(v => references(v).forEach(r => result.add(r)));
  }
  return result;
}
export function rejectOracle(value: unknown): void {
  if (Array.isArray(value)) value.forEach(rejectOracle);
  else if (value && typeof value === "object") Object.entries(value).forEach(([key, child]) => {
    if (["gold", "oracle", "expectedstate", "expectedaction", "allowedaction", "answerkey"].includes(key.toLowerCase().replace(/[^a-z]/g, ""))) throw new Error("Scoring answer in inference input");
    rejectOracle(child);
  });
}
