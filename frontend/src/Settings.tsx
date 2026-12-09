import { Plug, Save } from "lucide-react";
import { useState, type FormEvent } from "react";
import { submit, useResource } from "./api";
import { Confirmation, duration, ErrorMessage, Loading, PageTitle, Pill } from "./components";
import type { ProviderStatus, RuntimeSettings, Settings } from "./types";

type CredentialEdit = { model?: string; key?: string; clear_key?: boolean; free_tier_confirmed?: boolean };
type Probe = { status: string; duration_seconds: number; reason: string | null };

const probeMessages: Record<string, string> = {
  authentication_error: "Groq a refusé la clé. Vérifie qu’elle est active, puis remplace-la si nécessaire.",
  rate_limit: "Groq limite temporairement les requêtes. Réessaie dans quelques instants.",
  quota_exhausted: "Le quota Groq est épuisé. Vérifie la période de renouvellement dans ton compte.",
  timeout: "Groq n’a pas répondu dans le délai configuré. Réessaie ou augmente le délai Groq.",
  network_error: "La connexion à Groq a échoué. Vérifie l’accès réseau de cette installation.",
  invalid_response: "La réponse de Groq ne correspond pas au format attendu. Vérifie le modèle enregistré.",
  invalid_json: "Groq a renvoyé une réponse illisible. Réessaie dans quelques instants.",
};

export function SettingsPage() {
  const [revision, setRevision] = useState(0);
  const result = useResource<Settings>("/api/settings/llm", revision);
  return <>
    <PageTitle title="Paramètres" description="Gère la connexion Groq, les délais et le stockage local." />
    {result.loading && !result.data && <Loading />}
    {result.error && <ErrorMessage message={result.error} retry={() => setRevision((value) => value + 1)} />}
    {result.data && <SettingsForm initial={result.data} />}
  </>;
}

function SettingsForm({ initial }: { initial: Settings }) {
  const [saved, setSaved] = useState(initial);
  const groq = saved.providers.find((provider) => provider.name === "groq");
  const [enabled, setEnabled] = useState(() => initial.order.includes("groq"));
  const [runtime, setRuntime] = useState(initial.runtime);
  const [edit, setEdit] = useState<CredentialEdit>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [probe, setProbe] = useState(false);
  const [probeResult, setProbeResult] = useState<Probe>();
  const [probeError, setProbeError] = useState("");
  const [busy, setBusy] = useState(false);

  const enableChanged = enabled !== saved.order.includes("groq");
  const providerChanged = enableChanged || Object.keys(edit).length > 0;
  const overrides = saved.overrides.filter((name) => name !== "TESTREPAIR_PROVIDER_FAILOVER");

  function editRuntime(update: Partial<RuntimeSettings>) {
    setRuntime((current) => ({ ...current, ...update }));
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const order = enableChanged
        ? enabled ? [...saved.order, "groq"] : saved.order.filter((name) => name !== "groq")
        : null;
      const providers = Object.keys(edit).length
        ? [{ name: "groq", ...edit, model: edit.model?.trim() || null, key: edit.key || null }]
        : [];
      const updated = await submit<Settings>("/api/settings/llm", {
        order, providers, runtime: { ...runtime, storage_path: runtime.storage_path?.trim() || null },
      }, "PUT");
      setSaved(updated);
      setEnabled(updated.order.includes("groq"));
      setRuntime(updated.runtime);
      setEdit({});
      setProbeResult(undefined);
      setNotice("Paramètres enregistrés.");
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  }

  async function test() {
    if (!probe) return;
    setBusy(true);
    setProbeError("");
    setProbeResult(undefined);
    try {
      setProbeResult(await submit<Probe>("/api/settings/llm/test", { provider: "groq", confirm: true }));
      setProbe(false);
    } catch (failure) { setProbeError((failure as Error).message); }
    finally { setBusy(false); }
  }

  return <>
    <form onSubmit={save} className="flow">
      <section className="panel form-panel">
        <div className="section-head"><h2>Fournisseurs IA</h2>{groq && <Pill status={groq.state} />}</div>
        <p>Groq assiste le diagnostic des échecs Python. Le diagnostic local reste disponible sans clé.</p>
        <fieldset className="bare" disabled={busy}>
          {groq && <ProviderFields provider={groq} edit={edit} enabled={enabled} overrides={overrides}
            onToggle={setEnabled} change={(update) => setEdit((current) => ({ ...current, ...update }))} />}
          <div className="settings-actions">
            <button type="button" className="button secondary"
              disabled={providerChanged || !groq?.enabled || groq.state !== "configured"}
              onClick={() => { setProbeError(""); setProbe(true); }}><Plug size={17} /> Tester Groq</button>
            {providerChanged && <p className="field-help">Enregistre les paramètres Groq avant de tester la connexion.</p>}
          </div>
        </fieldset>
        {probeResult && (probeResult.status === "responded"
          ? <p className="notice success" role="status">Groq a répondu en {duration(probeResult.duration_seconds)}.</p>
          : <ErrorMessage message={probeMessages[probeResult.reason ?? ""] ??
            "Groq est indisponible. Vérifie sa configuration et réessaie."} />)}
      </section>
      <section className="panel form-panel">
        <div className="section-head"><h2>Exécution et stockage</h2></div>
        <fieldset className="form-grid bare" disabled={busy}>
          <label>Délai des tests (s)<input type="number" required min="0.1" max="7200" step="any" value={runtime.test_timeout || ""}
            onChange={(event) => editRuntime({ test_timeout: Number(event.target.value) })} /></label>
          <label>Délai Groq (s)<input type="number" required min="0.1" max="120" step="any" value={runtime.provider_timeout || ""}
            onChange={(event) => editRuntime({ provider_timeout: Number(event.target.value) })} /></label>
          <label>Nouvelles tentatives Groq<input type="number" required min="0" max="2" value={runtime.provider_retries}
            onChange={(event) => editRuntime({ provider_retries: Number(event.target.value) })} /></label>
          <label className="wide">Emplacement du stockage<input value={runtime.storage_path ?? ""} maxLength={2048}
            placeholder={saved.active_storage} onChange={(event) => editRuntime({ storage_path: event.target.value })} />
            <small>Stockage actif <code>{saved.active_storage}</code>. Un nouveau chemin s’applique au redémarrage. Les données restent dans leur répertoire d’origine.</small></label>
          <label className="check wide"><input type="checkbox" checked={runtime.keep_workspace}
            onChange={(event) => editRuntime({ keep_workspace: event.target.checked })} /> Conserver la copie après l’exécution</label>
        </fieldset>
        <div className="compact-block"><div className="inline-heading"><h3>Docker</h3><Pill status={saved.docker.status} /></div>
          <p>{saved.docker.detail}</p>
          <p className="muted">L’interface exécute les projets dans des copies de travail.</p>
        </div>
        {!!overrides.length && <details className="disclosure"><summary>Paramètres imposés par l’environnement</summary>
          <ul>{overrides.map((item) => <li key={item}><code>{item}</code></li>)}</ul>
        </details>}
      </section>
      {error && <ErrorMessage message={error} />}
      {notice && <p className="notice success" role="status">{notice}</p>}
      <div><button className="button primary" disabled={busy} type="submit"><Save size={17} /> Enregistrer les paramètres</button></div>
    </form>
    {probe && <Confirmation title="Tester Groq ?" description="Une requête de contrôle sera envoyée avec les paramètres enregistrés."
      action="Envoyer la requête de test" busy={busy} close={() => setProbe(false)} confirm={() => void test()}>
      {probeError && <ErrorMessage message={probeError} />}
    </Confirmation>}
  </>;
}

