import { Check, Copy, Loader2, Pencil, Share2, ShieldCheck, Smartphone, Wifi, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { useSystem } from "../system";
import type { ShareInfo } from "../types";

const HOST_KEY = "clipdeck.lanHost";
const isMac = /Mac/i.test(navigator.platform || navigator.userAgent);

export interface ShareTarget {
  clipIds?: number[];
  projectId?: number;
  montageId?: number;
}

function fmtSize(n: number) {
  return n >= 1_048_576 ? `${(n / 1_048_576).toFixed(1)} Mo` : `${Math.max(1, Math.round(n / 1024))} Ko`;
}

/**
 * Envoi sur mobile :
 *  - QR code → lien temporaire vers ce PC sur le Wi-Fi (tous téléphones, Mac et Windows) ;
 *  - partage système du navigateur quand il existe (AirDrop sur Mac, Partage à proximité sur Windows).
 * Le partage est arrêté à la fermeture de la fenêtre ou à l'expiration.
 */
export default function ShareDialog({ target, onClose }: { target: ShareTarget; onClose: () => void }) {
  const { notify } = useApp();
  const [host, setHost] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [share, setShare] = useState<ShareInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [left, setLeft] = useState(0);
  const [downloads, setDownloads] = useState(0);
  const [copied, setCopied] = useState(false);
  const [nonce, setNonce] = useState(0);
  const [files, setFiles] = useState<File[] | null>(null);
  const tokenRef = useRef<string | null>(null);
  const sys = useSystem();

  // Adresse du PC : celle saisie précédemment, sinon celle détectée au démarrage (start.ps1 / start.sh)
  useEffect(() => {
    const saved = localStorage.getItem(HOST_KEY);
    Promise.all([api.share.config(), api.system.info().catch(() => ({ desktop: false }))])
      .then(([c, info]) => {
        // App installée : l'IP détectée (le Wi-Fi peut changer) prime sur une saisie précédente
        const h = info.desktop ? c.lan_ip || saved : saved || c.lan_ip;
        setHost(h);
        if (!h) setEditing(true);
      })
      .catch(() => {
        setHost(saved);
        if (!saved) setEditing(true);
      });
  }, []);

  // (Re)crée le partage quand l'adresse est connue ; l'ancien est arrêté
  useEffect(() => {
    if (!host || editing) return;
    let cancelled = false;
    setError(null);
    setShare(null);
    setFiles(null);
    setDownloads(0);
    api.share
      .create({ clip_ids: target.clipIds, project_id: target.projectId, montage_id: target.montageId, host })
      .then((s) => {
        if (cancelled) {
          api.share.revoke(s.token).catch(() => {});
          return;
        }
        if (tokenRef.current) api.share.revoke(tokenRef.current).catch(() => {});
        tokenRef.current = s.token;
        setShare(s);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [host, editing, nonce, target.clipIds, target.projectId]);

  // Arrêt du partage à la fermeture
  useEffect(
    () => () => {
      if (tokenRef.current) api.share.revoke(tokenRef.current).catch(() => {});
    },
    [],
  );

  // Compte à rebours + nombre de téléchargements
  useEffect(() => {
    if (!share) return;
    const tick = () => setLeft(Math.max(0, Math.round(share.expires_at - Date.now() / 1000)));
    tick();
    const t1 = setInterval(tick, 1000);
    const t2 = setInterval(() => {
      api.share
        .status(share.token)
        .then((s) => setDownloads(s.downloads))
        .catch(() => setLeft(0));
    }, 2500);
    return () => {
      clearInterval(t1);
      clearInterval(t2);
    };
  }, [share]);

  // Partage système (AirDrop…) : les fichiers sont préchargés, car le navigateur exige
  // que navigator.share soit appelé immédiatement après le clic
  useEffect(() => {
    if (!share || sys.desktop || typeof navigator.canShare !== "function") return;
    const total = share.files.reduce((s, f) => s + f.size, 0);
    if (total > 400 * 1_048_576 || share.files.some((f) => !f.local_url)) return;
    let cancelled = false;
    Promise.all(
      share.files.map(async (f) => {
        const blob = await fetch(f.local_url!).then((r) => r.blob());
        return new File([blob], f.name, { type: "video/mp4" });
      }),
    )
      .then((list) => {
        if (!cancelled && navigator.canShare({ files: list })) setFiles(list);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [share, sys.desktop]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !document.querySelector(".select-menu") && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const saveHost = (e: FormEvent) => {
    e.preventDefault();
    const h = draft.trim();
    if (!h) return;
    localStorage.setItem(HOST_KEY, h);
    setHost(h);
    setEditing(false);
  };

  const systemShare = async () => {
    if (!files) return;
    try {
      await navigator.share({ files, title: share?.title });
    } catch (e) {
      if ((e as Error).name !== "AbortError") notify("Le partage système a échoué : utilise le QR code.", "error");
    }
  };

  const nativeAirdrop = async () => {
    try {
      const r = await api.system.airdrop({ clip_ids: target.clipIds, project_id: target.projectId });
      notify(`AirDrop ouvert pour ${r.count} fichier${r.count > 1 ? "s" : ""}`, "success");
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const copy = async () => {
    if (!share) return;
    await navigator.clipboard.writeText(share.url);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const expired = share && left <= 0;
  const total = share?.files.reduce((s, f) => s + f.size, 0) ?? 0;

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog share-dialog">
        <div className="export-head">
          <div>
            <div className="dialog-title row">
              <Smartphone size={16} /> Envoyer sur mobile
            </div>
            <div className="hint">{share ? `${share.title} · ${share.files.length} fichier${share.files.length > 1 ? "s" : ""} · ${fmtSize(total)}` : "Préparation du partage…"}</div>
          </div>
          <button type="button" className="icon-btn" title="Fermer et arrêter le partage (Échap)" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="share-body">
          {editing ? (
            <form className="share-host-form" onSubmit={saveHost}>
              <Wifi size={22} className="dim" />
              <b>Adresse de ce {isMac ? "Mac" : "PC"} sur le Wi-Fi</b>
              <p className="hint">
                Le téléphone se connecte à cette adresse.{" "}
                {sys.desktop ? (
                  "Elle n'a pas pu être détectée automatiquement (es-tu connecté au Wi-Fi ?). "
                ) : (
                  <>
                    Elle est détectée automatiquement si l'app est lancée avec <code>{isMac ? "./start.sh" : ".\\start.ps1"}</code>.{" "}
                  </>
                )}
                Sinon, trouve-la dans{" "}
                {isMac ? "Réglages système → Wi-Fi → Détails (Adresse IP)" : <>l'invite de commande : <code>ipconfig</code> (Adresse IPv4)</>}.
              </p>
              <div className="row" style={{ width: "100%" }}>
                <input autoFocus placeholder="ex. 192.168.1.24" value={draft} onChange={(e) => setDraft(e.target.value)} />
                <button className="btn primary" disabled={!draft.trim()}>Valider</button>
              </div>
            </form>
          ) : error ? (
            <div className="share-error">
              <b>Partage impossible</b>
              <p className="hint">{error}</p>
            </div>
          ) : !share ? (
            <div className="share-error">
              <Loader2 size={20} className="spin" />
            </div>
          ) : (
            <>
              <div className="share-qr-col">
                <div className={`share-qr ${expired ? "expired" : ""}`} dangerouslySetInnerHTML={{ __html: share.qr_svg }} />
                <div className="share-timer">
                  {expired ? (
                    <button className="btn sm" onClick={() => setNonce((n) => n + 1)}>Lien expiré · générer un nouveau</button>
                  ) : (
                    <>
                      Valable {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}
                      {downloads > 0 && <span className="badge accent">{downloads} téléchargé{downloads > 1 ? "s" : ""}</span>}
                    </>
                  )}
                </div>
              </div>
              <div className="share-steps">
                <ol>
                  <li>Connecte le téléphone au <b>même Wi-Fi</b> que ce {isMac ? "Mac" : "PC"}.</li>
                  <li>Scanne le QR code avec l'appareil photo.</li>
                  <li>Touche <b>Télécharger</b> sur la page qui s'ouvre.</li>
                </ol>
                {sys.airdrop && (
                  <button className="btn block" onClick={nativeAirdrop}>
                    <Share2 size={14} /> Envoyer par AirDrop
                  </button>
                )}
                {files && (
                  <button className="btn block" onClick={systemShare}>
                    <Share2 size={14} /> {isMac ? "AirDrop / Partager…" : "Partager avec le système…"}
                  </button>
                )}
                <div className="share-url">
                  <code className="ellipsis" title={share.url}>{share.url}</code>
                  <button className="icon-btn" title="Copier le lien" onClick={copy}>
                    {copied ? <Check size={14} /> : <Copy size={14} />}
                  </button>
                </div>
                <div className="share-host">
                  <span className="hint">
                    Adresse du {isMac ? "Mac" : "PC"} : <b>{host}</b>
                  </span>
                  <button
                    className="btn ghost sm"
                    onClick={() => {
                      setDraft(host ?? "");
                      setEditing(true);
                    }}
                  >
                    <Pencil size={12} /> Modifier
                  </button>
                </div>
              </div>
            </>
          )}
        </div>

        <div className="share-foot">
          <ShieldCheck size={14} />
          <span>
            Lien privé, en lecture seule, limité à ces fichiers. Accessible uniquement sur ton réseau local, il s'arrête dès que
            tu fermes cette fenêtre.
          </span>
        </div>
      </div>
    </div>
  );
}
