import { ArrowDown, ArrowUp, Plug, Save } from "lucide-react";
import { useState, type FormEvent } from "react";
import { submit, useResource } from "./api";
import { Confirmation, duration, ErrorMessage, label, Loading, PageTitle, Pill } from "./components";
import type { ProviderName, ProviderStatus, RuntimeSettings, Settings } from "./types";

const names: Record<ProviderName, string> = { groq: "Groq", gemini: "Google Gemini", openrouter: "OpenRouter" };
type CredentialEdit = { model?: string; key?: string; clear_key?: boolean; free_tier_confirmed?: boolean };
type Probe = { provider: ProviderName; status: string; duration_seconds: number; reason: string | null };

export function SettingsPage() {
  const [revision, setRevision] = useState(0);
  const result = useResource<Settings>("/api/settings/llm", revision);
  return <>
    <PageTitle title="Paramètres" description="Configure les fournisseurs et le stockage de cette installation." />
    {result.loading && !result.data && <Loading />}
    {result.error && <ErrorMessage message={result.error} retry={() => setRevision((value) => value + 1)} />}
    {result.data && <SettingsForm initial={result.data} />}
  </>;
}

function SettingsForm({ initial }: { initial: Settings }) {
  const [saved, setSaved] = useState(initial);
  const [order, setOrder] = useState(initial.order);
  const [runtime, setRuntime] = useState(initial.runtime);
  const [edits, setEdits] = useState<Partial<Record<ProviderName, CredentialEdit>>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [probe, setProbe] = useState<ProviderName>();
  const [probeResult, setProbeResult] = useState<Probe>();
  const [probeError, setProbeError] = useState("");
  const [busy, setBusy] = useState(false);

  function move(index: number, direction: number) {
    const next = order.slice();
    const target = index + direction;
    [next[index], next[target]] = [next[target], next[index]];
    setOrder(next);
  }

  function editRuntime(update: Partial<RuntimeSettings>) {
    setRuntime((current) => ({ ...current, ...update }));
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const providers = saved.providers.flatMap(({ name }) => {
        const input = edits[name];
        return input ? [{ name, ...input, model: input.model?.trim() || null, key: input.key || null }] : [];
      });
      const updated = await submit<Settings>("/api/settings/llm", {
        order: order.join(",") === saved.order.join(",") ? null : order,
        providers, runtime: { ...runtime, storage_path: runtime.storage_path?.trim() || null },
      }, "PUT");
      setSaved(updated);
      setOrder(updated.order);
      setRuntime(updated.runtime);
      setEdits({});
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
      setProbeResult(await submit<Probe>("/api/settings/llm/test", { provider: probe, confirm: true }));
      setProbe(undefined);
    } catch (failure) { setProbeError((failure as Error).message); }
    finally { setBusy(false); }
  }

  return <>
    <form onSubmit={save} className="flow">
      <section className="panel form-panel">
        <div className="section-head"><h2>Fournisseurs IA</h2></div>
        <p>Le mode IA utilise les modèles autorisés par la politique d’offre gratuite.</p>
        <fieldset className="bare" disabled={busy}>
          <div className="compact-block"><h3>Priorité</h3>
            {order.length ? <ol className="provider-order">{order.map((provider, index) => {
              const name = names[provider as ProviderName] ?? label(provider);
              return <li key={provider}><span>{name}</span><div className="button-row">
                <button type="button" className="button icon secondary" aria-label={"Monter " + name} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUp size={16} /></button>
                <button type="button" className="button icon secondary" aria-label={"Descendre " + name} disabled={index === order.length - 1} onClick={() => move(index, 1)}><ArrowDown size={16} /></button>
              </div></li>;
            })}</ol> : <p className="muted">Tous les fournisseurs sont désactivés.</p>}
          </div>
          {saved.providers.map((provider) => <ProviderFields key={provider.name} provider={provider} edit={edits[provider.name] ?? {}}
            enabled={order.includes(provider.name)} onToggle={(on) => setOrder((items) => on
              ? [...items, provider.name] : items.filter((item) => item !== provider.name))}
            change={(update) => setEdits((current) => ({ ...current, [provider.name]: { ...current[provider.name], ...update } }))}
            test={() => { setProbeError(""); setProbe(provider.name); }} />)}
          {probeResult && <p className="notice" role="status">{names[probeResult.provider]} · {label(probeResult.status)} · {duration(probeResult.duration_seconds)}
            {probeResult.reason && " · " + label(probeResult.reason)}</p>}
        </fieldset>
      </section>
      <section className="panel form-panel">
        <div className="section-head"><h2>Exécution et stockage</h2></div>
        <fieldset className="form-grid bare" disabled={busy}>
          <label>Délai des tests (s)<input type="number" required min="0.1" max="7200" step="any" value={runtime.test_timeout || ""}
            onChange={(event) => editRuntime({ test_timeout: Number(event.target.value) })} /></label>
          <label>Délai fournisseur (s)<input type="number" required min="0.1" max="120" step="any" value={runtime.provider_timeout || ""}
            onChange={(event) => editRuntime({ provider_timeout: Number(event.target.value) })} /></label>
          <label>Nouvelles tentatives par fournisseur<input type="number" required min="0" max="2" value={runtime.provider_retries}
            onChange={(event) => editRuntime({ provider_retries: Number(event.target.value) })} /></label>
          <label>En cas d’échec fournisseur<select value={runtime.failover}
            onChange={(event) => editRuntime({ failover: event.target.value as RuntimeSettings["failover"] })}>
            <option value="sequential">Essayer le fournisseur suivant</option><option value="first">Revenir au diagnostic local</option>
          </select></label>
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
        {!!saved.overrides.length && <details className="disclosure"><summary>Paramètres imposés par l’environnement</summary>
          <ul>{saved.overrides.map((item) => <li key={item}><code>{item}</code></li>)}</ul>
        </details>}
      </section>
      {error && <ErrorMessage message={error} />}
      {notice && <p className="notice success" role="status">{notice}</p>}
      <div><button className="button primary" disabled={busy} type="submit"><Save size={17} /> Enregistrer les paramètres</button></div>
    </form>
    {probe && <Confirmation title={"Tester " + names[probe] + " ?"} description="Une requête de contrôle sera envoyée avec les paramètres enregistrés."
      action="Envoyer la requête de test" busy={busy} close={() => setProbe(undefined)} confirm={() => void test()}>
      {probeError && <ErrorMessage message={probeError} />}
    </Confirmation>}
  </>;
}

