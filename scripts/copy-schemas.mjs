import { cpSync } from "node:fs";
cpSync("python/fieldkit/schemas", "dist/schemas", { recursive: true, force: false });
