/**
 * Accès à distance : relie l'app à une adresse HTTPS publique via le relais OpenTunnel (opentunnel.xyz).
 *
 * Lancé par le backend avec Deno (déjà embarqué pour yt-dlp) :
 *   deno run … bridge.js <dossier d'identité> <port local> <nom de route>
 *   deno run … bridge.js <dossier d'identité> --remove
 *
 * Le chiffrement TLS se termine ici, sur le PC : le relais ne voit passer que des données chiffrées.
 * Dialogue avec le backend : une ligne JSON par événement sur stdout. La fermeture de stdin arrête le pont
 * (il ne survit donc jamais à l'app).
 */
import process from "node:process";
import { create, OpenTunnelStorage } from "@opentunnel/client";

const [dir, port, route] = process.argv.slice(2);
const emit = (msg) => process.stdout.write(`${JSON.stringify(msg)}\n`);

const client = create({ store: OpenTunnelStorage.xdg({ env: { XDG_DATA_HOME: dir }, home: dir }) });

function fail(error) {
  emit({ type: "error", code: error?.code ?? "", message: String(error?.message ?? error) });
  process.exit(1);
}

if (port === "--remove") {
  await client.tunnel.remove().catch(fail);
  emit({ type: "removed" });
  process.exit(0);
}

process.stdin.resume();
process.stdin.on("end", () => process.exit(0));
process.stdin.on("close", () => process.exit(0));

try {
  await client.tunnel.ensure({ onProgress: (stage) => emit({ type: "progress", stage }) });
  const connection = await client.tunnel.connect({
    routes: { [route]: `127.0.0.1:${port}` },
    onEvent: (e) => {
      // Les connexions de visiteurs ne sont pas remontées : inutile, et bavard
      if (e.type === "connected" || e.type === "disconnected" || e.type === "reconnecting" || e.type === "route-conflict") {
        emit({ type: e.type, reason: e.reason });
      }
    },
  });
  emit({ type: "ready", url: connection.urls[route] });
  await connection.closed;
  fail(new Error("Tunnel fermé"));
} catch (error) {
  fail(error);
}
