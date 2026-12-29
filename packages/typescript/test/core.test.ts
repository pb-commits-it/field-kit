import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { JSDOM } from "jsdom";
import { describe, expect, it } from "vitest";
import { canonical, parseJson } from "../src/common.js";
import { labels, registerDemoLabel } from "../src/demo-label.js";
import { checkText, checkCandidate } from "../src/name-check.js";
import { validate, verify, writeBundle, VerifiedRun } from "../src/recorded-run.js";
import { generate } from "../src/synthetic.js";

const fixtures = resolve("tests/fixtures");
describe("shared contracts", () => {
  it("matches the Python generator fixture byte for byte", () => {
    expect(canonical(generate(7))).toBe(readFileSync(join(fixtures, "synthetic-example.json"), "utf8"));
    expect(canonical(generate(8))).not.toBe(canonical(generate(7)));
    expect(() => generate(-1)).toThrow();
  });
  it("validates and replays the shared example bundle", () => {
    const run = verify(join(fixtures, "recorded-trace-example/manifest.json"));
    expect(run.isRecorded).toBe(false);
    expect(run.manifest.evaluation.aggregates.denominator).toBe(2);
    expect(run.events()[1].state).toBe("missing");
    expect(() => run.read("unlisted.txt")).toThrow();
    const malformed = structuredClone(run.manifest); malformed.extra = true;
    expect(() => validate(malformed, "recorded-run.v1.json")).toThrow();
  }, 20_000);
  it("writes a new equivalent bundle without replacing files", () => {
    const source = verify(join(fixtures, "recorded-trace-example/manifest.json"));
    const inputs = Object.fromEntries(source.manifest.files.map((entry: any) => [entry.path, { body: source.read(entry.path), mime: entry.mime, role: entry.role }]));
    const manifest = structuredClone(source.manifest); delete manifest.files;
    const directory = mkdtempSync(join(tmpdir(), "field-kit-writer-"));
    const path = writeBundle(directory, manifest, inputs);
    expect(verify(path).manifest.evaluation).toEqual(source.manifest.evaluation);
    expect(() => writeBundle(directory, manifest, inputs)).toThrow();
  });
  it("rejects duplicate keys, non-finite values and missing release receipts", () => {
    expect(() => parseJson('{"a":1,"a":2}')).toThrow();
    expect(() => parseJson('{"a":1e999}')).toThrow();
    expect(() => verify(join(fixtures, "recorded-trace-example/manifest.json"), join(fixtures, "absent.json"))).toThrow();
  });
  it("fails closed for missing and resembling test-only private policies", () => {
    const path = join(mkdtempSync(join(tmpdir(), "field-kit-names-")), "test-only.txt");
    expect(checkText("safe", path)).toBe(false);
    writeFileSync(path, "Test Quasar LLC\n");
    expect(checkText("fictional distributor example", path)).toBe(true);
    expect(checkText("test quazer", path)).toBe(true);
    expect(checkCandidate("TestQuazer", path)).toBe("review");
    expect(checkCandidate("TEST QUASAR", path)).toBe("fail");
    for (const text of ["Tést Quasar Incorporated", "TEST-QUASAR"]) expect(checkText(text, path)).toBe(false);
  });
  it("labels planned, example, captured and visitor inputs distinctly", () => {
    expect(labels("model").at(-1)).toBe("Planned model run");
    expect(labels("model", { example: true }).at(-1)).toBe("Example model run");
    expect(labels("model", { evidence: true }).at(-1)).toBe("Recorded model run");
    expect(labels("visitor")).not.toContain("Synthetic data");
  });
  it("renders a functional web component and responds to attribute changes", () => {
    const dom = new JSDOM("<!doctype html><body></body>");
    Object.assign(globalThis, { HTMLElement: dom.window.HTMLElement });
    registerDemoLabel(dom.window.customElements);
    const element = dom.window.document.createElement("field-demo-label");
    dom.window.document.body.append(element);
    expect(element.textContent).toContain("Demo · fictional client");
    element.setAttribute("kind", "visitor");
    expect(element.textContent).toContain("processed temporarily");
    expect(element.textContent).not.toContain("Synthetic data");
    dom.window.close();
  });
});

it("matches Python suffix, multi-token resemblance and Unicode fixtures", () => {
  const path = join(mkdtempSync(join(tmpdir(), "field-kit-name-parity-")), "test-only.txt");
  const cases = JSON.parse(readFileSync(join(fixtures, "name-modes.json"), "utf8"));
  for (const sample of cases) {
    writeFileSync(path, sample.policy + "\n");
    expect(checkText(sample.text, path)).toBe(sample.content);
    expect(checkCandidate(sample.candidate, path)).toBe(sample.decision);
  }
});

