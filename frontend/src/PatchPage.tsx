import { Download, FileCode2, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useResource } from "./api";
import { Diff, TestCases } from "./AnalysisViews";
import { Empty, ErrorMessage, label, Loading, Pill } from "./components";
import type { Analysis, Patch, RepairReport, Validation, ValidationStage } from "./types";

export type PatchAction = {
  route: string; title: string; description: string; label: string; body?: object; note?: boolean;
};

export function PatchPage({ analysis, path, revision, disabled, choose }: {
  analysis: Analysis; path: string; revision: number; disabled: boolean; choose: (action: PatchAction) => void;
}) {
  const proposals = analysis.patches.filter((patch) => patch.details.workflow_version === 1);
  const [selection, setSelection] = useState<number>();
  const id = proposals.some((patch) => patch.id === selection) ? selection : proposals.at(-1)?.id;
  const result = useResource<{ patch: Patch | null; validations: Validation[] }>(id ? path + "/patch?patch_id=" + id : null, revision);
  const report = useResource<RepairReport>(id ? null : path + "/report", revision);
  const canPropose = analysis.failure_reports.some((entry) => entry.diagnostics.length > 0);
  const patch = result.data?.patch;
  const validation = result.data?.validations.at(-1);
  return <div className="flow">
    <section className="panel form-panel">
      <div className="section-head"><h2>Revue des correctifs</h2>
        {canPropose && <button className="button secondary" type="button" disabled={disabled}
          onClick={() => choose({ route: "/patch/generate", body: {}, title: "Demander une proposition ?",
            description: "TestRepair examinera le diagnostic et les contraintes du correctif.", label: "Proposer un correctif" })}>
          <FileCode2 size={17} /> Proposer un correctif
        </button>}
      </div>
      {!!proposals.length && <label className="compact-select">Proposition<select value={id} onChange={(event) => setSelection(Number(event.target.value))}>
        {proposals.map((item) => <option key={item.id} value={item.id}>Correctif {item.id} · {label(item.review_status)}</option>)}
      </select></label>}
      {id && result.loading && !patch && <Loading />}
      {result.error && <ErrorMessage message={result.error} />}
      {patch && <PatchContent patch={patch} path={path} disabled={disabled} choose={choose} />}
      {!id && <Empty title="Aucune proposition enregistrée" description="Les propositions dépendent des preuves et des garde-fous." />}
      {!id && report.error && <ErrorMessage message={report.error} />}
      {!id && !!report.data?.decisions.length && <ul className="evidence-list">
        {report.data.decisions.map((decision, index) => <li key={index}><Pill status={decision.status} /><p>{decision.reason}</p></li>)}
      </ul>}
    </section>
    {patch && <ValidationView validation={validation} />}
  </div>;
}

function PatchContent({ patch, path, disabled, choose }: {
  patch: Patch; path: string; disabled: boolean; choose: (action: PatchAction) => void;
}) {
  const awaitingReview = ["pending_review", "proposed"].includes(patch.review_status);
  const approved = patch.review_status === "approved";
  const actions: PatchAction[] = [];
  if (awaitingReview) {
    actions.push(
      { label: "Approuver le correctif", title: "Approuver ce correctif ?", description: "L’approbation enregistre la décision de revue et autorise l’application à la copie.",
        route: "/patch/approve", body: { patch_id: patch.id, confirm: true }, note: true },
      { label: "Rejeter le correctif", title: "Rejeter ce correctif ?", description: "Cette proposition ne pourra plus être appliquée.",
        route: "/patch/reject", body: { patch_id: patch.id, confirm: true }, note: true },
    );
  }
  if (approved && patch.application_status === "proposed") actions.push({
    label: "Appliquer à la copie", title: "Appliquer à la copie ?", description: "TestRepair vérifiera l’état des fichiers, puis appliquera le diff dans son espace de travail.",
    route: "/patch/apply", body: { patch_id: patch.id },
  });
  if (approved && patch.application_status === "applied") actions.push({
    label: "Lancer la validation", title: "Exécuter la validation ?", description: "J’autorise l’exécution du code du projet dans les copies de validation avec les permissions du processus TestRepair.",
    route: "/patch/validate", body: { patch_id: patch.id, trust_project: true },
  });
  return <>
    <div className="button-row"><Pill status={patch.review_status} /><Pill status={patch.application_status} /></div>
    {patch.details.explanation && <p>{patch.details.explanation}</p>}
    {patch.details.risk && <p className="muted">Risque · {label(patch.details.risk)}</p>}
    <h3>Fichiers modifiés</h3>
    <ul className="file-list">{patch.files.map((file) => <li key={file}><code>{file}</code></li>)}</ul>
    {patch.diff ? <Diff source={patch.diff} /> : <p className="notice">Le diff enregistré est indisponible.</p>}
    {!!patch.details.guardrails?.length && <div className="compact-block"><h3><ShieldCheck size={18} /> Garde-fous</h3>
      <dl className="line-list">{patch.details.guardrails.map((check, index) => <div key={index}>
        <dt>{label(check.code)}<small>{check.detail}</small></dt><dd><Pill status={check.status} /></dd>
      </div>)}</dl>
    </div>}
    {patch.details.warnings?.map((warning, index) => <p className="notice" key={index}>{warning}</p>)}
    <div className="button-row patch-actions">
      {actions.map((action, index) => <button className={"button " + (index === 0 ? "primary" : "secondary")} type="button"
        key={action.route} onClick={() => choose(action)} disabled={disabled}>{action.label}</button>)}
      {patch.diff && <a className="button secondary" href={path + "/patch/export?patch_id=" + patch.id}><Download size={17} /> Exporter le diff</a>}
    </div>
  </>;
}

function ValidationView({ validation }: { validation?: Validation }) {
  return <section className="panel">
    <div className="section-head"><h2>Validation</h2>{validation && <Pill status={validation.status} />}</div>
    {validation ? <>
      {validation.error && <p className="notice">{validation.error}</p>}
      {validation.details.outcome && <p className="inset">{label(validation.details.outcome)}</p>}
      {validation.details.original_integrity && <p className="inset">Intégrité · {label(validation.details.original_integrity)}</p>}
      {validation.details.compilation && <Stage title="Compilation" stage={validation.details.compilation} />}
      {validation.details.targeted && <Stage title="Tests ciblés" stage={validation.details.targeted} />}
      {validation.details.full && <Stage title="Suite complète" stage={validation.details.full} />}
      {!!validation.details.comparison?.regressions?.length && <div className="inset"><h3>Régressions</h3>
        <pre className="technical">{JSON.stringify(validation.details.comparison.regressions, null, 2)}</pre>
      </div>}
      {validation.details.comparison?.limitations?.map((item, index) => <p key={index} className="notice">{item}</p>)}
    </> : <Empty title="Aucun résultat de validation" />}
  </section>;
}

function Stage({ title, stage }: { title: string; stage: ValidationStage }) {
  return <div className="execution">
    <div className="inline-heading"><h3>{title}</h3><Pill status={stage.status} /></div>
    {stage.error && <p className="notice">{stage.error}</p>}
    {stage.execution?.command && <pre className="technical">{JSON.stringify(stage.execution.command)}</pre>}
    {!!stage.cases?.length && <TestCases cases={stage.cases} />}
  </div>;
}
