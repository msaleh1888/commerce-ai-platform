import { spawnSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import process from "node:process";


const command = process.argv[2];
if (command !== "build" && command !== "start") {
  throw new Error("Expected Next command 'build' or 'start'.");
}

const nextBin = path.resolve("node_modules", "next", "dist", "bin", "next");
const nextEnvPath = path.resolve("next-env.d.ts");
const nextEnvBeforeBuild = readFileSync(nextEnvPath, "utf8");
let exitStatus = 1;

try {
  const result = spawnSync(process.execPath, [nextBin, command], {
    env: { ...process.env, NEXT_DIST_DIR: ".next-build" },
    stdio: "inherit",
  });
  exitStatus = result.status ?? 1;
} finally {
  writeFileSync(nextEnvPath, nextEnvBeforeBuild);
}

process.exit(exitStatus);
