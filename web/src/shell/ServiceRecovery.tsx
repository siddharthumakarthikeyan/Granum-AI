import { useState } from "react";
import { Icon, Mark } from "../components/ui";

export function ServiceRecovery({ error, retry }: { error: string | null; retry: () => Promise<void> }) {
  const [connecting, setConnecting] = useState(false);
  const [retryError, setRetryError] = useState("");
  const reconnect = async () => {
    setConnecting(true);
    setRetryError("");
    try { if (window.granumDesktop) await window.granumDesktop.retry(); await retry(); }
    catch (failure) { setRetryError(failure instanceof Error ? failure.message : "Could not reconnect."); }
    finally { setConnecting(false); }
  };
  return <div className="app-offline"><section className="service-recovery" aria-labelledby="recovery-title">
    <span className="recovery-mark"><Mark size={40} /></span><span className="dashboard-eyebrow">GRANUM WORKSPACE</span>
    <h1 id="recovery-title">Let's get you reconnected.</h1><p>Granum cannot reach the workspace service. {window.granumDesktop ? "Reconnect to start the local engine and reopen your workspace." : "Retry the connection once the service is running."}</p>
    <button className="button primary" disabled={connecting} onClick={() => void reconnect()}><Icon name="refresh" />{connecting ? "Reconnecting…" : "Reconnect to workspace"}</button>
    <span className="recovery-status" role="status">{connecting ? "Checking the workspace connection…" : "Your saved projects remain on disk."}</span>
    <details><summary>Connection details and terminal setup</summary><p role="alert">{retryError || error || "The service did not respond."}</p><p>If you manage Granum from a terminal, start the service with:</p><pre className="code-block">granum open --no-window</pre><p>For a shared workspace, check the service address with your administrator.</p></details>
  </section></div>;
}
