import { TrueForge } from "@truefoundry/trueforge-sdk";
import fs from "node:fs";

const baseUrl = process.env.TRUEFORGE_BASE_URL || "http://localhost:8790";
const model = process.env.TRUEFORGE_MODEL_NAME;
if (!model) {
  console.error("Set TRUEFORGE_MODEL_NAME to an exact model configured in TrueForge Settings → Models.");
  process.exit(2);
}
const spec = JSON.parse(fs.readFileSync(new URL("./agent-spec.json", import.meta.url), "utf8"));
spec.manifest.model.name = model;
const client = new TrueForge({ baseUrl, token: process.env.TRUEFORGE_TOKEN });
try {
  const { data } = await client.agents.create({
    name: spec.name,
    description: spec.description,
    manifest: spec.manifest
  });
  console.log(JSON.stringify({ status: "created", id: data.id, name: data.name, baseUrl }, null, 2));
} catch (error) {
  console.error("Agent creation failed. Check TrueForge is running, the model is configured, and the MCP connector is named exactly 'payguard-x'.");
  console.error(error?.message || String(error));
  process.exit(1);
}