function ProviderFields({ provider, edit, enabled, overrides, onToggle, change }: {
  provider: ProviderStatus; edit: CredentialEdit; enabled: boolean; overrides: string[];
  onToggle: (on: boolean) => void; change: (edit: CredentialEdit) => void;
}) {
  const keyOverridden = provider.credential_source === "environment";
  return <div className="form-grid groq-fields">
    <label className="check wide"><input type="checkbox" checked={enabled} disabled={overrides.includes("TESTREPAIR_PROVIDER_ORDER")}
      onChange={(event) => onToggle(event.target.checked)} /> Activer Groq</label>
    <label>Modèle Groq<input value={edit.model ?? provider.model ?? ""} maxLength={150} disabled={overrides.includes("TESTREPAIR_GROQ_MODEL")}
      onChange={(event) => change({ model: event.target.value })} /></label>
    <label>Remplacer la clé Groq<input type="password" autoComplete="new-password" maxLength={4096}
      value={edit.key ?? ""} disabled={edit.clear_key || keyOverridden}
      placeholder={provider.credential_configured ? "Clé configurée" : "Clé absente"}
      onChange={(event) => change({ key: event.target.value })} />
      <small>{keyOverridden ? "Variable d’environnement prioritaire" :
        provider.credential_source === "local" ? "Clé enregistrée localement" : "Saisir une nouvelle clé si nécessaire"}</small>
    </label>
    {provider.requires_free_tier_confirmation && <label className="check wide"><input type="checkbox"
      checked={edit.free_tier_confirmed ?? !!provider.free_tier_confirmed} disabled={overrides.includes("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED")}
      onChange={(event) => change({ free_tier_confirmed: event.target.checked })} /> Je confirme utiliser l’offre gratuite de Groq</label>}
    {provider.credential_source === "local" && <label className="check"><input type="checkbox" checked={!!edit.clear_key}
      onChange={(event) => change({ clear_key: event.target.checked, key: "" })} /> Supprimer la clé locale</label>}
  </div>;
}
