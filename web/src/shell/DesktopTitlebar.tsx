import { Mark } from "../components/ui";

export interface DesktopBridge {
  platform: string;
  minimize: () => Promise<void>;
  maximize: () => Promise<void>;
  close: () => Promise<void>;
  selectDirectory: () => Promise<string | null>;
  retry: () => Promise<void>;
  openLogs: () => Promise<void>;
}
declare global { interface Window { granumDesktop?: DesktopBridge } }

export function DesktopTitlebar() {
  const desktop = window.granumDesktop;
  if (!desktop) return null;
  return <header className="desktop-titlebar"><span className="desktop-identity"><Mark size={19} /><span>Granum</span></span><span className="desktop-titlebar-caption">Data & model workspace</span><div className="desktop-window-controls">
    <button title="Minimize" aria-label="Minimize" onClick={() => void desktop.minimize()}><svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M1 6h10" /></svg></button>
    <button title="Maximize or restore" aria-label="Maximize or restore" onClick={() => void desktop.maximize()}><svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><rect x="1.5" y="1.5" width="9" height="9" /></svg></button>
    <button className="desktop-close" title="Close Granum" aria-label="Close Granum" onClick={() => void desktop.close()}><svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="m2 2 8 8M10 2l-8 8" /></svg></button>
  </div></header>;
}
