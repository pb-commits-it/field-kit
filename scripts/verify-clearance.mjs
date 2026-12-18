// Web-profile release validation uses Node's built-in Ed25519 verification only.
import { createHash, createPublicKey, verify } from "node:crypto";
import { lstatSync, readFileSync, realpathSync } from "node:fs";
import { basename, dirname, isAbsolute, resolve } from "node:path";

const canonical = value => Array.isArray(value) ? `[${value.map(canonical).join(",")}]` : value && typeof value === "object" ? `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(",")}}` : JSON.stringify(value);
const hash = data => createHash("sha256").update(data).digest("hex");
const keys = (value, expected) => value && typeof value === "object" && canonical(Object.keys(value).sort()) === canonical([...expected].sort());
function pathInside(root, name) {
  if (typeof name !== "string" || isAbsolute(name) || /[\\%:]/.test(name) || name.split("/").some(p => !p || p === "." || p === "..")) throw Error("path");
  let path = root;
  for (const part of name.split("/")) { path = resolve(path, part); if (lstatSync(path).isSymbolicLink()) throw Error("symlink"); }
  return path;
}
try {
  if (process.argv.length !== 4) throw Error("arguments");
  const manifestPath = resolve(process.argv[2]), root = realpathSync(dirname(manifestPath));
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const trusted = JSON.parse(readFileSync(process.argv[3], "utf8"));
  if (!keys(manifest, ["schema", "candidate", "artifacts", "clearance"]) || manifest.schema !== "field.release.v1" || typeof manifest.candidate !== "string" || !manifest.candidate.trim() || !Array.isArray(manifest.artifacts) || !manifest.artifacts.length) throw Error("manifest");
  if (!keys(manifest.clearance, ["path", "bytes", "sha256"])) throw Error("binding");
  const inventory = manifest.artifacts.map(entry => {
    if (!keys(entry, ["path", "bytes", "sha256"]) || [manifest.clearance.path, basename(manifestPath)].includes(entry.path)) throw Error("inventory");
    const bytes = readFileSync(pathInside(root, entry.path));
    return { path: entry.path, bytes: bytes.length, sha256: hash(bytes) };
  }).sort((a, b) => a.path < b.path ? -1 : 1);
  if (new Set(inventory.map(e => e.path)).size !== inventory.length || canonical(inventory) !== canonical(manifest.artifacts)) throw Error("inventory changed");
  const raw = readFileSync(pathInside(root, manifest.clearance.path));
  if (raw.length !== manifest.clearance.bytes || hash(raw) !== manifest.clearance.sha256) throw Error("receipt changed");
  const receipt = JSON.parse(raw);
  if (!keys(receipt, ["schema", "candidate", "policy", "artifact_set_sha256", "result", "key_id", "signature"]) || Object.values(receipt).some(v => typeof v !== "string")) throw Error("receipt");
  if (receipt.schema !== "field.clearance.v1" || receipt.candidate !== manifest.candidate || receipt.policy !== "field.name-policy.v1" || receipt.result !== "pass" || receipt.artifact_set_sha256 !== hash(canonical(inventory))) throw Error("clearance");
  if (!Object.hasOwn(trusted, receipt.key_id)) throw Error("untrusted issuer");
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
