// node run_workflow.mjs <file.js> <function> <json input> [blockframe folder]: runs one old-app workflow function.
import fs from "fs"; import vm from "vm"; import path from "path";
const [file, fn, input, folder] = process.argv.slice(2);
const src = fs.readFileSync(file, "utf8").replace(".pragma library", "");
const ctx = {}; vm.createContext(ctx); vm.runInContext(src, ctx);
const read = (rel) => { try { return fs.readFileSync(path.join(folder || "/nonexistent", rel), "utf8"); } catch { return ""; } };
process.stdout.write(ctx[fn](JSON.parse(input), read));
