// Pont entre Claude Desktop et Clipdeck : reçoit les demandes de Claude (JSON-RPC, une par ligne) et les transmet
// à l'app ouverte sur ce même ordinateur. Aucune dépendance, aucun accès au reste du PC.
"use strict";
const fs = require("fs");
const http = require("http");
const path = require("path");
const readline = require("readline");

const SNAPSHOT = JSON.parse(fs.readFileSync(path.join(__dirname, "snapshot.json"), "utf8"));
const CLOSED = "Clipdeck n'est pas ouvert sur cet ordinateur. Demande à l'utilisateur de l'ouvrir, puis réessaie.";
const VERSIONS = ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"];

// L'adresse change si le port habituel est pris : l'app l'écrit à chaque démarrage
function connection() {
  try {
    return JSON.parse(fs.readFileSync(SNAPSHOT.connection_file, "utf8"));
  } catch (e) {
    return SNAPSHOT.connection;
  }
}

function request(method, route, body) {
  return new Promise((resolve, reject) => {
    const { url, token } = connection();
    const target = new URL(route, url);
    if (!["127.0.0.1", "localhost"].includes(target.hostname)) return reject(new Error("Adresse refusée"));
    const data = body === undefined ? null : Buffer.from(JSON.stringify(body));
    const headers = { "X-Clipdeck-Token": token };
    if (data) Object.assign(headers, { "Content-Type": "application/json", "Content-Length": data.length });
    const req = http.request(target, { method, headers, timeout: 170000 }, (res) => {
      const chunks = [];
      res.on("data", (c) => chunks.push(c));
      res.on("error", reject);
      res.on("end", () => {
        const text = Buffer.concat(chunks).toString("utf8");
        if (res.statusCode === 401) return reject(new Error("Connexion refusée : réinstalle l'extension depuis la page Claude de Clipdeck."));
        if (res.statusCode !== 200) return reject(new Error(`Clipdeck a répondu ${res.statusCode}`));
        try {
          resolve(JSON.parse(text));
        } catch (e) {
          reject(new Error("Réponse illisible de Clipdeck"));
        }
      });
    });
    req.on("timeout", () => req.destroy(new Error("Clipdeck met trop de temps à répondre")));
    req.on("error", (e) => reject(e.code === "ECONNREFUSED" ? new Error(CLOSED) : e));
    if (data) req.write(data);
    req.end();
  });
}

const methods = {
  async initialize(params) {
    const asked = params && params.protocolVersion;
    return {
      protocolVersion: VERSIONS.includes(asked) ? asked : "2025-06-18",
      capabilities: { tools: {}, prompts: {} },
      serverInfo: { name: "clipdeck", title: "Clipdeck", version: SNAPSHOT.version },
      instructions: SNAPSHOT.instructions,
    };
  },
  async ping() {
    return {};
  },
  async "tools/list"() {
    try {
      return { tools: (await request("GET", "/api/ai/tools")).tools };
    } catch (e) {
      return { tools: SNAPSHOT.tools }; // app fermée : la liste reste visible, l'appel dira de l'ouvrir
    }
  },
  async "tools/call"(params) {
    try {
      return await request("POST", "/api/ai/tools/" + encodeURIComponent(params.name), { arguments: params.arguments || {} });
    } catch (e) {
      return { content: [{ type: "text", text: e.message }], isError: true };
    }
  },
  async "prompts/list"() {
    return { prompts: SNAPSHOT.prompts.map(({ name, title, description }) => ({ name, title, description })) };
  },
  async "prompts/get"(params) {
    const p = SNAPSHOT.prompts.find((x) => x.name === params.name);
    if (!p) throw Object.assign(new Error("Consigne inconnue"), { code: -32602 });
    return { description: p.description, messages: [{ role: "user", content: { type: "text", text: p.text } }] };
  },
};

function send(message) {
  process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...message }) + "\n");
}

let running = 0;
let closed = false;
const leave = () => closed && running === 0 && process.stdout.write("", () => process.exit(0));

readline.createInterface({ input: process.stdin }).on("line", async (line) => {
  if (!line.trim()) return;
  let msg;
  try {
    msg = JSON.parse(line);
  } catch (e) {
    return send({ id: null, error: { code: -32700, message: "JSON invalide" } });
  }
  if (msg === null || typeof msg !== "object" || msg.id === undefined || msg.id === null || !msg.method) return; // notification : rien à répondre
  const fn = Object.prototype.hasOwnProperty.call(methods, msg.method) ? methods[msg.method] : null;
  if (!fn) return send({ id: msg.id, error: { code: -32601, message: "Méthode inconnue" } });
  running++;
  try {
    send({ id: msg.id, result: await fn(msg.params || {}) });
  } catch (e) {
    send({ id: msg.id, error: { code: e.code === -32602 ? -32602 : -32603, message: String(e.message || e) } });
  }
  running--;
  leave();
}).on("close", () => {
  closed = true;
  leave();
});
