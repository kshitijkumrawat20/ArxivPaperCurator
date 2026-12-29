const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");
const API_PREFIX = "/api/v1";

export function paperThumbnailUrl(arxivId: string): string {
  return `${API_BASE_URL}${API_PREFIX}/papers/thumbnail?arxiv_id=${encodeURIComponent(arxivId)}`;
}
type ClerkTokenGetter = () => Promise<string | null>;

let clerkTokenGetter: ClerkTokenGetter | null = null;

export function setClerkTokenGetter(getter: ClerkTokenGetter | null): void {
  clerkTokenGetter = getter;
}

// Public leaderboard data is shared by Home and Tasks, including concurrent navigation.
let taskSummary: Promise<TasksSummaryResponse> | undefined;
let taskSummaryExpires = 0;
let lastTaskSummary: TasksSummaryResponse | null = null;
export function getCachedTasksSummary() {
  return Date.now() < taskSummaryExpires ? lastTaskSummary : null;
}
export function getTasksSummary(signal?: AbortSignal): Promise<TasksSummaryResponse> {
  if (!taskSummary || Date.now() >= taskSummaryExpires) {
    taskSummaryExpires = Date.now() + 60000;
    const pending = request<TasksSummaryResponse>("/papers/tasks/summary");
    lastTaskSummary = null;
    taskSummary = pending;
    pending.then(value => { if (taskSummary === pending) lastTaskSummary = value; },
      () => { if (taskSummary === pending) taskSummary = undefined; });
  }
  return taskSummary.then((value) => { signal?.throwIfAborted(); return value; });
}

export interface PaperIngestResponse extends PaperResponse {
  status: "already_indexed" | "ingested";
}

export function ingestPaper(
  arxivId: string,
  signal?: AbortSignal,
): Promise<PaperIngestResponse> {
  return request<PaperIngestResponse>(
    `/papers/ingest/${encodeURIComponent(arxivId)}`,
    { method: "POST", signal },
  );
}

export function getPaperInsights(
  id: string,
  signal?: AbortSignal,
): Promise<PaperInsights> {
  return request<PaperInsights>(
    `/papers/${encodeURIComponent(id)}/insights`,
    { signal },
  );
}

export function generatePaperInsights(id: string): Promise<PaperInsights> {
  return request<PaperInsights>(
    `/papers/${encodeURIComponent(id)}/insights/generate`,
    { method: "POST" },
  );
}

export interface ServiceStatus {
  status: string;
  message?: string | null;
}

export interface HealthResponse {
  status: "ok" | "degraded" | string;
  version: string;
  environment: string;
  service_name: string;
  services: Record<string, ServiceStatus> | null;
}

export interface MetadataPaper {
  upvote_count?: number;
  external_score?: number | null;
  upvoted?: boolean;
  arxiv_id: string;
  title: string;
  abstract: string;
  authors: string[];
  categories: string[];
  published_date: string;
  pdf_url: string;
  source_url: string;
  score?: number | null;
  has_code?: boolean;
  benchmarks_count?: number;
  insight_summary?: PaperInsightSummary | null;
}

export interface DiscoveryResponse {
  query: string;
  total: number;
  size: number;
  from: number;
  papers: MetadataPaper[];
}

export interface DiscoveryParams {
  with_code?: boolean;
  ranking?: "trending" | "top";
  window?: "all" | "week";
  query?: string;
  categories?: string[];
  date_from?: string;
  date_to?: string;
  size?: number;
  offset?: number;
}

export interface ProjectMatchRequest {
  project_description: string;
  project_title?: string | null;
  technologies?: string[];
  research_interests?: string[];
  categories?: string[];
  date_from?: string | null;
  date_to?: string | null;
  top_k?: number;
}

export interface ProjectMatchSignal {
  source_field: "title" | "abstract" | "categories";
  term: string;
  evidence_excerpt: string;
}

export interface ProjectMatchPaper {
  retrieval_rank: number;
  arxiv_id: string;
  title: string;
  abstract_excerpt: string;
  authors: string[];
  categories: string[];
  published_date: string;
  pdf_url?: string | null;
  source_url?: string | null;
  search_score?: number | null;
  match_signals: ProjectMatchSignal[];
}

