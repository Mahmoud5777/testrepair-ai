import { Download } from "lucide-react";
import { useResource } from "./api";
import { duration, Empty, ErrorMessage, formatDate, label, Loading, Pill, TableScroll } from "./components";
import type { Analysis, DiagnosisReport, RepairReport, TestCase } from "./types";

export function ExecutionView({ analysis }: { analysis: Analysis }) {
  const workspace = analysis.options.execution?.workspace;
  const git = analysis.options.git;
  const comparisons = analysis.failure_reports.filter((report) => report.comparison);
  return <div className="flow">
    <section className="panel form-panel">
      <div className="section-head"><h2>Projet et espace de travail</h2></div>
      <dl className="metadata">
        <div><dt>Identifiant</dt><dd><code>{analysis.id}</code></dd></div>
        <div><dt>Créée le</dt><dd>{formatDate(analysis.created_at)}</dd></div>
        <div><dt>Langage et framework</dt><dd>{label(analysis.project.language)} · {analysis.project.framework ?? "—"}</dd></div>
        <div><dt>État Git</dt><dd>{label(analysis.working_tree_status ?? git?.working_tree_status)}</dd></div>
        <div><dt>Commit de base</dt><dd><code>{analysis.base_ref ?? "—"}</code></dd></div>
        <div><dt>Commit de tête</dt><dd><code>{analysis.head_ref ?? "—"}</code></dd></div>
      </dl>
      {workspace && <details className="disclosure"><summary>Informations sur la copie</summary>
        <pre className="technical">{JSON.stringify(workspace, null, 2)}</pre>
      </details>}
      {git?.warnings?.map((warning, index) => <p className="notice" key={index}>{warning}</p>)}
    </section>
    <section className="panel">
      <div className="section-head"><h2>Résultats de test</h2></div>
      {analysis.test_executions.length ? analysis.test_executions.map((execution) => <div className="execution" key={execution.id}>
        <div className="inline-heading"><h3>{label(execution.phase)} · {execution.framework}</h3><Pill status={execution.status} /></div>
        {execution.command.length > 0 && <pre className="technical" aria-label="Commande exécutée">{JSON.stringify(execution.command)}</pre>}
        {execution.error && <p className="notice">{execution.error}</p>}
        <TestCases cases={execution.test_cases} />
      </div>) : <Empty title="Aucune exécution enregistrée" />}
    </section>
    <section className="panel form-panel">
      <div className="section-head"><h2>Comparaison base et tête</h2></div>
      {git?.comparison?.changed_files?.length ? git.comparison.changed_files.map((change) => <details className="disclosure" key={change.path}>
        <summary><code>{change.path}</code> · {change.status}</summary>
        {change.hunks.length ? <Diff source={change.hunks.map((hunk) =>
          ["@@ -" + hunk.old_start + "," + hunk.old_count + " +" + hunk.new_start + "," + hunk.new_count + " @@", ...hunk.lines].join("\n")).join("\n")} /> :
          <p className="muted">Aucun hunk textuel disponible.</p>}
      </details>) : <p className="muted">Diff Git {label(git?.comparison?.status).toLowerCase()}.</p>}
      {comparisons.map((report, index) => <div key={index} className="compact-block">
        <h3>Comparaison des exécutions</h3>
        <p>{label(report.comparison?.status)}{report.comparison?.reason && " · " + report.comparison.reason}</p>
        {!!report.comparison?.observations?.length && <ul className="file-list">{report.comparison.observations.map((item) =>
          <li key={item.id}><code>{item.name}</code><span>{label(item.base_status)} → {label(item.head_status)}</span></li>)}</ul>}
      </div>)}
    </section>
  </div>;
}

export function TestCases({ cases }: { cases: TestCase[] }) {
  if (!cases.length) return <Empty title="Aucun résultat individuel" />;
  return <TableScroll name="Tableau des résultats de test"><table>
    <thead><tr><th>Test</th><th>Résultat</th><th>Durée</th></tr></thead>
    <tbody>{cases.map((item, index) => <tr key={item.id ?? index}>
      <td>{item.error || item.stack_trace ? <details><summary><code>{item.name}</code></summary>
        {item.error && <p>{item.error}</p>}
        {item.stack_trace && <pre className="technical">{item.stack_trace}</pre>}
      </details> : <code>{item.name}</code>}
      {item.classname && <small>{item.classname}</small>}</td>
      <td><Pill status={item.status} /></td><td className="date">{duration(item.duration_seconds)}</td>
    </tr>)}</tbody>
  </table></TableScroll>;
}

export function DiagnosisView({ analysis }: { analysis: Analysis }) {
  return <div className="flow">
    {!analysis.failure_reports.length && <section className="panel"><Empty title="Aucun diagnostic enregistré" /></section>}
    {analysis.failure_reports.map((report, index) => <section className="panel form-panel" key={index}>
      <div className="section-head"><h2>Diagnostic des échecs</h2>{report.diagnostic_status && <Pill status={report.diagnostic_status} />}</div>
      <DiagnosisContent report={report} />
    </section>)}
  </div>;
}

