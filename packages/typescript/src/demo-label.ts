export type LabelKind = "synthetic" | "visitor" | "model" | "ci" | "ingestion";
export function labels(kind: LabelKind = "synthetic", options: { evidence?: boolean; example?: boolean } = {}): string[] {
  const result = ["Demo · fictional client"];
  if (kind === "visitor") return [...result, "Visitor-supplied text · processed temporarily"];
  result.push("Synthetic data");
  if (kind !== "synthetic") {
    const noun = { model: "model run", ci: "CI run", ingestion: "ingestion run" }[kind];
    if (!noun) throw new Error("Unknown label kind");
    result.push(`${options.example ? "Example" : options.evidence ? "Recorded" : "Planned"} ${noun}`);
  }
  return result;
}
/** Register in a browser explicitly; importing this module is safe during server rendering. */
export function registerDemoLabel(registry: CustomElementRegistry = customElements): void {
  if (registry.get("field-demo-label")) return;
  class DemoLabel extends HTMLElement {
    static observedAttributes = ["kind", "evidence", "example"];
    connectedCallback(): void { this.render(); }
    attributeChangedCallback(): void { this.render(); }
    private render(): void {
      const kind = (this.getAttribute("kind") ?? "synthetic") as LabelKind;
      this.textContent = labels(kind, { evidence: this.getAttribute("evidence") === "verified", example: this.hasAttribute("example") }).join(" · ");
      this.setAttribute("role", "note");
    }
  }
  registry.define("field-demo-label", DemoLabel);
}
