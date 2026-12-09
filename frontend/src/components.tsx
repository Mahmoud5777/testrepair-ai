import { AlertCircle, ArrowLeft, ArrowRight, LoaderCircle, Trash2 } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { HistoryRow, Status } from "./types";

const labels: Record<string, string> = {
  pending: "En attente", queued: "En file", running: "En cours", completed: "Terminée",
  failed: "Échec", cancelled: "Annulée", interrupted: "Interrompue", cancelling: "Annulation demandée",
  passed: "Réussi", skipped: "Ignoré", error: "Erreur", tests_failed: "Tests en échec",
  tests_passed: "Tests réussis", timeout: "Délai dépassé", environment_error: "Erreur d’environnement",
  bug_probable: "Bug probable", test_obsolete: "Test obsolète", uncertain: "Incertain",
  pending_review: "À revoir", approved: "Approuvé", rejected: "Rejeté", proposed: "Proposé",
  applying: "Application en cours", applied: "Appliqué à la copie", not_run: "Non exécuté",
  no_tests: "Aucun test collecté", no_failures: "Aucun échec", clean: "Propre", dirty: "Modifié",
  accepted: "Accepté", configured: "Configuré", provider_disabled: "Désactivé",
  missing_credentials: "Clé absente", free_tier_unconfirmed: "Offre gratuite à confirmer",
  model_not_free: "Modèle hors politique", unchanged: "Original intact",
  python: "Python", java: "Java", pip: "pip", maven: "Maven", gradle: "Gradle",
  groq: "Groq", gemini: "Google Gemini", openrouter: "OpenRouter", ollama: "Ollama",
  high: "élevée", medium: "moyenne", low: "faible", base: "Base", head: "Tête",
  validation: "Validation", unavailable: "Indisponible", responded: "Réponse reçue", bounded: "limité",
  secrets: "Secrets", paths_and_diff: "Chemins et diff", syntax: "Syntaxe", test_disabling: "Activation des tests",
  assertions: "Assertions", scope: "Portée", semantic_risk: "Risque sémantique",
};

export function label(status: string | null | undefined): string {
  return status ? labels[status] ?? status.replaceAll("_", " ") : "Indisponible";
}

export function displayStatus(value: Status): string {
  const state = value.activity?.state;
  return state && ["queued", "running", "cancelling", "interrupted"].includes(state) ? state : value.status;
}

export function isActive(value: Status | undefined): boolean {
  return !!value && (["queued", "running", "cancelling"].includes(value.activity?.state ?? "") || value.status === "running");
}

export function Pill({ status }: { status?: string | null }) {
  const tone = ["completed", "passed", "approved", "applied", "configured", "tests_passed", "unchanged"].includes(status ?? "")
    ? "good" : ["failed", "error", "environment_error", "timeout", "tests_failed", "rejected"].includes(status ?? "")
      ? "bad" : ["uncertain", "bug_probable", "test_obsolete", "pending_review", "interrupted"].includes(status ?? "")
        ? "warn" : ["running", "queued", "cancelling"].includes(status ?? "") ? "active" : "neutral";
  return <span className={"pill " + tone}><span aria-hidden="true" />{label(status)}</span>;
}

export function PageTitle({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return <header className="page-head">
    <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    {action}
  </header>;
}

export function Loading() {
  return <div className="loading" role="status"><LoaderCircle size={18} className="spin" /> Chargement…</div>;
}

export function ErrorMessage({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="notice error" role="alert"><AlertCircle size={18} /><span>{message}</span>
    {retry && <button type="button" className="button quiet" onClick={retry}>Réessayer</button>}
  </div>;
}

export function Empty({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return <div className="empty"><p className="empty-title">{title}</p>{description && <p>{description}</p>}{action}</div>;
}

export function Confirmation({ title, description, action, children, busy, close, confirm }:
  { title: string; description: string; action: string; children?: ReactNode; busy?: boolean; close: () => void; confirm: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => { if (dialog?.open) dialog.close(); };
  }, []);
  return <dialog className="confirmation" ref={ref} aria-labelledby={titleId} aria-describedby={descriptionId} aria-busy={busy} onCancel={(event) => {
    event.preventDefault();
    if (!busy) close();
  }}>
    <h2 id={titleId}>{title}</h2><p id={descriptionId}>{description}</p>{children}
    <div className="dialog-actions">
      <button type="button" className="button secondary" disabled={busy} autoFocus onClick={close}>Annuler</button>
      <button type="button" className="button primary" disabled={busy} onClick={confirm}>{busy ? "En cours…" : action}</button>
    </div>
  </dialog>;
}

export function formatDate(value: string) {
  return new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

export function duration(seconds: number | null | undefined) {
  if (seconds == null) return "—";
  if (seconds < 60) return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 }).format(seconds) + " s";
  return Math.floor(seconds / 60) + " min " + Math.floor(seconds % 60) + " s";
}

export function TableScroll({ name, children }: { name: string; children: ReactNode }) {
  return <div className="table-wrap" tabIndex={0} role="region" aria-label={name}>{children}</div>;
}

export function AnalysisTable({ rows, actions = false, onDelete }: { rows: HistoryRow[]; actions?: boolean; onDelete?: (row: HistoryRow) => void }) {
  if (!rows.length) return <Empty title="Aucune analyse à afficher" />;
  return <TableScroll name="Tableau des analyses"><table>
    <thead><tr><th>Projet</th><th>État</th><th>Tests</th><th>Diagnostic</th><th>Créée le</th>{actions && <th>Rapport</th>}{onDelete && <th>Supprimer</th>}</tr></thead>
    <tbody>{rows.map((row) => <tr key={row.id}>
      <td><Link className="row-link" to={"/analyses/" + row.id}>{row.project.name}</Link><small>{row.project.language ? label(row.project.language) : "Projet externe"}</small></td>
      <td><Pill status={displayStatus(row)} /></td>
      <td><Pill status={row.execution_status} /></td>
      <td>{row.diagnosis_categories.length ? row.diagnosis_categories.map(label).join(", ") : label(row.diagnostic_status)}</td>
      <td className="date">{formatDate(row.created_at)}</td>
      {actions && <td><a className="minimal-link" href={"/api/analyses/" + row.id + "/report?download=true"}>JSON</a></td>}
      {onDelete && <td><button type="button" className="button secondary icon" disabled={isActive(row)}
        aria-label={"Supprimer l’analyse de " + row.project.name} onClick={() => onDelete(row)}><Trash2 size={16} /></button></td>}
    </tr>)}</tbody>
  </table></TableScroll>;
}

export function Pagination({ total, limit, offset, turn }: { total: number; limit: number; offset: number; turn: (offset: number) => void }) {
  if (!total) return null;
  return <nav className="pagination" aria-label="Pagination">
    <button type="button" className="button secondary compact" disabled={!offset} onClick={() => turn(Math.max(0, offset - limit))}><ArrowLeft size={15} /> Précédent</button>
    <span>{offset + 1} à {Math.min(offset + limit, total)} sur {total}</span>
    <button type="button" className="button secondary compact" disabled={offset + limit >= total} onClick={() => turn(offset + limit)}>Suivant <ArrowRight size={15} /></button>
  </nav>;
}
