"use client";

import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  BookmarkPlus,
  Check,
  ChevronDown,
  CalendarDays,
  Cpu,
  FlaskConical,
  FolderOpen,
  Loader2,
  ScanLine,
  TextSearch,
} from "lucide-react";
import { useRef, useState } from "react";
import { useClerk } from "@clerk/nextjs";
import styles from "./match.module.css";
import { useAuth } from "@/components/auth-provider";
import { PaperCard } from "@/components/paper-card";

import {
  ApiError,
  matchProject,
  type ProjectMatchPaper,
  type ProjectMatchRequest,
  type ProjectMatchResponse,
} from "@/lib/api";

const samples = [
  {
    icon: BookOpen,
    label: "AI research assistant",
    title: "Evidence-grounded research assistant",
    description:
      "A research assistant that retrieves scientific literature, answers questions with citations, and identifies gaps in evidence using large language models.",
    technologies: [
      "large language models",
      "retrieval augmented generation",
      "vector search",
    ],
    interests: ["scientific question answering", "citation grounding"],
    categories: ["cs.AI", "cs.CL", "cs.IR"],
  },
  {
    icon: Cpu,
    label: "Efficient inference",
    title: "Efficient LLM inference",
    description:
      "Methods for reducing memory use and inference latency in transformer language models, including quantization, pruning, and optimized attention kernels.",
    technologies: ["transformers", "quantization", "efficient attention"],
    interests: ["model compression", "inference optimization"],
    categories: ["cs.LG", "cs.DC"],
  },
  {
    icon: ScanLine,
    label: "Medical imaging",
    title: "Robust medical image analysis",
    description:
      "A robust medical image analysis pipeline using self-supervised learning and vision transformers to detect disease from limited labeled data.",
    technologies: ["vision transformers", "self-supervised learning"],
    interests: ["medical imaging", "robustness"],
    categories: ["cs.CV", "eess.IV"],
  },
];

const categoryOptions = [
  "cs.AI",
  "cs.LG",
  "cs.CL",
  "cs.CV",
  "cs.IR",
  "cs.DC",
  "stat.ML",
];

