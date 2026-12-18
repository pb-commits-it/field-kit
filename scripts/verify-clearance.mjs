// Web-profile release validation uses Node's built-in Ed25519 verification only.
import { execFileSync } from "node:child_process";
import { createHash, createPublicKey, verify } from "node:crypto";
import { existsSync, lstatSync, readFileSync, readdirSync, realpathSync } from "node:fs";
import { basename, dirname, isAbsolute, resolve } from "node:path";

const canonical = value => Array.isArray(value) ? `[${value.map(canonical).join(",")}]` : value && typeof value === "object" ? `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(",")}}` : JSON.stringify(value);
const hash = data => createHash("sha256").update(data).digest("hex");
const keys = (value, expected) => value && typeof value === "object" && canonical(Object.keys(value).sort()) === canonical([...expected].sort());
function parseJson(bytes) {
  const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  const value = JSON.parse(text), stack = [];
  const tokens = text.match(/"(?:\\.|[^"\\])*"|[{}[\]:,]|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null/g) ?? [];
  tokens.forEach((token, index) => {
    if (token === "{") stack.push(new Set());
    else if (token === "[") stack.push(null);
    else if (token === "}" || token === "]") stack.pop();
    else if (token.startsWith('"') && tokens[index + 1] === ":") {
      const seen = stack.at(-1), key = JSON.parse(token);
      if (!seen || seen.has(key)) throw Error("duplicate key");
      seen.add(key);
    }
  });
  return value;
}
function pathInside(root, name) {
  if (typeof name !== "string" || isAbsolute(name) || /[\\%:]/.test(name) || name.split("/").some(p => !p || p === "." || p === "..")) throw Error("path");
  let path = root;
  for (const part of name.split("/")) { path = resolve(path, part); if (lstatSync(path).isSymbolicLink()) throw Error("symlink"); }
  return path;
}
try {
  if (process.argv.length !== 5) throw Error("arguments");
  const manifestPath = resolve(process.argv[2]);
  const root = realpathSync(execFileSync("git", ["-C", dirname(manifestPath), "rev-parse", "--show-toplevel"], { encoding: "utf8" }).trim());
  const manifestName = "release/release.json", receiptName = "release/clearance.json", tag = process.argv[4];
  if ((basename(manifestPath) !== "release.json" || basename(dirname(manifestPath)) !== "release" || realpathSync(dirname(dirname(manifestPath))) !== root) || !/^v[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?$/.test(tag)) throw Error("release path or tag");
  pathInside(root, manifestName);
  const names = new Set(execFileSync("git", ["-C", root, "ls-files", "--cached", "--others", "--exclude-standard", "-z"], { encoding: "utf8" }).split("\0").filter(Boolean));
  function walk(relative) {
    const path = pathInside(root, relative), stat = lstatSync(path);
    if (stat.isDirectory()) for (const name of readdirSync(path)) walk(`${relative}/${name}`);
    else if (stat.isFile()) names.add(relative);
    else throw Error("non-file publication");
  }
  if (existsSync(resolve(root, "release"))) walk("release");
  names.delete(manifestName); names.delete(receiptName);
  const expected = [...names].sort();
  const manifest = parseJson(readFileSync(manifestPath));
  const trusted = parseJson(readFileSync(process.argv[3]));
  if (!keys(manifest, ["schema", "release_id", "candidate", "artifacts", "clearance"]) || manifest.schema !== "field.release.v1" || typeof manifest.candidate !== "string" || !manifest.candidate.trim() || !Array.isArray(manifest.artifacts) || !manifest.artifacts.length) throw Error("manifest");
  if (manifest.release_id !== tag || manifest.clearance.path !== receiptName || canonical(manifest.artifacts.map(e => e.path)) !== canonical(expected)) throw Error("incomplete release inventory");
  if (!keys(manifest.clearance, ["path", "bytes", "sha256"])) throw Error("binding");
  const inventory = manifest.artifacts.map(entry => {
    if (!keys(entry, ["path", "bytes", "sha256"]) || [receiptName, manifestName].includes(entry.path)) throw Error("inventory");
    const bytes = readFileSync(pathInside(root, entry.path));
    return { path: entry.path, bytes: bytes.length, sha256: hash(bytes) };
  }).sort((a, b) => a.path < b.path ? -1 : 1);
  if (new Set(inventory.map(e => e.path)).size !== inventory.length || canonical(inventory) !== canonical(manifest.artifacts)) throw Error("inventory changed");
  const raw = readFileSync(pathInside(root, manifest.clearance.path));
  if (raw.length !== manifest.clearance.bytes || hash(raw) !== manifest.clearance.sha256) throw Error("receipt changed");
  const receipt = parseJson(raw);
  if (!keys(receipt, ["schema", "release_id", "candidate", "policy", "artifact_set_sha256", "result", "key_id", "signature"]) || Object.values(receipt).some(v => typeof v !== "string")) throw Error("receipt");
  if (receipt.release_id !== tag || receipt.schema !== "field.clearance.v1" || receipt.candidate !== manifest.candidate || receipt.policy !== "field.name-policy.v3" || receipt.result !== "pass" || receipt.artifact_set_sha256 !== hash(canonical(inventory))) throw Error("clearance");
  if (!Object.hasOwn(trusted, receipt.key_id)) throw Error("untrusted issuer");
  if (!/^[A-Za-z0-9+/]{86}==$/.test(receipt.signature) || typeof trusted[receipt.key_id] !== "string" || !/^[A-Za-z0-9+/]{43}=$/.test(trusted[receipt.key_id])) throw Error("key encoding");
  const keyBytes = Buffer.from(trusted[receipt.key_id], "base64");
  if (keyBytes.length !== 32) throw Error("public key");
  const key = createPublicKey({ key: Buffer.concat([Buffer.from("302a300506032b6570032100", "hex"), keyBytes]), format: "der", type: "spki" });
  const { signature, ...payload } = receipt;
  if (!verify(null, Buffer.from(canonical(payload)), key, Buffer.from(signature, "base64"))) throw Error("signature");
  console.log("PASS");
} catch {
  console.log("FAIL");
  process.exitCode = 1;
}
