import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, useParams } from "react-router-dom";
import { submit, useResource } from "./api";
import { Confirmation, displayStatus, Empty, ErrorMessage, formatDate, isActive, label, Loading, PageTitle, Pill } from "./components";
import { DiagnosisView, ExecutionView, ReportView } from "./AnalysisViews";
import { PatchPage, type PatchAction } from "./PatchPage";
import type { Analysis, Status } from "./types";

const tabs = [
  ["", "Exécution"], ["/diagnosis", "Diagnostic"], ["/patch", "Correctifs"], ["/report", "Rapport et artefacts"],
] as const;

const stageLabels: Record<string, string> = {
  queued: "En attente d’un agent", analyze: "Démarrage", preparing: "Préparation",
  copying: "Création de la copie", testing: "Exécution des tests", diagnosing: "Diagnostic",
  proposing: "Préparation du correctif", generate: "Préparation du correctif",
  apply: "Application à la copie", validate: "Préparation de la validation",
  compilation: "Compilation Java", targeted: "Tests ciblés", full: "Suite complète",
};

export function AnalysisDetail() {
  const { id, view } = useParams();
  return <Detail key={id} id={id!} view={view} />;
}

function Detail({ id, view }: { id: string; view?: string }) {
  const path = "/api/analyses/" + id;
  const route = "/analyses/" + id;
  const [revision, setRevision] = useState(0);
  const [poll, setPoll] = useState(0);
  const [action, setAction] = useState<PatchAction>();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const result = useResource<Analysis>(path, revision);
  const status = useResource<Status>(path + "/status", poll);
  const [statusVersion, setStatusVersion] = useState("");
  const activityVersion = status.data?.updated_at ?? "";
  const active = isActive(status.data ?? result.data);

  useEffect(() => {
    if (!active || status.error) return;
    const timer = window.setTimeout(() => setPoll((value) => value + 1), 1100);
    return () => window.clearTimeout(timer);
  }, [active, status.error, status.data]);
  useEffect(() => {
    if (activityVersion && activityVersion !== statusVersion) {
      if (statusVersion || (result.data && result.data.updated_at !== activityVersion)) {
        setRevision((value) => value + 1);
      }
      setStatusVersion(activityVersion);
    }
  }, [activityVersion, statusVersion, result.data]);

  async function perform(choice: PatchAction) {
    setBusy(true);
    setActionError("");
    setNotice("");
    try {
      const body = choice.note ? { ...choice.body, note: note.trim() || null } : choice.body;
      await submit(path + choice.route, body);
      setAction(undefined);
      setNotice(choice.route.endsWith("/approve") ? "Le correctif est approuvé." :
        choice.route.endsWith("/reject") ? "Le correctif est rejeté." :
          choice.route === "/cancel" ? "La demande d’annulation a été envoyée." : "L’opération a été mise en file.");
      setPoll((value) => value + 1);
      setRevision((value) => value + 1);
    } catch (failure) { setActionError((failure as Error).message); }
    finally { setBusy(false); }
  }

  function select(choice: PatchAction) {
    setActionError("");
    setNote("");
    setAction(choice);
  }

  const data = result.data;
  const current = status.data ?? data;
  const cancelable = current?.activity && ["analyze", "validate"].includes(current.activity.task) && active &&
    current.activity.state !== "cancelling";
  const activityError = current?.activity?.error;
  const initialTestsFailed = current?.status === "completed" && data?.test_executions.some(
    (execution) => execution.phase === "head" && execution.status === "failed",
  );
  return <>
    <Link className="minimal-link back-link" to="/history"><ArrowLeft size={16} /> Historique</Link>
    <PageTitle title={data?.project.name ?? "Analyse"} description={data?.project.local_path}
      action={current && <Pill status={displayStatus(current)} />} />
    {result.loading && !data && <Loading />}
    {result.error && <ErrorMessage message={result.error} retry={() => setRevision(revision + 1)} />}
    {status.error && data && <ErrorMessage message={status.error} retry={() => setPoll(poll + 1)} />}
    {current?.activity && <div className="activity-strip" role="status">
      <span className={"activity-dot" + (active ? " pulsing" : "")} aria-hidden="true" />
      <span><strong>{stageLabels[current.activity.stage] ?? label(current.activity.stage)}</strong>
        <small>{label(current.activity.state)} · {formatDate(current.activity.updated_at)}</small></span>
      {cancelable && <button className="button secondary compact" type="button" onClick={() => select({
        route: "/cancel", title: "Annuler l’opération ?", description: "Une demande d’arrêt sera envoyée au processus actif.",
        label: "Annuler l’opération",
      })}>Demander l’annulation</button>}
    </div>}
    {activityError && <ErrorMessage message={activityError} />}
    {!activityError && current?.error && (initialTestsFailed
      ? <p className="notice" role="status">Des tests ont échoué lors de l’exécution initiale.</p>
      : <ErrorMessage message={current.error} />)}
    {notice && <p className="notice success" role="status">{notice}</p>}
    {data && <>
      <nav className="subnav" aria-label="Détail de l’analyse">{tabs.map(([suffix, name]) =>
        <NavLink key={suffix} to={route + suffix} end>{name}</NavLink>)}</nav>
      {view === undefined && <ExecutionView analysis={data} />}
      {view === "diagnosis" && <DiagnosisView analysis={data} />}
      {view === "patch" && <PatchPage analysis={data} path={path} revision={revision} disabled={active || busy} choose={select} />}
      {view === "report" && <ReportView analysis={data} path={path} revision={revision} />}
      {view && !["diagnosis", "patch", "report"].includes(view) && <Empty title="Vue introuvable" />}
    </>}
    {action && <Confirmation title={action.title} description={action.description} action={action.label}
      busy={busy} close={() => setAction(undefined)} confirm={() => void perform(action)}>
      {action.note && <label className="dialog-note">Note de revue<textarea value={note} maxLength={500} rows={3}
        onChange={(event) => setNote(event.target.value)} /></label>}
      {actionError && <ErrorMessage message={actionError} />}
    </Confirmation>}
  </>;
}
