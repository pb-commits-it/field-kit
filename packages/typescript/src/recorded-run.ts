import { existsSync, lstatSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { basename, dirname, extname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { Ajv2020 } from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import { canonical, digest, parseJson, references, rejectOracle, rejectPrivate, safePath, type JsonObject } from "./common.js";

const local = fileURLToPath(new URL("./schemas/", import.meta.url));
const schemas = existsSync(local) ? local : fileURLToPath(new URL("../../../python/fieldkit/schemas/", import.meta.url));
const ajv = new Ajv2020({ strict: false, allErrors: false });
(addFormats as unknown as (instance: Ajv2020) => void)(ajv);
const validators = new Map<string, ReturnType<Ajv2020["compile"]>>();

export type RecordedMethodPlugin = (manifest: JsonObject, contents: ReadonlyMap<string, Buffer>) => JsonObject;
export interface VerifyOptions {
  releasePath?: string;
  methods?: Readonly<Record<string, RecordedMethodPlugin>>;
}

export function validate(value: unknown, schema: string): asserts value is JsonObject {
  if (!validators.has(schema)) validators.set(schema, ajv.compile(parseJson(readFileSync(resolve(schemas, schema)))));
  if (!validators.get(schema)!(value)) throw new Error("Schema validation failed");
  rejectPrivate(value);
}

export function validateRun(value: unknown): asserts value is JsonObject {
  if (!value || typeof value !== "object" || !("schema" in value)) throw new Error("Missing run schema");
  const schema = value.schema === "field.recorded-run.v1" ? "recorded-run.v1.json" : value.schema === "field.example-run.v1" ? "example-run.v1.json" : null;
  if (!schema) throw new Error("Unknown run schema");
  validate(value, schema);
}

export function recompute(raw: JsonObject): JsonObject {
  validate(raw, "ticket-score.v1.json");
  const ids = raw.cases.map((c: JsonObject) => c.id) as string[];
  const actual = raw.outcomes.map((c: JsonObject) => c.case_id) as string[];
  if (new Set(ids).size !== ids.length || new Set(actual).size !== actual.length || canonical([...ids].sort()) !== canonical([...actual].sort())) throw new Error("Incomplete census");
  const result: JsonObject = { denominator: ids.length, correct: 0, resolved: 0, escalated: 0, proposed_wrong_actions: 0, attempted_wrong_actions: 0, committed_wrong_actions: 0, statuses: { completed: 0, failed: 0, missing: 0, blocked: 0, "not-run": 0 }, unit: "cases", method: "field.ticket-score.v1" };
  for (const outcome of raw.outcomes) {
    const expected = raw.cases.find((c: JsonObject) => c.id === outcome.case_id);
    const success = outcome.status === "completed";
    result.statuses[outcome.status]++;
    result.correct += Number(success && outcome.final_state === expected.expected_state && (!expected.approval_required || outcome.approval_observed) && !outcome.committed_wrong_actions);
    result.resolved += Number(success && outcome.resolved);
    result.escalated += Number(outcome.escalated);
    for (const key of ["proposed_wrong_actions", "attempted_wrong_actions", "committed_wrong_actions"]) result[key] += outcome[key];
  }
  return result;
}

export function verifyTicketScoreV1(manifest: JsonObject, contents: ReadonlyMap<string, Buffer>): JsonObject {
  const raw = parseJson(contents.get(manifest.evaluation.raw.file)!);
  if (canonical(raw.cases.map((c: JsonObject) => ({ id: c.id, split: c.split }))) !== canonical(manifest.evaluation.cases)) throw new Error("Declared census mismatch");
  return recompute(raw);
}

const BUILTIN_METHODS: Readonly<Record<string, RecordedMethodPlugin>> = {
  "field.ticket-score.v1": verifyTicketScoreV1,
};

export class VerifiedRun {
  readonly isRecorded: boolean;
  constructor(readonly manifest: JsonObject, private readonly contents: Map<string, Buffer>, readonly manifestSha256: string) { this.isRecorded = manifest.schema === "field.recorded-run.v1"; }
  read(path: string): Buffer {
    const body = this.contents.get(path);
    if (!body) throw new Error("Unlisted replay file");
    return Buffer.from(body);
  }
  events(): JsonObject[] { return structuredClone(this.manifest.payload.trace.events); }
}

export function verify(manifestPath: string, releaseOrOptions?: string | VerifyOptions): VerifiedRun {
  const options: VerifyOptions = typeof releaseOrOptions === "string" ? { releasePath: releaseOrOptions } : releaseOrOptions ?? {};
  const releasePath = options.releasePath ?? resolve(dirname(manifestPath), "release.json");
  if (lstatSync(manifestPath).isSymbolicLink() || lstatSync(releasePath).isSymbolicLink()) throw new Error("Symlink root");
  const root = resolve(dirname(manifestPath));
  if (resolve(dirname(releasePath)) !== root) throw new Error("Release outside bundle");
  const bytes = readFileSync(manifestPath);
  const manifest = parseJson(bytes);
  const release = parseJson(readFileSync(releasePath));
  validateRun(manifest);
  validate(release, "recorded-release.v1.json");
  if (canonical(release.manifest) !== canonical({ path: basename(manifestPath), bytes: bytes.length, sha256: digest(bytes) })) throw new Error("Release mismatch");
  const inventory = manifest.files.map((f: JsonObject) => ({ path: f.path, bytes: f.bytes, sha256: f.sha256 }));
  if (canonical(inventory) !== canonical(release.files)) throw new Error("Inventory mismatch");
  const contents = new Map<string, Buffer>();
  const graph = new Map<string, Set<string>>();
  for (const entry of manifest.files) {
    if (contents.has(entry.path) || [basename(manifestPath), basename(releasePath)].includes(entry.path)) throw new Error("Duplicate file");
    const data = readFileSync(safePath(root, entry.path));
    if (data.length !== entry.bytes || digest(data) !== entry.sha256 || basename(entry.path, extname(entry.path)) !== entry.sha256) throw new Error("Payload mismatch");
    let refs = new Set<string>();
    if (entry.mime === "application/json") {
      const value = parseJson(data); rejectPrivate(value); refs = references(value);
    } else if (entry.mime.startsWith("text/")) rejectPrivate(new TextDecoder("utf-8", { fatal: true }).decode(data));
    if (canonical([...refs].sort()) !== canonical([...entry.references].sort())) throw new Error("Reference inventory mismatch");
    graph.set(entry.path, refs); contents.set(entry.path, data);
  }
  const active = new Set<string>(), visited = new Set<string>();
  function visit(path: string): void {
    if (!graph.has(path) || active.has(path)) throw new Error("Missing or cyclic reference");
    if (visited.has(path)) return;
    active.add(path); graph.get(path)!.forEach(visit); active.delete(path); visited.add(path);
  }
  const body = { ...manifest }; delete body.files;
  references(body).forEach(visit);
  if (visited.size !== contents.size) throw new Error("Unreachable file");
  const pending = [...references(manifest.payload.input)], inspected = new Set<string>();
  while (pending.length) {
    const name = pending.pop()!;
    if (inspected.has(name)) continue;
    inspected.add(name);
    if (manifest.files.find((entry: JsonObject) => entry.path === name).mime === "application/json") rejectOracle(parseJson(contents.get(name)!));
    pending.push(...graph.get(name)!);
  }
  const methodId = manifest.evaluation.method as string;
  if (manifest.evaluation.aggregates.method !== methodId || manifest.provenance.scorer !== methodId) throw new Error("Method mismatch");
  if (canonical(manifest.payload.ticket_score) !== canonical(manifest.evaluation.raw)) throw new Error("Score mismatch");
  const customMethods = options.methods ?? {};
  for (const key of Object.keys(customMethods)) {
    if (Object.hasOwn(BUILTIN_METHODS, key)) throw new Error(`Cannot override built-in method: ${key}`);
  }
  const registry: Record<string, RecordedMethodPlugin> = { ...BUILTIN_METHODS, ...customMethods };
  const plugin = Object.hasOwn(registry, methodId) ? registry[methodId] : undefined;
  if (!plugin) throw new Error(`Unverified method: ${methodId}`);
  const pluginContents = new Map([...contents].map(([k, v]) => [k, Buffer.from(v)]));
  const computed = plugin(structuredClone(manifest), pluginContents);
  if (!computed || typeof computed !== "object" || canonical(computed) !== canonical(manifest.evaluation.aggregates)) throw new Error("Aggregate mismatch");
  if ("projection" in manifest.payload.trace) {
    const trace = parseJson(contents.get(manifest.payload.trace.projection.data.file)!);
    validate(trace, "trace.v1.json");
    if (canonical(trace.events) !== canonical(manifest.payload.trace.events)) throw new Error("Trace projection mismatch");
  }
  manifest.payload.trace.events.forEach((event: JsonObject, i: number) => { if (event.sequence !== i) throw new Error("Trace order mismatch"); });
  if (manifest.payload.output.state !== "completed" && !manifest.payload.output.error) throw new Error("Missing failure reason");
  return new VerifiedRun(structuredClone(manifest), contents, digest(bytes));
}

export interface SourcePayload { body: Buffer; mime: string; role: string }
export function writeBundle(directory: string, manifest: JsonObject, payloads: Record<string, SourcePayload>, options?: VerifyOptions): string {
  mkdirSync(directory, { recursive: true });
  const resolved = new Map<string, string>(), active = new Set<string>(), material = new Map<string, Buffer>();
  const entries: JsonObject[] = [];
  function replace(value: any): any {
    if (Array.isArray(value)) return value.map(replace);
    if (value && typeof value === "object") {
      if ("file" in value) { if (Object.keys(value).length !== 1) throw new Error("Malformed reference"); return { file: resolvePayload(value.file) }; }
      return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, replace(v)]));
    }
    return value;
  }
  function resolvePayload(name: string): string {
    if (resolved.has(name)) return resolved.get(name)!;
    if (active.has(name) || !Object.hasOwn(payloads, name)) throw new Error("Missing or cyclic payload");
    active.add(name);
    const source = payloads[name];
    const data = source.mime === "application/json" ? Buffer.from(canonical(replace(parseJson(source.body)))) : source.body;
    const suffix = source.mime === "application/json" ? ".json" : source.mime.startsWith("text/") ? ".txt" : ".bin";
    const path = `payload/${digest(data)}${suffix}`;
    if (material.has(path)) throw new Error("Duplicate payload bytes");
    const refs = source.mime === "application/json" ? [...references(parseJson(data))].sort() : [];
    entries.push({ path, role: source.role, mime: source.mime, bytes: data.length, sha256: digest(data), source_sha256: digest(source.body), projection: "field.projection.v1", references: refs });
    material.set(path, data); resolved.set(name, path); active.delete(name); return path;
  }
  const final = replace(structuredClone(manifest));
  if (resolved.size !== Object.keys(payloads).length) throw new Error("Unreferenced payload");
  final.files = entries.sort((a, b) => a.path < b.path ? -1 : 1);
  validateRun(final);
  const bytes = Buffer.from(canonical(final));
  material.set("manifest.json", bytes);
  material.set("release.json", Buffer.from(canonical({ schema: "field.recorded-release.v1", manifest: { path: "manifest.json", bytes: bytes.length, sha256: digest(bytes) }, files: final.files.map((f: JsonObject) => ({ path: f.path, bytes: f.bytes, sha256: f.sha256 })) })));
  for (const path of material.keys()) if (existsSync(safePath(directory, path))) throw new Error("Target exists");
  for (const [path, data] of material) { const target = safePath(directory, path); mkdirSync(dirname(target), { recursive: true }); writeFileSync(target, data, { flag: "wx" }); }
  const path = resolve(directory, "manifest.json"); verify(path, options); return path;
}
