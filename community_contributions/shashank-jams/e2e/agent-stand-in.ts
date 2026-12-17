// A stand-in for the agent's service, so the end-to-end tests never reach the
// one `npm run dev` starts. It records each call, with its body; GET /calls lists
// them. POST /down makes it drop every dispatch start, as a service that isn't
// running would, and POST /up undoes that.
import { createServer } from "node:http";

const calls: string[] = [];
let down = false;

createServer((request, response) => {
  if (request.method === "GET") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(request.url === "/calls" ? calls : "ok"));
    return;
  }
  if (request.url === "/down" || request.url === "/up") {
    down = request.url === "/down";
    response.writeHead(204).end();
    return;
  }
  if (down && request.url === "/api/dispatches") {
    request.socket.destroy();
    return;
  }
  let body = "";
  request.on("data", (chunk: Buffer) => {
    body += chunk.toString();
  });
  request.on("end", () => {
    calls.push(`${request.method ?? ""} ${request.url ?? ""} ${body}`.trim());
    response.writeHead(202, { "Content-Type": "application/json" });
    response.end(body || "{}");
  });
}).listen(8112, "127.0.0.1");