it("rejects example labels and dates that claim a recording", () => {
  const example = verify(join(fixtures, "recorded-trace-example/manifest.json"));
  expect(example.isRecorded).toBe(false);
  for (const change of [
    (m: any) => { m.labels.recorded = true; },
    (m: any) => { m.identity.recorded_at = "2026-12-18T00:00:00Z"; },
    (m: any) => { m.schema = "field.recorded-run.v1"; },
  ]) {
    const changed = structuredClone(example.manifest); change(changed);
    expect(() => validate(changed, "example-run.v1.json")).toThrow();
  }
  const contract = structuredClone(example.manifest);
  contract.schema = "field.recorded-run.v1";
  delete contract.labels.example; contract.labels.recorded = true;
  delete contract.identity.recorded_at_unavailable_reason; contract.identity.recorded_at = "2026-12-18T00:00:00Z";
  expect(() => validate(contract, "recorded-run.v1.json")).toThrow();
  contract.provenance.evidence_kind = "captured";
  validate(contract, "recorded-run.v1.json");
  expect(new VerifiedRun(contract, new Map(), "0".repeat(64)).isRecorded).toBe(true);
});

it("enforces method plugin registry, optional trace projection and string seeds in TypeScript", () => {
  const source = verify(join(fixtures, "recorded-trace-example/manifest.json"));
  const baseInputs = () => Object.fromEntries(source.manifest.files.map((entry: any) => [entry.path, { body: source.read(entry.path), mime: entry.mime, role: entry.role }]));

  // Omitted projection + string seed passes
  const noProjManifest = structuredClone(source.manifest);
  const traceFile = noProjManifest.payload.trace.projection.data.file;
  delete noProjManifest.payload.trace.projection;
  delete noProjManifest.files;
  noProjManifest.provenance.public_seed = "example-seed-v1";
  const inputsNoProj = baseInputs();
  delete inputsNoProj[traceFile];
  const dirNoProj = mkdtempSync(join(tmpdir(), "field-kit-noproj-"));
  const pathNoProj = writeBundle(dirNoProj, noProjManifest, inputsNoProj);
  expect(verify(pathNoProj).manifest.provenance.public_seed).toBe("example-seed-v1");

  // Invalid seed types rejected across both schemas
  const recordedTemplate = structuredClone(source.manifest);
  recordedTemplate.schema = "field.recorded-run.v1";
  delete recordedTemplate.labels.example;
  recordedTemplate.labels.recorded = true;
  delete recordedTemplate.identity.recorded_at_unavailable_reason;
  recordedTemplate.identity.recorded_at = "2026-12-18T00:00:00Z";
  recordedTemplate.provenance.evidence_kind = "captured";
  for (const invalidSeed of [true, false, 1.25, -1, null, "", "  ", "seed space", "\ufeffseed", "example-seed-v1\n", "\nexample-seed-v1", [], {}]) {
    const mExample = structuredClone(source.manifest);
    mExample.provenance.public_seed = invalidSeed;
    expect(() => validate(mExample, "example-run.v1.json")).toThrow();
    const mRecorded = structuredClone(recordedTemplate);
    mRecorded.provenance.public_seed = invalidSeed;
    expect(() => validate(mRecorded, "recorded-run.v1.json")).toThrow();
  }

  // Built-in method override rejected
  expect(() => verify(pathNoProj, { methods: { "field.ticket-score.v1": () => ({}) } })).toThrow(/Cannot override built-in method/);

  // Unregistered method fails closed; registered custom method passes; failing custom method fails; contents are isolated
  const customMethod = "example.custom-score.v1";
  const customManifest = structuredClone(noProjManifest);
  customManifest.evaluation.method = customMethod;
  customManifest.provenance.scorer = customMethod;
  customManifest.evaluation.aggregates = { denominator: 2, method: customMethod, passed: 1 };
  const dirMissing = mkdtempSync(join(tmpdir(), "field-kit-missing-method-"));
  expect(() => writeBundle(dirMissing, customManifest, structuredClone(inputsNoProj))).toThrow(/Unverified method/);
  const dirFailing = mkdtempSync(join(tmpdir(), "field-kit-failing-method-"));
  expect(() => writeBundle(dirFailing, customManifest, structuredClone(inputsNoProj), { methods: { [customMethod]: () => { throw new Error("bad"); } } })).toThrow();
  const dirCustomOk = mkdtempSync(join(tmpdir(), "field-kit-custom-ok-"));
  const pathCustomOk = writeBundle(dirCustomOk, customManifest, structuredClone(inputsNoProj), { methods: { [customMethod]: () => ({ denominator: 2, method: customMethod, passed: 1 }) } });
  expect(() => verify(pathCustomOk)).toThrow(/Unverified method/);

  const verifiedCustom = verify(pathCustomOk, {
    methods: {
      [customMethod]: (_m, pluginContents) => {
        const firstKey = pluginContents.keys().next().value!;
        pluginContents.get(firstKey)![0] ^= 0xff;
        (pluginContents as Map<string, Buffer>).set("injected.txt", Buffer.from("injected"));
        return { denominator: 2, method: customMethod, passed: 1 };
      },
    },
  });
  expect(verifiedCustom.manifest.evaluation.method).toBe(customMethod);
  expect(() => verifiedCustom.read("injected.txt")).toThrow(/Unlisted/);
  const firstEntry = verifiedCustom.manifest.files[0];
  expect(verifiedCustom.read(firstEntry.path).equals(source.read(firstEntry.path))).toBe(true);
});
