import { Check, Copy, Globe, Loader2, Plus, Power, RefreshCw, ShieldCheck, Smartphone, Trash2, Wifi, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import type { RemoteMode, RemotePairing, RemoteStatus } from "../types";

const MODES: { value: RemoteMode; title: string; text: string; icon: typeof Wifi }[] = [
  { value: "off", title: "Désactivé", text: "Aucun accès", icon: Power },
  { value: "lan", title: "Wi-Fi", text: "À la maison", icon: Wifi },
  { value: "remote", title: "Partout", text: "Wi-Fi et 4G / 5G", icon: Globe },
];

const STAGES: Record<string, string> = {
  "creating-tunnel": "Création de ton adresse…",
  "generating-key": "Création de la clé de chiffrement…",
  "generating-csr": "Création de la clé de chiffrement…",
  "requesting-certificate": "Demande du certificat HTTPS…",
  "resuming-certificate": "Demande du certificat HTTPS…",
  "waiting-certificate": "Attente du certificat HTTPS (environ 30 s la première fois)…",
};

function ago(ts: number) {
  const s = Date.now() / 1000 - ts;
  if (s < 90) return "actif à l'instant";
  if (s < 3600) return `vu il y a ${Math.round(s / 60)} min`;
  if (s < 86400) return `vu il y a ${Math.round(s / 3600)} h`;
  return `vu il y a ${Math.round(s / 86400)} j`;
}

/** Réglage de l'accès depuis un téléphone : mode, appairage par QR code, appareils connectés */
export default function RemoteDialog({ onClose }: { onClose: () => void }) {
  const { notify, confirm } = useApp();
  const [st, setSt] = useState<RemoteStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<RemoteMode | "reset" | null>(null);
  const [pair, setPair] = useState<RemotePairing | null>(null);
  const [left, setLeft] = useState(0);
  const [copied, setCopied] = useState(false);
  const [host, setHost] = useState("");
  const devices = useRef<number | null>(null);

  const apply = useCallback(
    (s: RemoteStatus) => {
      if (devices.current !== null && s.devices.length > devices.current) {
        setPair(null);
        notify(`${s.devices[s.devices.length - 1].name} connecté`, "success");
      }
      devices.current = s.devices.length;
      setSt(s);
    },
    [notify],
  );

  useEffect(() => {
    let alive = true;
    const tick = () =>
      api.remote
        .status()
        .then((s) => alive && apply(s))
        .catch((e: Error) => alive && setError(e.message));
    tick();
    const id = window.setInterval(tick, 1500);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, [apply]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && document.querySelectorAll(".dialog-backdrop").length === 1 && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const newPair = useCallback(async () => {
    setError(null);
    try {
      setPair(await api.remote.pair(host.trim() || undefined));
    } catch (e) {
      setError((e as Error).message);
    }
  }, [host]);

  // Premier téléphone : le QR code s'affiche dès que l'accès est prêt
  const ready = st?.state === "online" && (st.mode === "remote" || !!st.lan_ip);
  const first = st?.devices.length === 0;
  useEffect(() => {
    if (ready && first && !pair && !busy && !error) newPair();
  }, [ready, first, pair, busy, error, newPair]);

  useEffect(() => {
    if (!pair) return;
    const tick = () => setLeft(Math.max(0, Math.round(pair.expires_at - Date.now() / 1000)));
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [pair]);

  const setMode = async (mode: RemoteMode) => {
    if (busy || st?.mode === mode) return;
    setBusy(mode);
    setPair(null);
    setError(null);
    try {
      apply(await api.remote.setMode(mode));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const revoke = async (id: string, name: string) => {
    if (!(await confirm(`Déconnecter ${name} ?`, "Il faudra scanner un nouveau QR code pour le reconnecter.", true, "Déconnecter"))) return;
    try {
      apply(await api.remote.revoke(id));
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const reset = async () => {
    const ok = await confirm("Changer d'adresse ?", "L'adresse actuelle cessera de fonctionner et tous les téléphones seront déconnectés.", true, "Changer");
    if (!ok) return;
    setBusy("reset");
    setPair(null);
    try {
      apply(await api.remote.reset());
    } catch (e) {
      notify((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };

  const copy = async () => {
    if (!pair) return;
    await navigator.clipboard.writeText(pair.url);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  const mode = busy && busy !== "reset" ? busy : st?.mode;
  const expired = !!pair && left <= 0;

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog share-dialog" role="dialog" aria-label="Contrôler depuis le téléphone">
        <div className="export-head">
          <div>
            <div className="dialog-title row">
              <Smartphone size={16} /> Contrôler depuis le téléphone
            </div>
            <div className="hint">Ce PC fait le travail : laisse-le allumé, avec Clipdeck ouvert.</div>
          </div>
          <button type="button" className="icon-btn" title="Fermer (Échap)" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="remote-modes" role="radiogroup" aria-label="Accès">
          {MODES.map((m) => (
            <button
              key={m.value}
              role="radio"
              aria-checked={mode === m.value}
              className={`format-card ${mode === m.value ? "active" : ""}`}
              disabled={!st || !!busy || (m.value === "remote" && !st.remote_available)}
              onClick={() => setMode(m.value)}
            >
              {busy === m.value ? <Loader2 size={18} className="spin" /> : <m.icon size={18} />}
              <span className="grow">
                <b>{m.title}</b>
                <small>{m.text}</small>
              </span>
            </button>
          ))}
        </div>

        {(error || st?.error) && <p className="remote-error" role="alert">{error || st?.error}</p>}

        {st && st.mode !== "off" && !busy && (
          <div className="share-body remote-body">
            {st.state === "starting" ? (
              <div className="share-error">
                <Loader2 size={20} className="spin" />
                <p className="hint">{STAGES[st.stage] ?? "Connexion au relais…"}</p>
              </div>
            ) : st.state !== "online" ? (
              <div className="share-error">
                <Loader2 size={20} className="spin" />
                <p className="hint">Reconnexion…</p>
              </div>
            ) : pair ? (
              <>
                <div className="share-qr-col">
                  <div className={`share-qr ${expired ? "expired" : ""}`} dangerouslySetInnerHTML={{ __html: pair.qr_svg }} />
                  <div className="share-timer">
                    {expired ? (
                      <button className="btn sm" onClick={newPair}>Code expiré · en créer un autre</button>
                    ) : (
                      <>Valable {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</>
                    )}
                  </div>
                </div>
                <div className="share-steps">
                  <ol>
                    {st.mode === "lan" && <li>Connecte le téléphone au <b>même Wi-Fi</b>.</li>}
                    <li>Scanne le QR code avec l'appareil photo.</li>
                    <li>Touche <b>Connecter</b>.</li>
                    <li>Pour l'avoir comme une app : menu de partage, puis <b>Sur l'écran d'accueil</b>.</li>
                  </ol>
                  <div className="remote-code">
                    <span className="hint">Si le téléphone demande un code</span>
                    <b>{expired ? "—" : pair.code}</b>
                  </div>
                  <div className="share-url">
                    <code className="ellipsis" title={pair.base}>{pair.base}</code>
                    <button className="icon-btn" title="Copier le lien de connexion" onClick={copy}>
                      {copied ? <Check size={14} /> : <Copy size={14} />}
                    </button>
                  </div>
                </div>
              </>
            ) : st.mode === "lan" && !st.lan_ip ? (
              <form
                className="share-host-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  newPair();
                }}
              >
                <b>Adresse de ce PC sur le Wi-Fi</b>
                <p className="hint">Elle n'a pas pu être détectée. Tu la trouves dans les réglages Wi-Fi du PC.</p>
                <div className="row" style={{ width: "100%" }}>
                  <input autoFocus placeholder="ex. 192.168.1.24" value={host} onChange={(e) => setHost(e.target.value)} />
                  <button className="btn primary" disabled={!host.trim()}>Valider</button>
                </div>
              </form>
            ) : (
              <div className="share-error" style={{ minHeight: 0 }}>
                <button className="btn" onClick={newPair}>
                  <Plus size={14} /> Connecter un autre téléphone
                </button>
              </div>
            )}
          </div>
        )}

        {busy === "reset" && (
          <div className="share-body remote-body">
            <div className="share-error"><Loader2 size={20} className="spin" /></div>
          </div>
        )}

        {st && st.devices.length > 0 && (
          <div className="remote-devices">
            <div className="label">Téléphones connectés</div>
            {st.devices.map((d) => (
              <div key={d.id} className="remote-device">
                <Smartphone size={15} className="dim" />
                <span className="grow ellipsis">{d.name}</span>
                <span className="hint">{ago(d.last_seen)}</span>
                <button className="icon-btn danger" title={`Déconnecter ${d.name}`} onClick={() => revoke(d.id, d.name)}>
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </div>
        )}

        <div className="share-foot">
          <ShieldCheck size={14} />
          <span className="grow">
            {st?.mode === "remote"
              ? "Connexion chiffrée jusqu'à ce PC : le relais OpenTunnel ne peut pas lire tes données. Seuls les téléphones connectés ici ont accès."
              : st?.mode === "lan"
                ? "Seuls les téléphones connectés ici ont accès. La connexion n'est pas chiffrée : sur un Wi-Fi public, choisis « Partout »."
                : "Rien n'est accessible tant que tu n'as pas choisi un mode."}
          </span>
          {st?.mode === "remote" && (
            <button className="btn ghost sm" onClick={reset} disabled={!!busy}>
              <RefreshCw size={12} /> Changer d'adresse
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
