"use client";

import {
  ArrowRight,
  BookmarkPlus,
  FolderOpen,
  FlaskConical,
  Loader2,
  Sparkles,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { PaperCard } from "@/components/paper-card";
import { ErrorBanner, ProgressList } from "@/components/request-status";
import {
  ApiError,
  matchProject,
  type ProjectMatchRequest,
  type ProjectMatchResponse,
} from "@/lib/api";

const samples = [
  {
    label: "AI research assistant",
    title: "Evidence-grounded research assistant",
    description:
      "A research assistant that retrieves scientific literature, answers questions with citations, and identifies gaps in evidence using large language models.",
    technologies: ["large language models", "retrieval augmented generation", "vector search"],
    interests: ["scientific question answering", "citation grounding"],
    categories: ["cs.AI", "cs.CL", "cs.IR"],
  },
  {
    label: "Efficient inference",
    title: "Efficient LLM inference",
    description:
      "Methods for reducing memory use and inference latency in transformer language models, including quantization, pruning, and optimized attention kernels.",
    technologies: ["transformers", "quantization", "efficient attention"],
    interests: ["model compression", "inference optimization"],
    categories: ["cs.LG", "cs.DC"],
  },
  {
    label: "Medical imaging",
    title: "Robust medical image analysis",
    description:
      "A robust medical image analysis pipeline using self-supervised learning and vision transformers to detect disease from limited labeled data.",
    technologies: ["vision transformers", "self-supervised learning"],
    interests: ["medical imaging", "robustness"],
    categories: ["cs.CV", "eess.IV"],
  },
];

const categoryOptions = ["cs.AI", "cs.LG", "cs.CL", "cs.CV", "cs.IR", "cs.DC", "stat.ML"];

function splitList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export default function ProjectMatcherPage() {
  const router = useRouter();
  const { user, savedProjects, createProject } = useAuth();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [technologies, setTechnologies] = useState("");
  const [interests, setInterests] = useState("");
  const [categories, setCategories] = useState<string[]>([]);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [topK, setTopK] = useState(10);
  const [response, setResponse] = useState<ProjectMatchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedSavedProject, setSelectedSavedProject] = useState("");
  const [savingProject, setSavingProject] = useState(false);
  const [savedProjectMessage, setSavedProjectMessage] = useState<string | null>(null);

  function applySample(sample: (typeof samples)[number]) {
    setTitle(sample.title);
    setDescription(sample.description);
    setTechnologies(sample.technologies.join(", "));
    setInterests(sample.interests.join(", "));
    setCategories(sample.categories);
    setError(null);
  }

  function toggleCategory(category: string) {
    setCategories((current) =>
      current.includes(category)
        ? current.filter((value) => value !== category)
        : [...current, category],
    );
  }

  function buildRequest(): ProjectMatchRequest {
    return {
      project_title: title.trim() || null,
      project_description: description.trim(),
      technologies: splitList(technologies),
      research_interests: splitList(interests),
      categories,
      date_from: dateFrom || null,
      date_to: dateTo || null,
      top_k: topK,
    };
  }

  function loadSavedProject(projectId: string) {
    setSelectedSavedProject(projectId);
    const project = savedProjects.find((item) => item.id === projectId);
    if (!project) return;
    const constraints = project.constraints;
    const listValue = (value: unknown) =>
      Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
    setTitle(project.name);
    setDescription(project.description);
    setTechnologies(project.tech_stack.join(", "));
    setInterests(listValue(constraints.research_interests).join(", "));
    setCategories(listValue(constraints.categories));
    setDateFrom(typeof constraints.date_from === "string" ? constraints.date_from : "");
    setDateTo(typeof constraints.date_to === "string" ? constraints.date_to : "");
    setTopK(typeof constraints.top_k === "number" ? constraints.top_k : 10);
    setSavedProjectMessage(`Loaded “${project.name}”.`);
  }

  async function saveCurrentProject() {
    if (!user) {
      router.push("/login");
      return;
    }
    if (!description.trim()) {
      setSavedProjectMessage("Add a project description before saving.");
      return;
    }
    setSavingProject(true);
    setSavedProjectMessage(null);
    try {
      const project = await createProject({
        name: title.trim() || description.trim().slice(0, 80),
        description: description.trim(),
        tech_stack: splitList(technologies),
        constraints: {
          research_interests: splitList(interests),
          categories,
          date_from: dateFrom || null,
          date_to: dateTo || null,
          top_k: topK,
        },
      });
      setSelectedSavedProject(project.id);
      setSavedProjectMessage("Project saved to your workspace.");
    } catch (saveError) {
      setSavedProjectMessage(
        saveError instanceof Error ? saveError.message : "Could not save this project.",
      );
    } finally {
      setSavingProject(false);
    }
  }

  async function runMatch(payload: ProjectMatchRequest) {
    setLoading(true);
    setError(null);
    setResponse(null);
    try {
      const result = await matchProject(payload);
      setResponse(result);
    } catch (requestError) {
      setError(
        requestError instanceof ApiError
          ? requestError.message
          : "Project matching is temporarily unavailable.",
      );
      setResponse(null);
    } finally {
      setLoading(false);
    }
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runMatch(buildRequest());
  }

  return (
    <div className="mx-auto max-w-[1320px]">
      <header className="mb-7">
        <div className="mb-3 flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-indigo-300/75">
          <FlaskConical size={13} /> Metadata-first discovery
        </div>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-[-0.035em] text-zinc-100 sm:text-[30px]">
              Project matcher
            </h1>
            <p className="mt-2 max-w-[640px] text-sm leading-6 text-zinc-500">
              Translate your project into a research profile and find closely
              related papers across title, abstract, and category metadata.
            </p>
          </div>
          <div className="rounded-lg border border-zinc-800/80 bg-zinc-900/50 px-3 py-2 font-mono text-[10px] text-zinc-600">
            BM25 metadata ranking
          </div>
        </div>
      </header>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(330px,0.82fr)_minmax(0,1.35fr)]">
        <form onSubmit={(event) => void submit(event)} className="surface-card rounded-xl p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-medium text-zinc-200">Your project</h2>
            <Sparkles size={15} className="text-indigo-300/70" />
          </div>
          <div className="mb-5 rounded-lg border border-zinc-800/80 bg-zinc-950/45 p-3">
            <label htmlFor="saved-project" className="mb-2 flex items-center gap-1.5 text-[10px] text-zinc-500">
              <FolderOpen size={12} /> Saved project
            </label>
            <div className="flex gap-2">
              <select
                id="saved-project"
                value={selectedSavedProject}
                onChange={(event) => loadSavedProject(event.target.value)}
                disabled={!user || savedProjects.length === 0}
                className="focus-ring min-w-0 flex-1 rounded-lg border border-zinc-800 bg-zinc-900/70 px-2.5 py-2 text-[11px] text-zinc-300 outline-none disabled:text-zinc-600"
              >
                <option value="">
                  {!user ? "Sign in to load saved projects" : "Choose a saved project"}
                </option>
                {savedProjects.map((project) => (
                  <option key={project.id} value={project.id}>{project.name}</option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => void saveCurrentProject()}
                disabled={savingProject}
                title="Save current project profile"
                className="focus-ring inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-indigo-300/15 bg-indigo-300/[0.05] px-2.5 text-[10px] text-indigo-100/80 transition hover:border-indigo-300/30 disabled:opacity-50"
              >
                <BookmarkPlus size={13} /> {savingProject ? "Saving" : "Save"}
              </button>
            </div>
            {savedProjectMessage && (
              <p role="status" className="mt-2 text-[10px] text-zinc-500">{savedProjectMessage}</p>
            )}
          </div>
          <label className="mb-1.5 block text-[11px] text-zinc-500" htmlFor="project-title">
            Project title <span className="text-zinc-700">optional</span>
          </label>
          <input
            id="project-title"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            maxLength={200}
            placeholder="e.g. Evidence-grounded research assistant"
            className="focus-ring mb-4 w-full rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2.5 text-xs text-zinc-200 outline-none placeholder:text-zinc-700"
          />
          <label className="mb-1.5 block text-[11px] text-zinc-500" htmlFor="project-description">
            Project description <span className="text-rose-300/70">*</span>
          </label>
          <textarea
            id="project-description"
            required
            minLength={1}
            maxLength={2000}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="Describe the problem, approach, and intended outcome..."
            rows={5}
            className="focus-ring w-full resize-y rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2.5 text-xs leading-relaxed text-zinc-200 outline-none placeholder:text-zinc-700"
          />
          <div className="mt-1 text-right font-mono text-[9px] text-zinc-700">
            {description.length}/2000
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-[11px] text-zinc-500" htmlFor="technologies">
                Technologies
              </label>
              <input
                id="technologies"
                value={technologies}
                onChange={(event) => setTechnologies(event.target.value)}
                placeholder="Comma-separated"
                className="focus-ring w-full rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2.5 text-xs text-zinc-200 outline-none placeholder:text-zinc-700"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-[11px] text-zinc-500" htmlFor="interests">
                Research interests
              </label>
              <input
                id="interests"
                value={interests}
                onChange={(event) => setInterests(event.target.value)}
                placeholder="Comma-separated"
                className="focus-ring w-full rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2.5 text-xs text-zinc-200 outline-none placeholder:text-zinc-700"
              />
            </div>
          </div>

          <div className="mt-4">
            <div className="mb-2 text-[11px] text-zinc-500">arXiv categories</div>
            <div className="flex flex-wrap gap-1.5">
              {categoryOptions.map((category) => {
                const active = categories.includes(category);
                return (
                  <button
                    type="button"
                    key={category}
                    onClick={() => toggleCategory(category)}
                    className={`focus-ring rounded-md border px-2 py-1 font-mono text-[10px] transition ${
                      active
                        ? "border-indigo-400/30 bg-indigo-400/[0.1] text-indigo-200"
                        : "border-zinc-800/70 text-zinc-600 hover:text-zinc-300"
                    }`}
                  >
                    {category}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="mt-4 grid grid-cols-3 gap-2">
            <div>
              <label className="mb-1.5 block text-[10px] text-zinc-600" htmlFor="date-from">
                Published from
              </label>
              <input
                id="date-from"
                type="date"
                value={dateFrom}
                onChange={(event) => setDateFrom(event.target.value)}
                className="focus-ring w-full rounded-lg border border-zinc-800 bg-zinc-950/70 px-2 py-2 text-[10px] text-zinc-400 outline-none"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-[10px] text-zinc-600" htmlFor="date-to">
                Published to
              </label>
              <input
                id="date-to"
                type="date"
                value={dateTo}
                onChange={(event) => setDateTo(event.target.value)}
                className="focus-ring w-full rounded-lg border border-zinc-800 bg-zinc-950/70 px-2 py-2 text-[10px] text-zinc-400 outline-none"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-[10px] text-zinc-600" htmlFor="top-k">
                Results
              </label>
              <select
                id="top-k"
                value={topK}
                onChange={(event) => setTopK(Number(event.target.value))}
                className="focus-ring w-full rounded-lg border border-zinc-800 bg-zinc-950/70 px-2 py-2 text-[10px] text-zinc-300 outline-none"
              >
                {[5, 10, 15, 20].map((count) => (
                  <option key={count} value={count}>
                    Top {count}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {error && (
            <div className="mt-4">
              <ErrorBanner
                title="Project matching failed"
                message={error}
                onRetry={() => void runMatch(buildRequest())}
                retryLabel="Retry matching"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={loading || !description.trim()}
            className="focus-ring mt-5 flex w-full items-center justify-center gap-2 rounded-lg bg-zinc-100 py-2.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading ? (
              <>
                <Loader2 size={14} className="animate-spin" /> Matching papers
              </>
            ) : (
              <>
                Find matching papers <ArrowRight size={14} />
              </>
            )}
          </button>

          <div className="mt-5 border-t border-zinc-800/70 pt-4">
            <div className="mb-2 text-[10px] uppercase tracking-wider text-zinc-600">
              Use a sample profile
            </div>
            <div className="flex flex-wrap gap-1.5">
              {samples.map((sample) => (
                <button
                  type="button"
                  key={sample.label}
                  onClick={() => applySample(sample)}
                  className="rounded-md border border-zinc-800/70 px-2.5 py-1.5 text-[10px] text-zinc-500 transition hover:border-zinc-700 hover:text-zinc-200"
                >
                  {sample.label}
                </button>
              ))}
            </div>
          </div>
        </form>

        <section>
          {loading ? (
            <div className="surface-card flex min-h-[450px] flex-col justify-center rounded-xl p-8">
              <div className="mx-auto w-full max-w-sm">
                <div className="mb-5 flex items-center gap-2 text-sm font-medium text-zinc-200">
                  <Sparkles size={15} className="text-indigo-300" />
                  Mapping your project to papers
                </div>
                <ProgressList
                  steps={[
                    { label: "Validating the project profile", state: "complete" },
                    { label: "Searching ranked paper metadata", state: "active" },
                    { label: "Receiving match signals and evidence", state: "pending" },
                  ]}
                />
              </div>
            </div>
          ) : response ? (
            <>
              <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <div className="mb-1 flex items-center gap-2 text-[10px] font-mono uppercase tracking-[0.14em] text-emerald-300/70">
                    <FlaskConical size={12} /> Match results
                  </div>
                  <h2 className="text-lg font-medium text-zinc-100">
                    {response.query_context.project_title || "Related papers"}
                  </h2>
                  <p className="mt-1 text-[11px] text-zinc-600">
                    {response.result_count} of {response.total_candidates} candidates
                    <span className="mx-2 text-zinc-800">·</span>
                    {response.score_semantics}
                  </p>
                </div>
              </div>
              {response.message && (
                <p className="mb-3 rounded-lg border border-amber-400/15 bg-amber-400/[0.05] p-3 text-xs text-amber-100/70">
                  {response.message}
                </p>
              )}
              {response.papers.length > 0 ? (
                <div className="space-y-3">
                  {response.papers.map((paper, index) => (
                    <PaperCard key={paper.arxiv_id} paper={paper} index={index} />
                  ))}
                </div>
              ) : (
                <div className="surface-card rounded-xl p-8 text-center text-xs text-zinc-500">
                  No close matches found. Try a broader description or fewer category filters.
                </div>
              )}
            </>
          ) : (
            <div className="surface-card flex min-h-[450px] flex-col items-center justify-center rounded-xl px-8 text-center">
              <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl border border-indigo-400/15 bg-indigo-400/[0.06] text-indigo-200">
                <FlaskConical size={20} />
              </div>
              <h2 className="text-sm font-medium text-zinc-300">
                Your research map starts here
              </h2>
              <p className="mt-2 max-w-[350px] text-xs leading-relaxed text-zinc-600">
                Describe the project you are building. Curator ranks papers from
                metadata and surfaces the terms that connect each result to your work.
              </p>
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                {samples.map((sample) => (
                  <button
                    type="button"
                    key={sample.label}
                    onClick={() => applySample(sample)}
                    className="rounded-full border border-zinc-800 px-3 py-1.5 text-[10px] text-zinc-500 hover:border-zinc-700 hover:text-zinc-300"
                  >
                    {sample.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