export interface ProjectMatchResponse {
  query_context: {
    project_title: string | null;
    project_description: string;
    technologies: string[];
    research_interests: string[];
    categories: string[];
    date_from: string | null;
    date_to: string | null;
    search_query: string;
  };
  result_count: number;
  total_candidates: number;
  score_semantics: string;
  message?: string | null;
  papers: ProjectMatchPaper[];
}

export interface ResearchRadarRequest {
  topics: string[];
  categories?: string[];
  lookback_days?: number;
  top_k?: number;
  per_topic_candidate_limit?: number;
}

export interface ResearchRadarSignal {
  topic: string;
  source_field: "title" | "abstract" | "categories";
  evidence_excerpt: string;
}

export interface ResearchRadarPaper {
  arxiv_id: string;
  title: string;
  abstract_excerpt: string;
  authors: string[];
  categories: string[];
  published_date: string;
  pdf_url?: string | null;
  source_url?: string | null;
  overall_rank: number;
  fusion_score: number;
  matched_topics: string[];
  match_signals: ResearchRadarSignal[];
}

export interface ResearchRadarResponse {
  topics: string[];
  date_window: {
    start_date: string;
    end_date: string;
    lookback_days: number;
    semantics: "inclusive publication dates";
  };
  categories: string[];
  result_count: number;
  total_candidates: number;
  fusion_method: string;
  message?: string | null;
  warnings: Array<{ topic: string; message: string }>;
  papers: ResearchRadarPaper[];
}

export interface SearchRequest {
  query: string;
  size?: number;
  from?: number;
  categories?: string[] | null;
  latest_papers?: boolean;
  use_hybrid?: boolean;
  min_score?: number;
}

export interface SearchHit {
  arxiv_id: string;
  title: string;
  authors?: string | null;
  abstract?: string | null;
  published_date?: string | null;
  pdf_url?: string | null;
  score: number;
  highlights?: Record<string, unknown> | null;
  chunk_text?: string | null;
  chunk_id?: string | null;
  section_name?: string | null;
}

export interface SearchResponse {
  query: string;
  total: number;
  hits: SearchHit[];
  size: number;
  from: number;
  search_mode?: string | null;
  error?: string | null;
}

export interface AskRequest {
  query: string;
  top_k?: number;
  use_hybrid?: boolean;
  model?: string | null;
  categories?: string[] | null;
}

export interface AskResponse {
  query: string;
  answer: string;
  sources: string[];
  chunks_used: number;
  search_mode: string;
}

export interface AgenticAskResponse extends AskResponse {
  reasoning_steps: string[];
  retrieval_attempts: number;
  trace_id: string | null;
}

export interface FeedbackRequest {
  trace_id: string;
  score: number;
  comments?: string | null;
}

export interface FeedbackResponse {
  success: boolean;
  message: string;
}

export interface PaperPreparationResponse {
  arxiv_id: string;
  status: "ready";
  parsed: boolean;
  indexed: boolean;
  chunks_indexed: number;
  reused_existing_content: boolean;
}

export interface PaperAskRequest {
  query: string;
  top_k?: number;
  use_hybrid?: boolean;
  model?: string | null;
}

export interface PaperAskResponse {
  query: string;
  answer: string;
  arxiv_id: string;
  source_url: string;
  evidence: Array<{
    chunk_id?: string | null;
    chunk_index?: number | null;
    section_title?: string | null;
    excerpt: string;
  }>;
  chunks_used: number;
  retrieval_mode: "bm25" | "hybrid";
}

export interface DeepDiveRequest {
  model?: string | null;
  top_k?: number;
  use_hybrid?: boolean;
}

export interface PaperBrief {
  executive_summary: string;
  problem_statement: string;
  key_contributions: string[];
  methodology: string;
  experimental_results: string;
  author_stated_limitations: string[];
  system_inferred_caveats: string[];
  implementation_details: string;
  practical_engineering_takeaways: Array<{
    takeaway: string;
    basis: "reported_fact" | "engineering_inference";
  }>;
  evidence_references: Array<{
    chunk_id: string;
    section_name: string | null;
    excerpt: string;
  }>;
  information_gaps: string[];
}

