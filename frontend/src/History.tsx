import { ArrowUpRight, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { submit, useResource } from "./api";
import { AnalysisTable, Confirmation, Empty, ErrorMessage, formatDate, label, Loading, PageTitle, Pagination, TableScroll } from "./components";
import type { HistoryRow, Page, Project } from "./types";

const limit = 20;
const statuses = ["pending", "running", "completed", "failed", "cancelled"];
const results = ["passed", "failed", "environment_error", "timeout", "cancelled"];
const categories = ["bug_probable", "test_obsolete", "uncertain"];

export function HistoryPage() {
  const [query, setQuery] = useSearchParams();
  const [revision, setRevision] = useState(0);
  const [deletion, setDeletion] = useState<HistoryRow>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const projects = useResource<Page<Project>>("/api/projects?limit=100");
  const selectedProject = useResource<Project>(query.get("project_id") ? "/api/projects/" + encodeURIComponent(query.get("project_id")!) : null);
  const filtersKey = new URLSearchParams(query);
  filtersKey.delete("offset");
  const params = new URLSearchParams(query);
  params.set("limit", String(limit));
  const page = useResource<Page<HistoryRow>>("/api/analyses?" + params.toString(), revision);
  const projectItems = projects.data?.items ?? [];
  const projectOptions = selectedProject.data && !projectItems.some((item) => item.id === selectedProject.data?.id)
    ? [selectedProject.data, ...projectItems] : projectItems;

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = new URLSearchParams();
    for (const [key, value] of new FormData(event.currentTarget)) {
      if (String(value).trim()) next.set(key, String(value).trim());
    }
    setQuery(next);
  }

  async function remove() {
    if (!deletion) return;
    setBusy(true);
    setError("");
    try {
      await submit("/api/analyses/" + deletion.id, undefined, "DELETE");
      setDeletion(undefined);
      setNotice("L’analyse a été supprimée.");
      if (page.data?.items.length === 1 && page.data.offset > 0) turn(Math.max(0, page.data.offset - limit));
      else setRevision((value) => value + 1);
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  }

  function turn(offset: number) {
    const next = new URLSearchParams(query);
    if (offset) next.set("offset", String(offset)); else next.delete("offset");
    setQuery(next);
  }

  return <>
    <PageTitle title="Historique" description="Retrouve les analyses et leurs rapports dans le stockage actif." />
    <form className="panel filter-panel form-grid" onSubmit={filter} key={filtersKey.toString()}>
      <label>Rechercher<input name="q" type="search" maxLength={256} defaultValue={query.get("q") ?? ""} placeholder="Nom, chemin ou identifiant" /></label>
      <label>Projet<select name="project_id" defaultValue={query.get("project_id") ?? ""}>
        <option value="">Tous les projets</option>
        {query.get("project_id") && !projectOptions.some((item) => String(item.id) === query.get("project_id")) &&
          <option value={query.get("project_id")!}>Projet {query.get("project_id")}</option>}
        {projectOptions.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
      </select></label>
      <SelectFilter labelText="Langage" name="language" values={["python", "java"]} query={query} />
      <SelectFilter labelText="Diagnostic" name="category" values={categories} query={query} />
      <SelectFilter labelText="État de l’analyse" name="status" values={statuses} query={query} />
      <SelectFilter labelText="Résultat d’exécution" name="execution_status" values={results} query={query} />
      <label>Depuis<input name="since" type="date" defaultValue={query.get("since") ?? ""} /></label>
      <label>Jusqu’au<input name="until" type="date" defaultValue={query.get("until") ?? ""} /></label>
      <div className="wide button-row"><button className="button primary" type="submit"><Search size={17} /> Filtrer</button>
        {filtersKey.size > 0 && <Link className="button quiet" to="/history">Réinitialiser</Link>}
      </div>
    </form>
    {notice && <p className="notice success" role="status">{notice}</p>}
    {page.loading && !page.data && <Loading />}
    {page.error && <ErrorMessage message={page.error} retry={() => setRevision(revision + 1)} />}
    {page.data && <section className="panel">
      <div className="section-head"><h2>Analyses enregistrées</h2><span className="muted">{page.data.total}</span></div>
      {!page.data.items.length && filtersKey.size > 0
        ? <Empty title="Aucun résultat pour ces filtres" action={<Link className="minimal-link" to="/history">Réinitialiser les filtres</Link>} />
        : <AnalysisTable rows={page.data.items} actions onDelete={(row) => { setDeletion(row); setError(""); setNotice(""); }} />}
      <Pagination total={page.data.total} limit={limit} offset={page.data.offset} turn={turn} />
    </section>}
    {deletion && <Confirmation title="Supprimer cette analyse ?" description={"Les résultats et artefacts enregistrés de " + deletion.project.name + " seront supprimés."}
      action="Supprimer l’analyse" busy={busy} confirm={() => void remove()} close={() => setDeletion(undefined)}>
      {error && <ErrorMessage message={error} />}
    </Confirmation>}
  </>;
}

function SelectFilter({ labelText, name, values, query }: { labelText: string; name: string; values: string[]; query: URLSearchParams }) {
  return <label>{labelText}<select name={name} defaultValue={query.get(name) ?? ""}>
    <option value="">Tous</option>{values.map((value) => <option key={value} value={value}>{label(value)}</option>)}
  </select></label>;
}

export function ProjectsPage() {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const page = useResource<Page<Project>>("/api/projects?limit=" + limit + "&offset=" + offset, revision);
  return <>
    <PageTitle title="Projets" description="Parcours les projets déjà analysés." action={<Link className="button primary" to="/new">Nouvelle analyse</Link>} />
    {page.loading && !page.data && <Loading />}
    {page.error && <ErrorMessage message={page.error} retry={() => setRevision(revision + 1)} />}
    {page.data && <section className="panel">
      <div className="section-head"><h2>Projets enregistrés</h2><span className="muted">{page.data.total}</span></div>
      {page.data.items.length ? <TableScroll name="Tableau des projets"><table>
        <thead><tr><th>Projet et emplacement</th><th>Langage</th><th>Framework</th><th>Dernière analyse</th><th>Commit</th><th>Historique</th></tr></thead>
        <tbody>{page.data.items.map((project) => <tr key={project.id}>
          <td><strong>{project.name}</strong><small><code>{project.local_path}</code></small></td>
          <td>{label(project.language)}</td><td>{project.framework ?? "—"}</td>
          <td>{project.last_analysis_id ? <Link className="minimal-link" to={"/analyses/" + project.last_analysis_id}>{formatDate(project.last_analyzed_at)}</Link> : "—"}</td>
          <td><code title={project.last_commit ?? undefined}>{project.last_commit?.slice(0, 12) ?? "—"}</code></td>
          <td><Link className="minimal-link" to={"/history?project_id=" + project.id} aria-label={"Historique de " + project.name}>Analyses <ArrowUpRight size={15} /></Link></td>
        </tr>)}</tbody>
      </table></TableScroll> : <Empty title="Aucun projet enregistré" action={<Link className="button secondary" to="/new">Détecter un projet</Link>} />}
      <Pagination total={page.data.total} limit={limit} offset={offset} turn={setOffset} />
    </section>}
  </>;
}
