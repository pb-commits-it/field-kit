import { cpSync, existsSync, mkdirSync, mkdtempSync, renameSync } from "node:fs";
import { join } from "node:path";

// Retain the prior generated directory outside the package; never reuse stale schemas.
if (existsSync("dist/schemas")) {
  mkdirSync(".build/schema-archives", { recursive: true });
  const archive = mkdtempSync(".build/schema-archives/build-");
  renameSync("dist/schemas", join(archive, "schemas"));
}
cpSync("python/fieldkit/schemas", "dist/schemas", { recursive: true, errorOnExist: true });
