import fs from "node:fs";
import { openuiLibrary, openuiPromptOptions } from "@openuidev/react-ui/genui-lib";

const prompt = openuiLibrary.prompt(openuiPromptOptions);
const target = process.argv[2];
if (target) {
  fs.writeFileSync(target, prompt);
} else {
  process.stdout.write(prompt);
}