export interface DeepDiveResponse {
  evidence_chunks?: Array<{ chunk_id: string; section_name: string; chunk_text: string }>;
  arxiv_id: string;
  source_url: string;
  model: string;
  prompt_version: string;
  retrieval_mode: "bm25" | "hybrid";
  chunks_used: number;
  cached: boolean;
  brief: PaperBrief;
}

export interface PaperInsights {
  arxiv_id: string;
  created_at?: string | null;
  updated_at?: string | null;
  triage: {
    problem: string;
    core_delta: string;
    main_result: string;
    limitations: string[];
  };
  methods: string[];
  huggingface_links: Array<{
    url: string;
    type: "model" | "dataset" | "space";
    id: string;
  }>;
  code_repositories: Array<{
    url: string;
    owner: string;
    repo: string;
    is_official: boolean;
    stars: number | null;
    language: string | null;
    description: string | null;
  }>;
  benchmarks: Array<{
    task: string;
    dataset: string;
    metric: string;
    score: string;
    baseline_score: string | null;
    numeric_value: number | null;
    higher_is_better: boolean;
  }>;
  reproducibility_specs: {
    model_parameters: string | null;
    datasets: string[];
    compute_hardware: string | null;
    hyperparameters: Record<string, string>;
  };
  key_equations: Array<{
    latex: string;
    name: string;
    explanation: string;
    symbols: Array<{ symbol: string; meaning: string }>;
  }>;
}

export interface PaperInsightSummary {
  has_code: boolean;
  top_repo: string | null;
  huggingface_count: number;
  benchmarks_count: number;
  tldr_problem: string | null;
  tasks: string[];
  methods: string[];
}

export interface TaskBenchmarkResult {
  arxiv_id: string;
  title: string;
  published_date: string;
  metric: string;
  score: string;
  baseline_score: string | null;
  numeric_value: number | null;
  higher_is_better: boolean;
}

export interface TaskBenchmarkGroup {
  task: string;
  dataset: string;
  results: TaskBenchmarkResult[];
}

export interface TasksSummaryResponse {
  total_groups: number;
  groups: TaskBenchmarkGroup[];
}

export interface PaperResponse {
  upvote_count?: number;
  external_score?: number | null;
  upvoted?: boolean;
  id: string;
  arxiv_id: string;
  title: string;
  authors: string[];
  abstract: string;
  categories: string[];
  published_date: string;
  pdf_url: string;
  raw_text?: string | null;
  sections?: Array<Record<string, unknown>> | null;
  references?: Array<Record<string, unknown>> | null;
  parser_used?: string | null;
  parser_metadata?: Record<string, unknown> | null;
  pdf_processed: boolean;
  pdf_processing_date?: string | null;
  created_at: string;
  updated_at: string;
  insight_summary?: PaperInsightSummary | null;
}

export interface PaperSearchResponse {
  papers: PaperResponse[];
  total: number;
}

export interface UserProfile {
  user_id: string;
  email: string | null;
  daily_credits_remaining: number;
  credits_reset_at: string;
  saved_papers_count: number;
  saved_projects_count: number;
}

export interface SavedPaper {
  id: string;
  user_id: string;
  arxiv_id: string;
  notes: string | null;
  created_at: string;
}

export interface SavedProject {
  id: string;
  user_id: string;
  name: string;
  description: string;
  tech_stack: string[];
  constraints: Record<string, unknown>;
  created_at: string;
}

export interface SavedProjectRequest {
  name: string;
  description: string;
  tech_stack?: string[];
  constraints?: Record<string, unknown>;
}

export interface PaperPreview {
  upvote_count?: number;
  external_score?: number | null;
  upvoted?: boolean;
  arxiv_id: string;
  title: string;
  abstract?: string;
  abstract_excerpt?: string;
  authors?: string | string[];
  categories?: string[];
  published_date?: string;
  pdf_url?: string | null;
  source_url?: string | null;
  score?: number | null;
  search_score?: number | null;
  fusion_score?: number;
  overall_rank?: number;
  retrieval_rank?: number;
  has_code?: boolean;
  benchmarks_count?: number;
  insight_summary?: PaperInsightSummary | null;
  matched_topics?: string[];
  match_signals?: Array<{
    source_field?: string;
    term?: string;
    topic?: string;
    evidence_excerpt: string;
  }>;
}

