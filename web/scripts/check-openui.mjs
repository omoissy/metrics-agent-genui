import fs from "node:fs";
import { createParser } from "@openuidev/lang-core";
import { openuiLibrary } from "@openuidev/react-ui/genui-lib";

const text = fs.readFileSync(0, "utf8");
const parser = createParser(openuiLibrary.toJSONSchema());
const result = parser.parse(text);
const errors = result.meta?.errors ?? [];
if (!result.root || errors.length) {
  console.error(JSON.stringify(errors, null, 2));
  process.exit(1);
}
