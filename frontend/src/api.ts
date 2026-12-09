import { useEffect, useState } from "react";

type ApiProblem = { code?: string; message?: string; fields?: { field: string; type: string }[] };

const problemText: Record<string, string> = {
  not_found: "Cet élément est introuvable dans le stockage actif.",
  internal_error: "Le serveur local n’a pas pu terminer cette opération.",
  queue_unavailable: "La file d’exécution est pleine. Réessaie quand une analyse est terminée.",
  origin_denied: "Cette action est réservée à l’interface locale configurée.",
};

async function request(path: string, options: RequestInit = {}): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new Error("Le serveur local est inaccessible. Vérifie que l’API TestRepair est démarrée.");
  }
  if (!response.ok) {
    const body: ApiProblem = await response.json().catch(() => ({}));
    if (body.fields?.length) {
      if (body.fields.some((field) => field.field.endsWith("trust_project"))) {
        throw new Error("Confirme que tu autorises l’exécution du code de ce projet.");
      }
      throw new Error("Vérifie les champs indiqués par le serveur (" + body.fields.map((field) => field.field).join(", ") + ").");
    }
    if (body.message === "Choose a storage directory outside the inspected project and its Git repository.") {
      throw new Error("Choisis dans Paramètres un stockage situé hors du projet et de son dépôt Git, puis redémarre l’API.");
    }
    throw new Error(problemText[body.code ?? ""] ?? body.message ?? "L’opération a échoué.");
  }
  return response;
}

export async function json<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await request(path, options);
  return response.status === 204 ? undefined as T : await response.json() as T;
}

export async function text(path: string, signal: AbortSignal): Promise<string> {
  return (await request(path, { signal })).text();
}

export function submit<T>(path: string, body?: unknown, method = "POST"): Promise<T> {
  return json<T>(path, {
    method,
    ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
}

export function useResource<T>(path: string | null, revision = 0) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string; loading: boolean }>({
    path: null, loading: false,
  });
  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    setState((previous) => ({ path, data: previous.path === path ? previous.data : undefined, loading: true }));
    json<T>(path, { signal: controller.signal }).then(
      (data) => { if (!controller.signal.aborted) setState({ path, data, loading: false }); },
      (error: Error) => { if (!controller.signal.aborted) setState({ path, error: error.message, loading: false }); },
    );
    return () => controller.abort();
  }, [path, revision]);
  return state.path === path ? state : { data: undefined, error: undefined, loading: path !== null };
}
