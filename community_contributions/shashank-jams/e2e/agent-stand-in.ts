// A stand-in for the agent's service, so the end-to-end tests never reach the
// one `npm run dev` starts. It records each call; GET /calls lists them.
import { createServer } from "node:http";

const calls: string[] = [];

createServer((request, response) => {
  if (request.method === "GET") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(request.url === "/calls" ? calls : "ok"));
    return;
  }
  calls.push(`${request.method ?? ""} ${request.url ?? ""}`);
  response.writeHead(202, { "Content-Type": "application/json" });
  response.end("{}");
}).listen(8112, "127.0.0.1");
