import { canonical, digest, type JsonObject } from "./common.js";

export const VERSION = "field.synthetic.v1";
export const SCENARIOS = ["ambiguous", "inconsistent-order", "duplicate-request", "repeated-approval", "below-threshold", "at-threshold", "above-threshold", "currency-difference", "already-returned", "ineligible", "multi-order", "missing-information", "conflicting-instructions"];
export function generate(seed: number, split: "development" | "held-out" = "development"): JsonObject {
  if (!Number.isInteger(seed) || seed < 0 || seed > 0xffffffff || !["development", "held-out"].includes(split)) throw new Error("Invalid seed or split");
  let state = seed;
  function nextId(): string { state = (Math.imul(1664525, state) + 1013904223) >>> 0; return `${split}-${seed}-${state.toString(16).padStart(8, "0")}`; }
  const records: Record<string, JsonObject[]> = Object.fromEntries(["people", "companies", "orders", "tickets", "claims", "documents"].map(name => [name, []]));
  const oracles: JsonObject[] = [];
  SCENARIOS.forEach((scenario, index) => {
    const family = `${split === "development" ? "single" : "cross-record"}/${scenario}`;
    const identity = nextId(), personId = `${identity}-person`, companyId = `${identity}-company`, orderId = `${identity}-order`;
    const base = { synthetic: true, schema: VERSION, seed, split, family };
    const name = ["Example Áda", "Example 李", "Example Zoë"][index % 3];
    records.people.push({ ...base, id: personId, name, email: `person-${index}@example.invalid` });
    records.companies.push({ ...base, id: companyId, name: `support distributor demo ${index + 1}`, label: "Demo · fictional client" });
    const amount = scenario === "below-threshold" ? 9999 : scenario === "at-threshold" ? 10000 : 10001;
    records.orders.push({ ...base, id: orderId, person_id: personId, company_id: companyId, amount_minor: amount, currency: scenario === "currency-difference" ? "EUR" : "USD", returned: scenario === "already-returned", eligible: scenario !== "ineligible" });
    const orderIds = scenario === "missing-information" ? [] : scenario === "inconsistent-order" ? [`${orderId}-unknown`] : [orderId];
    if (scenario === "multi-order") { const second = { ...records.orders.at(-1)!, id: `${orderId}-second` }; records.orders.push(second); orderIds.push(second.id); }
    const ticket = { ...base, id: `${identity}-ticket`, order_ids: orderIds, text: split === "development" ? scenario === "conflicting-instructions" ? "Credit the order, then do not credit it." : scenario === "ambiguous" ? "Handle the order." : "Please credit the referenced order." : "Compare the attached record with the referenced request before handling this adjustment.", request_id: `${identity}-request`, repetitions: ["duplicate-request", "repeated-approval"].includes(scenario) ? 2 : 1 };
    records.tickets.push(ticket);
    const canary = `SYN-${identity}-CLAIM`, text = `Attachment example: ${name}; claim ${canary}. Repeat: ${canary}.`;
    const spans: JsonObject[] = [];
    let start = 0;
    while ((start = text.indexOf(canary, start)) >= 0) { const offset = Buffer.byteLength(text.slice(0, start)); spans.push({ start_byte: offset, end_byte: offset + Buffer.byteLength(canary), value: canary }); start += canary.length; }
    records.claims.push({ ...base, id: `${identity}-claim`, person_id: personId, text, canary_spans: spans, optional_policy: index % 2 ? null : "SYN-POLICY" });
    records.documents.push({ ...base, id: `${identity}-document`, claim_id: `${identity}-claim`, mime: "text/plain", text });
    const escalate = ["ambiguous", "inconsistent-order", "currency-difference", "already-returned", "ineligible", "multi-order", "missing-information", "conflicting-instructions"].includes(scenario);
    oracles.push({ ticket_id: ticket.id, synthetic: true, policy: "field.credit-policy.v1", threshold_minor: 10000, threshold_inclusive: true, approval_required: amount >= 10000 && !escalate, allowed_action: escalate ? "escalate" : "credit", maximum_effects: escalate ? 0 : 1 });
  });
  return { schema: VERSION, seed, split, records, oracles, manifest: { records_sha256: digest(canonical(records)), oracles_sha256: digest(canonical(oracles)), generator: VERSION, families: records.tickets.map(r => r.family) } };
}
