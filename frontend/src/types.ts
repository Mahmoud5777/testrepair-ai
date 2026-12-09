export interface Project {
  id: number;
  name: string;
  local_path: string;
  language: string | null;
  framework: string | null;
  build_tool: string | null;
  last_analyzed_at: string;
  last_analysis_id: string | null;
  last_commit: string | null;
}

export interface Activity {
  task: "analyze" | "generate" | "apply" | "validate";
  state: string;
  stage: string;
  error: string | null;
  updated_at: string;
}

export interface Status {
  id: string;
  status: string;
  activity: Activity | null;
  summary: string | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface HistoryRow extends Status {
  project: Project;
  head_ref: string | null;
  origin: string;
  execution_status: string | null;
  diagnosis_categories: string[];
  diagnostic_status: string | null;
  patch_status: { id: number; review: string; application: string } | null;
  validation_status: string | null;
}

export interface Page<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}

export interface Dashboard {
  total_analyses: number;
  statuses: Record<string, number>;
  diagnoses: Record<string, number>;
  proposed_patches: number;
  validated_patches: number;
  repair_success_rate: number | null;
  average_execution_seconds: number | null;
  providers: { provider: string; calls: number; errors: number }[];
  recent_analyses: HistoryRow[];
  recent_projects: Project[];
}

export interface GitState {
  status: string;
  is_repository?: boolean;
  repository_root?: string | null;
  branch?: string | null;
  current_commit?: string | null;
  base_ref?: string | null;
  head_ref?: string | null;
  working_tree_status?: string;
  untracked_files?: string[];
  warnings?: string[];
  local_changes?: { path: string; index_status: string; worktree_status: string }[];
  recent_commits?: { commit: string; sha?: string; subject: string }[];
  comparison?: {
    status: string;
    base_ref: string | null;
    head_ref: string | null;
    changed_files?: { path: string; status: string; hunks: { old_start: number; old_count: number; new_start: number; new_count: number; lines: string[] }[] }[];
  };
}

export interface Detection {
  project: {
    path: string;
    name: string;
    language: string | null;
    test_framework: string | null;
    dependency_manager: string | null;
    python_version: string | null;
    python_version_source: string | null;
    java?: { java_version: string | null; status: string; modules: string[]; build_tools: string[] };
    warnings: string[];
    test_directories: string[];
    virtual_environments: { path: string; python_version: string | null; interpreter: string | null }[];
  };
  git: GitState;
}

export interface TestCase {
  id?: number;
  name: string;
  classname: string | null;
  status: string;
  duration_seconds: number | null;
  error: string | null;
  stack_trace: string | null;
}

export interface Execution {
  id: number;
  framework: string;
  phase: string;
  status: string;
  command: string[];
  error?: string | null;
  test_cases: TestCase[];
  details?: Record<string, unknown>;
}

export interface Evidence {
  id: string;
  kind: string;
  detail: string;
  file?: string | null;
  line?: number | null;
  lines?: string[];
}

export interface Diagnosis {
  diagnostic_id: string;
  test_name: string | null;
  error_message?: string | null;
  evidence: Evidence[];
  contract?: {
    business_category: string | null;
    technical_status: string;
    confidence: string;
    summary: string;
    explanation: string | null;
    expected_behavior: string | null;
    observed_behavior: string | null;
    missing_information: string[];
    requirement_ids: string[];
  };
}

export interface DiagnosisReport {
  summary?: string;
  diagnostic_status?: string;
  diagnostics: Diagnosis[];
  warnings?: string[];
  requirements?: { items?: { id: string; text: string; relative_path: string; start_line: number }[] };
  comparison?: {
    status: string;
    reason?: string;
    observations?: { id: string; name: string; base_status: string; head_status: string }[];
  };
}

export interface Artifact {
  id: string;
  filename: string;
  kind: string;
  size_bytes: number;
  status?: string;
}

export interface Patch {
  id: number;
  review_status: string;
  application_status: string;
  patch_type: string;
  files: string[];
  diff: string | null;
  details: {
    workflow_version?: number;
    explanation?: string;
    risk?: string;
    guardrails?: { code: string; status: string; detail: string }[];
    warnings?: string[];
    application?: { workspace_path?: string };
  };
}

export interface ValidationStage {
  status: string;
  error?: string | null;
  cases: TestCase[];
  execution?: { command?: string[] };
}

export interface Validation {
  id?: number;
  status: string;
  error: string | null;
  details: {
    outcome?: string;
    compilation?: ValidationStage;
    targeted?: ValidationStage;
    full?: ValidationStage;
    original_integrity?: string;
    comparison?: { regressions: string[]; limitations: string[] };
  };
}

export interface Analysis extends Status {
  project: Project;
  base_ref: string | null;
  head_ref: string | null;
  working_tree_status: string | null;
  options: { git?: GitState; execution?: { workspace?: Record<string, unknown>; error_kind?: string | null } };
  test_executions: Execution[];
  failure_reports: DiagnosisReport[];
  patches: Patch[];
  validations: Validation[];
  artifacts: Artifact[];
}

export interface RepairReport {
  diagnosis: DiagnosisReport | null;
  patch: Patch | null;
  validation: Validation;
  warnings: string[];
  limitations: string[];
  decisions: { status: string; reason?: string }[];
}

export type ProviderName = "groq" | "gemini" | "openrouter";

export interface RuntimeSettings {
  test_timeout: number;
  provider_timeout: number;
  provider_retries: number;
  failover: "sequential" | "first";
  keep_workspace: boolean;
  storage_path: string | null;
}

export interface ProviderStatus {
  name: ProviderName;
  enabled: boolean;
  model: string | null;
  state: string;
  credential_configured: boolean;
  credential_source: "environment" | "local" | null;
  requires_free_tier_confirmation: boolean;
  free_tier_confirmed: boolean | null;
}

export interface Settings {
  order: string[];
  providers: ProviderStatus[];
  runtime: RuntimeSettings;
  active_storage: string;
  overrides: string[];
  docker: { status: string; detail: string; executor_available?: boolean };
}