export type StreamEvent =
  | { sources: string[]; chunks_used: number; search_mode: string }
  | { chunk: string }
  | { answer: string; done: true; sources?: string[] }
  | { error: string };

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly detail?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function readErrorDetail(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

function errorMessage(detail: unknown, status: number): string {
  if (typeof detail === "string" && detail) return detail;
  if (typeof detail === "object" && detail !== null) {
    if ("detail" in detail) {
      const nested = detail.detail;
      if (typeof nested === "string") return nested;
      if (
        typeof nested === "object" &&
        nested !== null &&
        "message" in nested &&
        typeof nested.message === "string"
      ) {
        return nested.message;
      }
    }
    if ("message" in detail && typeof detail.message === "string") {
      return detail.message;
    }
  }
  return `API request failed (${status})`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  await addAuthorizationHeader(headers);

  const response = await fetch(`${API_BASE_URL}${API_PREFIX}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (typeof window !== "undefined" && response.ok && consumesCredit(init?.method, path)) {
    window.dispatchEvent(new Event("curator:workspace-refresh"));
  }
  if (!response.ok) {
    const detail = await readErrorDetail(response);
    throw new ApiError(errorMessage(detail, response.status), response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

async function addAuthorizationHeader(headers: Headers): Promise<void> {
  if (headers.has("Authorization") || typeof window === "undefined") return;
  const token = await clerkTokenGetter?.();
  if (token) headers.set("Authorization", `Bearer ${token}`);
}

function consumesCredit(method: string | undefined, path: string): boolean {
  if ((method ?? "GET").toUpperCase() !== "POST") return false;
  return (
    path === "/ask" || path === "/ask-agentic" ||
    /^\/papers\/[^/]+\/(?:ask|deep-dive)$/.test(path)
  );
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>("/health", { signal });
}

export function discover(params: DiscoveryParams, signal?: AbortSignal): Promise<DiscoveryResponse> {
  const query = new URLSearchParams();
  if (params.with_code) query.set("with_code", "true");
  if (params.ranking) query.set("ranking", params.ranking);
  if (params.window) query.set("window", params.window);
  if (params.query !== undefined) query.set("query", params.query);
  params.categories?.forEach((category) => query.append("categories", category));
  if (params.date_from) query.set("date_from", params.date_from);
  if (params.date_to) query.set("date_to", params.date_to);
  if (params.size !== undefined) query.set("size", String(params.size));
  if (params.offset !== undefined) query.set("offset", String(params.offset));
  return request<DiscoveryResponse>(`/papers/discover?${query.toString()}`, { signal });
}

export function matchProject(
  payload: ProjectMatchRequest,
): Promise<ProjectMatchResponse> {
  return request<ProjectMatchResponse>("/papers/match-project", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function researchRadar(
  payload: ResearchRadarRequest,
): Promise<ResearchRadarResponse> {
  return request<ResearchRadarResponse>("/papers/radar", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function searchPapers(
  payload: SearchRequest,
  signal?: AbortSignal,
): Promise<SearchResponse> {
  return request<SearchResponse>("/search/", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function ask(payload: AskRequest): Promise<AskResponse> {
  return request<AskResponse>("/ask", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function askAgentic(
  payload: AskRequest,
): Promise<AgenticAskResponse> {
  return request<AgenticAskResponse>("/ask-agentic", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

function parseEventBlock(block: string): StreamEvent | null {
  const data = block
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trimStart())
    .join("\n");
  if (!data) return null;
  return JSON.parse(data) as StreamEvent;
}

export async function* streamAsk(
  payload: AskRequest,
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const headers = new Headers({ "Content-Type": "application/json" });
  await addAuthorizationHeader(headers);
  const response = await fetch(`${API_BASE_URL}${API_PREFIX}/stream`, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    signal,
    cache: "no-store",
  });
  if (!response.ok) {
    const detail = await readErrorDetail(response);
    throw new ApiError(
      errorMessage(detail, response.status),
      response.status,
      detail,
    );
  }
  if (!response.body) throw new Error("Streaming response has no readable body");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const event = parseEventBlock(buffer.slice(0, boundary));
        if (event && "done" in event && event.done) window.dispatchEvent(new Event("curator:workspace-refresh"));
        if (event) yield event;
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf("\n\n");
      }
      if (done) break;
    }
    if (buffer.trim()) {
      const event = parseEventBlock(buffer);
      if (event) yield event;
    }
  } finally {
    reader.releaseLock();
  }
}

export function submitFeedback(
  payload: FeedbackRequest,
): Promise<FeedbackResponse> {
  return request<FeedbackResponse>("/feedback", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function preparePaper(id: string): Promise<PaperPreparationResponse> {
  return request<PaperPreparationResponse>(
    `/papers/${encodeURIComponent(id)}/prepare`,
    { method: "POST" },
  );
}

export function askAboutPaper(
  id: string,
  payload: PaperAskRequest,
): Promise<PaperAskResponse> {
  return request<PaperAskResponse>(`/papers/${encodeURIComponent(id)}/ask`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getCachedDeepDive(id: string, signal?: AbortSignal) {
  return request<DeepDiveResponse>(`/papers/${encodeURIComponent(id)}/deep-dive`, { signal });
}

export function getDeepDive(
  id: string,
  payload: DeepDiveRequest = {},
): Promise<DeepDiveResponse> {
  return request<DeepDiveResponse>(
    `/papers/${encodeURIComponent(id)}/deep-dive`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

type VoteState = { upvote_count: number; upvoted: boolean };
export function getVote(id: string, signal?: AbortSignal) {
  return request<VoteState>(`/papers/${encodeURIComponent(id)}/upvote`, { signal });
}
export function setVote(id: string, desired: boolean) {
  return request<VoteState>(`/papers/${encodeURIComponent(id)}/upvote?upvoted=${desired}`, { method: "POST" });
}

export function getPaper(
  id: string,
  signal?: AbortSignal,
): Promise<PaperResponse> {
  return request<PaperResponse>(`/papers/${encodeURIComponent(id)}`, {
    signal,
  });
}

export function listPapers(
  params: { limit?: number; offset?: number } = {},
): Promise<PaperSearchResponse> {
  const query = new URLSearchParams();
  if (params.limit !== undefined) query.set("limit", String(params.limit));
  if (params.offset !== undefined) query.set("offset", String(params.offset));
  return request<PaperSearchResponse>(`/papers/?${query.toString()}`);
}

export function getMyProfile(): Promise<UserProfile> {
  return request<UserProfile>("/me");
}

export function listSavedPapers(): Promise<SavedPaper[]> {
  return request<SavedPaper[]>("/me/saved-papers");
}

export function savePaper(
  payload: { arxiv_id: string; notes?: string | null },
): Promise<SavedPaper> {
  return request<SavedPaper>("/me/saved-papers", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function removeSavedPaper(arxivId: string): Promise<void> {
  return request<void>(`/me/saved-papers/${encodeURIComponent(arxivId)}`, {
    method: "DELETE",
  });
}

export function listSavedProjects(): Promise<SavedProject[]> {
  return request<SavedProject[]>("/me/projects");
}

export function createSavedProject(
  payload: SavedProjectRequest,
): Promise<SavedProject> {
  return request<SavedProject>("/me/projects", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function removeSavedProject(projectId: string): Promise<void> {
  return request<void>(`/me/projects/${encodeURIComponent(projectId)}`, {
    method: "DELETE",
  });
}

export interface CreditPack {
  pack_id: "starter" | "researcher";
  name: string;
  credits: number;
  amount_cents: number;
  currency: string;
}

export interface CreditActivity {
  id: string;
  type: string;
  delta: number;
  balance_after: number;
  created_at: string;
  session_id: string | null;
  pack_id?: string | null;
}

export const getCreditPacks = (signal?: AbortSignal) =>
  request<{ balance: number | null; packs: CreditPack[] }>("/billing/packs", { signal });
export const getCreditHistory = (signal?: AbortSignal) => request<CreditActivity[]>("/billing/history", { signal });
export const buyCreditPack = (pack_id: CreditPack["pack_id"]) =>
  request<{ checkout_url: string; session_id: string }>("/billing/checkout", {
    method: "POST", body: JSON.stringify({ pack_id }),
  });

export function isOutOfCredits(error: unknown): boolean {
  if (!(error instanceof ApiError) || typeof error.detail !== "object" || error.detail === null) {
    return false;
  }
  const detail = error.detail as { code?: string; detail?: { code?: string } };
  return (detail.detail?.code ?? detail.code) === "credits_exhausted";
}
