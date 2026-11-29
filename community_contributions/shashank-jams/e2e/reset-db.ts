import { mkdirSync, rmSync } from "node:fs";
import path from "node:path";

const database = process.env.RESUMESCREENER_DB;
if (!database) throw new Error("RESUMESCREENER_DB is not set");
mkdirSync(path.dirname(database), { recursive: true });
rmSync(database, { force: true });