function DiagnosisContent({ report }: { report: DiagnosisReport }) {
  return <>
    {report.summary && <p>{report.summary}</p>}
    {report.warnings?.map((warning, index) => <p key={index} className="notice">{warning}</p>)}
    {!report.diagnostics.length && <Empty title="Aucun échec à classifier" />}
    {report.diagnostics.map((diagnosis) => {
      const contract = diagnosis.contract;
      return <article className="analysis-block" key={diagnosis.diagnostic_id}>
        <div className="inline-heading"><h3>{diagnosis.test_name ?? "Diagnostic technique"}</h3>
          {contract?.business_category && <Pill status={contract.business_category} />}
          {contract?.technical_status && <Pill status={contract.technical_status} />}
        </div>
        {contract?.confidence && <p className="muted">Confiance {label(contract.confidence)}</p>}
        {contract?.summary && <p><strong>{contract.summary}</strong></p>}
        {contract?.explanation && <p>{contract.explanation}</p>}
        {diagnosis.error_message && <pre className="technical">{diagnosis.error_message}</pre>}
        {contract?.expected_behavior && <p><strong>Attendu</strong> · {contract.expected_behavior}</p>}
        {contract?.observed_behavior && <p><strong>Observé</strong> · {contract.observed_behavior}</p>}
        <h4>Preuves</h4>
        {diagnosis.evidence.length ? <ul className="evidence-list">{diagnosis.evidence.map((evidence, index) =>
          <li key={evidence.id ?? index}><strong>{label(evidence.kind)}</strong>
            {evidence.file && <code>{evidence.file}{evidence.line != null && ":" + evidence.line}</code>}
            <p>{evidence.detail}</p>
            {!!evidence.lines?.length && <pre className="technical">{evidence.lines.join("\n")}</pre>}
          </li>)}</ul> : <p className="muted">Aucune preuve supplémentaire.</p>}
        {!!contract?.requirement_ids?.length && <div className="compact-block"><h4>Exigences liées</h4>
          <ul className="evidence-list">{contract.requirement_ids.map((identifier) => {
            const item = report.requirements?.items?.find((entry) => entry.id === identifier);
            return <li key={identifier}><code>{item ? item.relative_path + ":" + item.start_line : identifier}</code>{item && <p>{item.text}</p>}</li>;
          })}</ul>
        </div>}
        {!!contract?.missing_information?.length && <div className="compact-block"><h4>Preuves manquantes</h4>
          <ul>{contract.missing_information.map((item, index) => <li key={index}>{item}</li>)}</ul>
        </div>}
      </article>;
    })}
  </>;
}

export function Diff({ source }: { source: string }) {
  return <pre className="diff" aria-label="Diff du code" tabIndex={0}>{source.trimEnd().split("\n").map((line, index) => <span key={index}
    className={line.startsWith("+++") || line.startsWith("---") || line.startsWith("@@") ? "hunk"
      : line.startsWith("+") ? "addition" : line.startsWith("-") ? "deletion" : undefined}>{line}{"\n"}</span>)}</pre>;
}

export function ReportView({ analysis, path, revision }: { analysis: Analysis; path: string; revision: number }) {
  const result = useResource<RepairReport>(path + "/report", revision);
  return <div className="flow">
    <section className="panel form-panel report">
      <div className="section-head"><h2>Rapport d’analyse</h2></div>
      <p>{analysis.project.name} · {formatDate(analysis.created_at)}</p>
      <div className="button-row">
        <a className="button secondary" href={path + "/report?format=markdown&download=true"}><Download size={17} /> Exporter en Markdown</a>
        <a className="button secondary" href={path + "/report?format=json&download=true"}><Download size={17} /> Exporter en JSON</a>
      </div>
      {result.loading && !result.data && <Loading />}
      {result.error && <ErrorMessage message={result.error} />}
      {result.data && <>
        <dl className="metadata">
          <div><dt>Diagnostic</dt><dd>{result.data.diagnosis ? label(result.data.diagnosis.diagnostic_status) : "—"}</dd></div>
          <div><dt>Correctif</dt><dd>{result.data.patch ? label(result.data.patch.review_status) : "—"}</dd></div>
          <div><dt>Validation</dt><dd>{label(result.data.validation.status)}</dd></div>
        </dl>
        {!!result.data.warnings.length && <div className="compact-block"><h3>Avertissements</h3>
          <ul>{result.data.warnings.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
        {!!result.data.limitations.length && <div className="compact-block"><h3>Limites</h3>
          <ul>{result.data.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
      </>}
    </section>
    <section className="panel">
      <div className="section-head"><h2>Artefacts</h2></div>
      {analysis.artifacts.length ? <TableScroll name="Tableau des artefacts"><table>
        <thead><tr><th>Fichier</th><th>Type</th><th>Taille</th></tr></thead>
        <tbody>{analysis.artifacts.map((artifact) => <tr key={artifact.id}>
          <td><a className="minimal-link" href={path + "/artifacts/" + artifact.id}><Download size={16} /> {artifact.filename}</a></td>
          <td>{label(artifact.kind)}</td><td>{artifact.size_bytes.toLocaleString("fr-FR")} octets</td>
        </tr>)}</tbody>
      </table></TableScroll> : <Empty title="Aucun artefact enregistré" />}
    </section>
  </div>;
}