function ProviderFields({ provider, edit, enabled, onToggle, change, test }: {
  provider: ProviderStatus; edit: CredentialEdit; enabled: boolean; onToggle: (on: boolean) => void;
  change: (edit: CredentialEdit) => void; test: () => void;
}) {
  const name = names[provider.name];
  return <div className="analysis-block">
    <div className="inline-heading"><h3>{name}</h3><Pill status={provider.state} /></div>
    <div className="form-grid">
      <label className="check wide"><input type="checkbox" checked={enabled} onChange={(event) => onToggle(event.target.checked)} /> Activer {name}</label>
      <label>Modèle {name}<input value={edit.model ?? provider.model ?? ""} maxLength={150} onChange={(event) => change({ model: event.target.value })} /></label>
      <label>Remplacer la clé {name}<input type="password" autoComplete="new-password" maxLength={4096}
        value={edit.key ?? ""} disabled={edit.clear_key}
        placeholder={provider.credential_configured ? "Clé configurée" : "Clé absente"}
        onChange={(event) => change({ key: event.target.value })} />
        <small>{provider.credential_source === "environment" ? "Variable d’environnement prioritaire" :
          provider.credential_source === "local" ? "Clé enregistrée localement" : "Saisir une nouvelle clé si nécessaire"}</small>
      </label>
      {provider.requires_free_tier_confirmation && <label className="check wide"><input type="checkbox"
        checked={edit.free_tier_confirmed ?? !!provider.free_tier_confirmed}
        onChange={(event) => change({ free_tier_confirmed: event.target.checked })} /> Je confirme utiliser l’offre gratuite de {name}</label>}
      {provider.credential_source === "local" && <label className="check"><input type="checkbox" checked={!!edit.clear_key}
        onChange={(event) => change({ clear_key: event.target.checked, key: "" })} /> Supprimer la clé locale</label>}
      <div className="wide"><button type="button" className="button secondary compact" disabled={!provider.enabled || provider.state !== "configured"}
        onClick={test}><Plug size={16} /> Tester {name}</button></div>
    </div>
  </div>;
}