function splitList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export default function ProjectMatcherPage() {
  const { openSignIn } = useClerk();
  const resultsRef = useRef<HTMLElement>(null);
  const descriptionRef = useRef<HTMLTextAreaElement>(null);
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
  const [savedProjectMessage, setSavedProjectMessage] = useState<string | null>(
    null,
  );

  function applySample(sample: (typeof samples)[number]) {
    setTitle(sample.title);
    setDescription(sample.description);
    setTechnologies(sample.technologies.join(", "));
    setInterests(sample.interests.join(", "));
    setCategories(sample.categories);
    setSelectedSavedProject("");
    setSavedProjectMessage(null);
    setResponse(null);
    descriptionRef.current?.focus();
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
    setError(null);
    setResponse(null);
    const constraints = project.constraints;
    const listValue = (value: unknown) =>
      Array.isArray(value)
        ? value.filter((item): item is string => typeof item === "string")
        : [];
    setTitle(project.name);
    setDescription(project.description);
    setTechnologies(project.tech_stack.join(", "));
    setInterests(listValue(constraints.research_interests).join(", "));
    setCategories(listValue(constraints.categories));
    setDateFrom(
      typeof constraints.date_from === "string" ? constraints.date_from : "",
    );
    setDateTo(
      typeof constraints.date_to === "string" ? constraints.date_to : "",
    );
    setTopK(typeof constraints.top_k === "number" ? constraints.top_k : 10);
    setSavedProjectMessage(`Loaded “${project.name}”.`);
  }

  async function saveCurrentProject() {
    if (!user) {
      openSignIn();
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
        saveError instanceof Error
          ? saveError.message
          : "Could not save this project.",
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
      requestAnimationFrame(() =>
        resultsRef.current?.scrollIntoView({ block: "start" }),
      );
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
    if (!user) {
      openSignIn();
      return;
    }
    await runMatch(buildRequest());
  }

  return (
    <div className="studio-page">
      <header>
        <p className="studio-kicker">
          <FlaskConical size={14} className="inline mr-2" />
          Research tools
        </p>
        <h1 className="studio-title">Project matcher</h1>
        <p className="studio-description">
          Describe what you’re building to find papers with related methods,
          tools and research goals.
        </p>
      </header>

      <div className={styles.workspace}>
        <form onSubmit={submit} className={`studio-panel ${styles.form}`}>
          <div className={styles.formTitle}>
            <h2>Your project</h2>
            <button
              type="button"
              onClick={() => void saveCurrentProject()}
              disabled={savingProject}
              title={
                user ? "Save this project" : "Sign in to save this project"
              }
            >
              <BookmarkPlus size={16} /> {savingProject ? "Saving…" : "Save"}
            </button>
          </div>

          {user && savedProjects.length > 0 && (
            <div className={styles.saved}>
              <FolderOpen size={16} aria-hidden />
              <select
                id="saved-project"
                aria-label="Load a saved project"
                value={selectedSavedProject}
                onChange={(event) => loadSavedProject(event.target.value)}
              >
                <option value="">Load a saved project</option>
                {savedProjects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </select>
            </div>
          )}
          {savedProjectMessage && (
            <p role="status" className={styles.message}>
              {savedProjectMessage}
            </p>
          )}

          <label>
            Project title <span>Optional</span>
            <input
              id="project-title"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={200}
              placeholder="A research assistant for scientific papers"
            />
          </label>
          <label>
            Project description
            <span className={styles.characters}>
              {description.length.toLocaleString("en")}/2,000
            </span>
            <textarea
              id="project-description"
              ref={descriptionRef}
              required
              minLength={1}
              maxLength={2000}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What problem are you solving? Include your approach and the outcome you want."
              rows={5}
            />
          </label>
          <fieldset>
            <legend>
              Methods and interests <span>Separate with commas</span>
            </legend>
            <div className={styles.pair}>
              <textarea rows={2}
                id="technologies"
                aria-label="Technologies"
                value={technologies}
                onChange={(event) => setTechnologies(event.target.value)}
                placeholder="Technologies"
              />
              <textarea rows={2}
                id="interests"
                aria-label="Research interests"
                value={interests}
                onChange={(event) => setInterests(event.target.value)}
                placeholder="Research interests"
              />
            </div>
          </fieldset>
          <fieldset>
            <legend>
              arXiv categories <span>Optional</span>
            </legend>
            <div className={styles.categories}>
              {Array.from(new Set([...categoryOptions, ...categories])).map(
                (category) => (
                  <button
                    type="button"
                    key={category}
                    aria-pressed={categories.includes(category)}
                    onClick={() => toggleCategory(category)}
                  >
                    {categories.includes(category) && (
                      <Check size={12} className="inline mr-1" />
                    )}
                    {category}
                  </button>
                ),
              )}
            </div>
          </fieldset>

          <details className={styles.limits}>
            <summary>
              <CalendarDays size={16} /> Publication dates
              <span>
                {dateFrom && dateTo
                  ? `${dateFrom} – ${dateTo}`
                  : dateFrom ? `From ${dateFrom}` : dateTo ? `Until ${dateTo}` : "Any time"}
              </span>
              <ChevronDown size={16} />
            </summary>
            <div className={styles.dates}>
              <label>
                Published from
                <input
                  id="date-from"
                  type="date"
                  value={dateFrom}
                  onChange={(event) => setDateFrom(event.target.value)}
                />
              </label>
              <label>
                Published to
                <input
                  id="date-to"
                  type="date"
                  value={dateTo}
                  onChange={(event) => setDateTo(event.target.value)}
                />
              </label>
            </div>
          </details>

          {error && (
            <div role="alert" className={styles.error}>
              {error}
              <button type="submit" disabled={loading || !description.trim()}>
                Retry matching
              </button>
            </div>
          )}
          <div className={styles.submit}>
            <label>
              Results
              <select
                id="top-k"
                value={topK}
                onChange={(event) => setTopK(Number(event.target.value))}
              >
                {Array.from(new Set([5, 10, 15, 20, topK])).map((count) => (
                  <option key={count} value={count}>
                    Top {count}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="submit"
              disabled={loading || Boolean(user && !description.trim())}
              formNoValidate={!user}
              className="studio-button"
            >
              {loading ? (
                <>
                  <Loader2 size={16} className="animate-spin" /> Matching
                  papers…
                </>
              ) : (
                <>
                  {user ? "Find matching papers" : "Sign in to match"}{" "}
                  <ArrowRight size={16} />
                </>
              )}
            </button>
          </div>
        </form>

        <section
          ref={resultsRef}
          className={styles.results}
          aria-label="Project matches"
        >
          {loading ? (
            <div role="status" className={`studio-panel ${styles.empty}`}>
              <Loader2 size={24} className="animate-spin" />
              <h2>Finding related papers…</h2>
              <p>Searching titles, abstracts and arXiv categories.</p>
              <div className="skeleton-shimmer" />
              <div className="skeleton-shimmer" />
            </div>
          ) : response ? (
            <>
              <div className={styles.resultHeader}>
                <h2>
                  {response.query_context.project_title || "Related papers"}
                </h2>
              </div>
              <p className={styles.message} role="status">
                Showing {response.result_count} of{" "}
                {response.total_candidates.toLocaleString("en")} candidates.{" "}
                Higher BM25 scores indicate stronger text matches for this
                search.
              </p>
              {response.message && (
                <p className={styles.message}>{response.message}</p>
              )}
              {response.papers.length ? (
                response.papers.map((paper) => (
                  <MatchedPaper key={paper.arxiv_id} paper={paper} />
                ))
              ) : (
                <div className={`studio-panel ${styles.empty}`}>
                  <TextSearch size={24} />
                  <h2>No close matches</h2>
                  <p>
                    Try a broader description or remove a category or date
                    filter.
                  </p>
                </div>
              )}
              <details className={styles.moreSamples}>
                <summary>Try a sample project</summary>
                <SampleList onChoose={applySample} />
              </details>
            </>
          ) : (
            <div className={styles.suggestions}>
              <ProjectSketch />
              <h2>Try a sample project</h2>
              <p>
                Choose an example to fill in the project details. Edit it to
                match your own research before you search.
              </p>
              <SampleList onChoose={applySample} />
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function MatchedPaper({ paper }: { paper: ProjectMatchPaper }) {
  return (
    <div className={styles.result}>
      <div className={styles.score}>
        <strong>Match #{paper.retrieval_rank}</strong>
        {paper.search_score != null && (
          <span>
            BM25{" "}
            {paper.search_score.toLocaleString("en", {
              maximumSignificantDigits: 5,
            })}
          </span>
        )}
      </div>
      <PaperCard paper={paper} />
      {paper.match_signals.length > 0 && (
        <details className={styles.signals}>
          <summary className={styles.signalTitle}>
            <TextSearch size={16} /> Why this paper matches{" "}
            <ChevronDown size={16} />
          </summary>
          <ul>
            {paper.match_signals.map(
              ({ term, source_field, evidence_excerpt }, index) => (
                <li key={index}>
                  <strong>{term}</strong>
                  <span>{source_field}</span>
                  <p>{evidence_excerpt}</p>
                </li>
              ),
            )}
          </ul>
        </details>
      )}
    </div>
  );
}

function SampleList({
  onChoose,
}: {
  onChoose: (sample: (typeof samples)[number]) => void;
}) {
  return (
    <div aria-label="Sample projects" className={styles.samples}>
      {samples.map((sample) => (
        <button
          type="button"
          key={sample.label}
          onClick={() => onChoose(sample)}
        >
          <sample.icon size={19} strokeWidth={1.6} aria-hidden />
          <span>
            <strong>{sample.label}</strong>
            <small>{sample.technologies.slice(0, 2).join(" · ")}</small>
          </span>
          <ArrowUpRight size={17} />
        </button>
      ))}
    </div>
  );
}

function ProjectSketch() {
  return (
    <svg
      aria-hidden
      className={styles.sketch}
      viewBox="0 0 340 155"
      fill="none"
      stroke="currentColor"
    >
      <circle cx="170" cy="78" r="68" strokeDasharray="2 5" opacity=".32" />
      <circle cx="170" cy="78" r="52" opacity=".16" />
      {[46, 142, 238].map((x, i) => (
        <g
          key={x}
          transform={`translate(${x} ${i === 1 ? 32 : 49}) rotate(${(i - 1) * 12} 28 39)`}
        >
          <rect width="56" height="78" rx="3" fill="var(--surface)" />
          <path d="M8 10h36M8 15h27" strokeWidth="2" />
          <path d="M8 26h40M8 31h40M8 36h25M8 63h40M8 68h30" opacity=".5" />
          <path d="M8 55C19 54 17 40 28 46S41 54 48 41" />
        </g>
      ))}
      <path d="M100 90L142 78M198 78L240 90" strokeDasharray="3 3" />
      {[100, 142, 198, 240].map((x) => (
        <circle
          key={x}
          cx={x}
          cy={x === 100 || x === 240 ? 90 : 78}
          r="3"
          fill="currentColor"
        />
      ))}
    </svg>
  );
}
