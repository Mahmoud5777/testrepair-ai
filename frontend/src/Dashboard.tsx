import { ArrowUpRight, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useResource } from "./api";
import { AnalysisTable, duration, Empty, ErrorMessage, formatDate, label, Loading, PageTitle } from "./components";
import type { Dashboard } from "./types";

export function DashboardPage() {
  const [revision, setRevision] = useState(0);
  const { data, error, loading } = useResource<Dashboard>("/api/dashboard/summary", revision);
  const running = (data?.statuses.running ?? 0) + (data?.statuses.pending ?? 0);
  useEffect(() => {
    if (!running || error) return;
    const timer = window.setInterval(() => setRevision((value) => value + 1), 2000);
    return () => window.clearInterval(timer);
  }, [running, error]);
  return <>
    <PageTitle title="Vue d’ensemble" description="Suis les analyses, les diagnostics et la validation des correctifs."
      action={<Link className="button primary" to="/new"><Plus size={18} /> Nouvelle analyse</Link>} />
    {loading && !data && <Loading />}
    {error && <ErrorMessage message={error} retry={() => setRevision(revision + 1)} />}
    {data && <DashboardContent data={data} running={running} />}
  </>;
}

function DashboardContent({ data, running }: { data: Dashboard; running: number }) {
  const categories = Object.entries(data.diagnoses).filter(([, count]) => count > 0).sort(([, a], [, b]) => b - a);
  const diagnosisCount = categories.reduce((total, [, count]) => total + count, 0);
  const rate = data.repair_success_rate == null ? "—" : new Intl.NumberFormat("fr-FR", {
    style: "percent", maximumFractionDigits: 1,
  }).format(data.repair_success_rate);
  return <>
    <section className="metrics" aria-label="Statistiques d’analyse">
      <Metric label="Analyses" value={data.total_analyses} />
      <Metric label="Terminées" value={data.statuses.completed ?? 0} tone="good" />
      <Metric label="En échec" value={(data.statuses.failed ?? 0) + (data.statuses.interrupted ?? 0)} tone="bad" />
      <Metric label="En cours" value={running} tone="active" />
    </section>
    <div className="dashboard-grid">
      <section className="panel dashboard-activity">
        <div className="section-head"><h2>Activité récente</h2>
          <Link to="/history" className="minimal-link">Historique <ArrowUpRight size={16} /></Link>
        </div>
        {data.recent_analyses.length > 0 ? <AnalysisTable rows={data.recent_analyses} /> :
          <Empty title="Aucune analyse enregistrée" description="Détecte un projet Python ou Java pour lancer ta première analyse."
            action={<Link className="button secondary" to="/new">Détecter un projet</Link>} />}
      </section>
      <section className="panel">
        <div className="section-head"><h2>Diagnostics</h2>{diagnosisCount > 0 && <span className="muted">{diagnosisCount} au total</span>}</div>
        {categories.length ? <ul className="distribution">{categories.map(([category, count]) =>
          <li key={category}><div>
            <Link className="row-link" to={"/history?category=" + encodeURIComponent(category)}>{label(category)}</Link>
            <span><strong>{count}</strong> <small>({new Intl.NumberFormat("fr-FR", { style: "percent" }).format(count / diagnosisCount)})</small></span>
          </div>
            <div aria-hidden="true" className="bar"><span style={{ inlineSize: (100 * count / diagnosisCount) + "%" }} /></div>
          </li>)}</ul> : <Empty title="Aucun diagnostic enregistré" />}
      </section>
      <section className="panel">
        <div className="section-head"><h2>Correctifs et validation</h2></div>
        <dl className="line-list">
          <div><dt>Correctifs proposés</dt><dd>{data.proposed_patches}</dd></div>
          <div><dt>Correctifs validés</dt><dd>{data.validated_patches}</dd></div>
          <div><dt>Taux de validation réussie</dt><dd>{rate}</dd></div>
          <div><dt>Durée moyenne d’exécution</dt><dd>{duration(data.average_execution_seconds)}</dd></div>
        </dl>
      </section>
      <section className="panel">
        <div className="section-head"><h2>Fournisseurs IA</h2></div>
        {data.providers.length ? <dl className="line-list">{data.providers.map(({ provider, calls, errors }) =>
          <div key={provider}><dt>{label(provider)}</dt><dd>{calls} appels · {errors} erreurs</dd></div>
        )}</dl> : <Empty title="Aucun appel enregistré" />}
      </section>
      <section className="panel dashboard-projects">
        <div className="section-head"><h2>Projets récents</h2>
          <Link to="/projects" className="minimal-link">Projets <ArrowUpRight size={16} /></Link>
        </div>
        {data.recent_projects.length ? <ul className="line-list project-preview">{data.recent_projects.map((project) =>
          <li key={project.id}>
            <Link className="row-link" to={"/history?project_id=" + project.id}>{project.name}</Link>
            <span>{formatDate(project.last_analyzed_at)}</span>
          </li>)}</ul> : <Empty title="Aucun projet analysé" />}
      </section>
    </div>
  </>;
}

function Metric({ label: name, value, tone = "" }: { label: string; value: number; tone?: string }) {
  return <div className={"metric " + tone}><span>{name}</span><strong>{value.toLocaleString("fr-FR")}</strong></div>;
}
