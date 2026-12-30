import { ButtonItem, PanelSection, PanelSectionRow } from "@decky/ui";
import { fetchNoCors } from "@decky/api";
import { useEffect, useState } from "react";
import { version as installed } from "../../package.json";
import { t } from "../lib/i18n";
import { subscribeToProgress } from "../lib/jobNotifier";
import { isNewer, readTestVersion } from "../lib/testVersion";

const LATEST_URL = "https://github.com/akrueger90/CopyDeck/releases/download/test/latest.json";
const PLUGIN_NAME = "CopyDeck";
const INSTALL_TYPE_UPDATE = 2;

/** Decky's own connection to its backend. Not part of its plugin API, so it may be missing. */
type DeckyBackend = { call(route: string, ...args: unknown[]): Promise<void> };

/** Only in the test version: looks for a newer one and has Decky ask whether to install it. */
export function TestVersionUpdate() {
  const [checking, setChecking] = useState(false);
  const [status, setStatus] = useState("");
  // Installing restarts the backend, which would interrupt a copy or a move
  const [copying, setCopying] = useState(false);
  useEffect(() => subscribeToProgress((state) => setCopying(state.is_copying)), []);

  const update = async () => {
    setChecking(true);
    setStatus("");
    try {
      const response = await fetchNoCors(LATEST_URL);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const latest = readTestVersion(await response.json());
      if (!isNewer(latest.version, installed)) {
        setStatus(t("This is the newest test version."));
        return;
      }
      const backend = (window as unknown as { DeckyBackend?: DeckyBackend }).DeckyBackend;
      if (!backend) throw new Error("DeckyBackend");
      await backend.call(
        "utilities/install_plugin",
        latest.artifact, PLUGIN_NAME, latest.version, latest.sha256, INSTALL_TYPE_UPDATE,
      );
    } catch (e) {
      setStatus(t("Could not update: {error}", { error: e instanceof Error ? e.message : String(e) }));
    } finally {
      setChecking(false);
    }
  };

  return (
    <PanelSection title={t("Test Version")}>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={update} disabled={checking || copying}
          description={copying ? t("Wait until CopyDeck has finished copying.") : status || installed}>
          {checking ? t("Checking…") : t("Update CopyDeck")}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}
