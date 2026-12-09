import { FolderSearch, Play } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { submit, useResource } from "./api";
import { ErrorMessage, formatDate, label, PageTitle, Pill } from "./components";
import type { Detection, HistoryRow, Page, Status } from "./types";

type Tool = "" | "maven" | "gradle";

export function NewAnalysis() {
  const navigate = useNavigate();
  const [path, setPath] = useState("");
  const [buildTool, setBuildTool] = useState<Tool>("");
  const [detected, setDetected] = useState<Detection>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const selection = useResource<Page<HistoryRow>>(detected ? "/api/analyses?limit=30&q=" + encodeURIComponent(detected.project.path) : null);
  const baselines = selection.data?.items.filter((row) => row.origin === "external" && row.execution_status &&
    row.project.local_path === detected?.project.path) ?? [];

  async function detect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setDetected(undefined);
    setError("");
    try {
      setDetected(await submit<Detection>("/api/projects/detect", { path: path.trim(), build_tool: buildTool || null }));
    } catch (failure) { setError((failure as Error).message); }
    finally { setPending(false); }
  }

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detected) return;
    const form = new FormData(event.currentTarget);
    const field = (name: string) => String(form.get(name) ?? "").trim() || null;
    setPending(true);
    setError("");
    try {
      const run = await submit<Status>("/api/analyses", {
        path: detected.project.path, build_tool: buildTool || null, base: field("base"), head: field("head"),
        base_analysis_id: field("baseline"), test_path: field("test_path"), java_test: field("java_test"),
        java_module: field("java_module"), requirements_file: field("requirements"),
        integration_tests: form.has("integration"), trust_project: form.has("trust"),
        backend: field("backend"), propose_patch: form.has("propose"), timeout: field("timeout") ? Number(field("timeout")) : null,
        keep_workspace: field("retention") ? field("retention") === "keep" : null,
      });
      navigate("/analyses/" + run.id);
    } catch (failure) { setError((failure as Error).message); }
    finally { setPending(false); }
  }

  const project = detected?.project;
  const git = detected?.git;
  const java = project?.language === "java";
  const supported = project?.language === "python" || (java && project?.java?.status === "ready");
  return <>
    <PageTitle title="Nouvelle analyse" description="Inspecte un projet local, puis exécute ses tests dans une copie de travail." />
    <div className="flow">
      <section className="panel form-panel">
        <div className="section-head"><h2>Projet local</h2></div>
        <form onSubmit={detect} className="form-grid">
          <label className="wide">Chemin du projet<input name="path" value={path} required maxLength={2048} disabled={pending}
            onChange={(event) => { setPath(event.target.value); setDetected(undefined); }} /></label>
          <label>Outil de build Java<select value={buildTool} disabled={pending} onChange={(event) => {
            setBuildTool(event.target.value as Tool); setDetected(undefined);
          }}>
            <option value="">Détection automatique</option><option value="maven">Maven</option><option value="gradle">Gradle</option>
          </select></label>
          <div className="form-action"><button className="button secondary" disabled={pending} type="submit">
            <FolderSearch size={18} /> {pending && !detected ? "Détection…" : "Détecter le projet"}
          </button></div>
        </form>
      </section>
      {error && <ErrorMessage message={error} />}
      {project && git && <>
        <section className="panel form-panel" aria-label="Détection">
          <div className="section-head"><h2>{project.name}</h2><Pill status={git.working_tree_status} /></div>
          <dl className="metadata">
            <div><dt>Langage</dt><dd>{label(project.language)}</dd></div>
            <div><dt>Framework</dt><dd>{project.test_framework ?? "Indéterminé"}</dd></div>
            <div><dt>Dépendances</dt><dd>{label(project.dependency_manager)}</dd></div>
            <div><dt>{java ? "Java requis" : "Version Python"}</dt><dd>{(java ? project.java?.java_version : project.python_version) ?? "Indéterminée"}</dd></div>
            <div><dt>Git</dt><dd>{git.is_repository ? git.branch ?? "HEAD détaché" : label(git.status)}</dd></div>
            <div><dt>Commit actuel</dt><dd><code>{git.current_commit ?? "—"}</code></dd></div>
            {git.repository_root && git.repository_root !== project.path &&
              <div><dt>Racine du dépôt</dt><dd><code>{git.repository_root}</code></dd></div>}
          </dl>
          {!!project.virtual_environments.length && <div className="compact-block"><h3>Environnements virtuels détectés</h3>
            <ul>{project.virtual_environments.map((environment) => <li key={environment.path}>
              <code>{environment.interpreter ?? environment.path}</code> {environment.python_version}
            </li>)}</ul></div>}
          <div className="compact-block"><h3>Modifications locales</h3>
            {git.local_changes?.length || git.untracked_files?.length ? <ul className="file-list">
              {git.local_changes?.map((change) => <li key={"tracked-" + change.path}><code>{change.path}</code><span>{(change.index_status + change.worktree_status).trim()}</span></li>)}
              {git.untracked_files?.filter((file) => !git.local_changes?.some((change) => change.path === file)).map((file) =>
                <li key={"untracked-" + file}><code>{file}</code><span>Non suivi</span></li>)}
            </ul> : <p className="muted">{git.is_repository ? "Aucune modification détectée." : "Historique Git indisponible."}</p>}
          </div>
          {[...project.warnings, ...(git.warnings ?? [])].map((warning, index) => <p className="notice" key={index}>{warning}</p>)}
        </section>
        {supported ? <section className="panel form-panel">
          <div className="section-head"><h2>Paramètres d’exécution</h2></div>
          <form onSubmit={start}>
            <fieldset className="form-grid bare" disabled={pending}>
              {git.is_repository && <>
                <label>Commit de base<input name="base" list="recent-commits" maxLength={256} placeholder="Base de comparaison" /></label>
                <label>Commit de tête<input name="head" list="recent-commits" maxLength={256} placeholder="HEAD" /></label>
                <datalist id="recent-commits">{git.recent_commits?.map((commit) => <option key={commit.commit} value={commit.commit}>{commit.subject}</option>)}</datalist>
                <p className="field-help wide">Ces références déterminent le diff Git. Les tests utilisent les fichiers actuels.</p>
              </>}
              <label className="wide">Exécution de référence<select name="baseline" defaultValue="">
                <option value="">Sans exécution de référence</option>
                {baselines.map((row) => <option key={row.id} value={row.id}>{formatDate(row.created_at)} · {label(row.execution_status)} · {row.id.slice(0, 8)}</option>)}
              </select><small>Choisis une exécution déjà enregistrée pour comparer les résultats.</small></label>
              {java ? <>
                <label>Sélection JUnit<input name="java_test" maxLength={2048} placeholder="package.MaClasseTest" /></label>
                <label>Module Java<input name="java_module" list="java-modules" maxLength={2048} /></label>
                <datalist id="java-modules">{project.java?.modules.map((module) => <option key={module} value={module} />)}</datalist>
                <label className="check wide"><input name="integration" type="checkbox" /> Inclure les tests d’intégration</label>
              </> : <>
                <label>Chemin de test pytest<input name="test_path" list="detected-test-paths" maxLength={2048} placeholder="Suite complète par défaut" /></label>
                <datalist id="detected-test-paths">{project.test_directories.map((directory) => <option key={directory} value={directory} />)}</datalist>
              </>}
              <label>Fichier d’exigences<input name="requirements" maxLength={2048} placeholder="Chemin relatif (facultatif)" /></label>
              <label>Délai maximum (s)<input name="timeout" type="number" min="1" max="7200" placeholder="Valeur des paramètres" /></label>
              <label>Conservation de la copie<select name="retention"><option value="">Selon les paramètres</option><option value="keep">Conserver</option><option value="remove">Supprimer après les tests</option></select></label>
              <label>Diagnostic<select name="backend">
                <option value="deterministic">Déterministe local</option>
                {!java && <option value="ai">Diagnostic assisté par Groq</option>}
              </select><small>{java ? "Le diagnostic JUnit utilise les preuves locales." :
                "Le mode IA transmet à Groq des catégories d’échec et des identifiants de preuve."}</small></label>
              <label className="check wide"><input name="propose" type="checkbox" defaultChecked /> Proposer un correctif si les preuves le permettent</label>
              <label className="check wide trust"><input name="trust" type="checkbox" required />
                <span>J’autorise l’exécution du code de ce projet.<small>Les tests conservent les permissions du processus TestRepair.</small></span>
              </label>
              <div className="wide"><button className="button primary" type="submit"><Play size={17} /> {pending ? "Démarrage…" : "Lancer l’analyse"}</button></div>
            </fieldset>
          </form>
        </section> : <p className="notice">Sélectionne un projet Python ou un projet Java avec un outil de build détecté.</p>}
      </>}
    </div>
  </>;
}
