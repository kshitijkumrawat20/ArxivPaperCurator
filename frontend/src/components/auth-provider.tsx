"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useAuth as useClerkAuth, useUser } from "@clerk/nextjs";
import {
  createSavedProject,
  getMyProfile,
  listSavedPapers,
  listSavedProjects,
  removeSavedPaper as removeSavedPaperRequest,
  removeSavedProject as removeSavedProjectRequest,
  savePaper as savePaperRequest,
  setClerkTokenGetter,
  type SavedPaper,
  type SavedProject,
  type SavedProjectRequest,
  type UserProfile,
} from "@/lib/api";

interface AuthContextValue {
  user: {
    id: string;
    primaryEmailAddress?: { emailAddress: string } | null;
  } | null;
  profile: UserProfile | null;
  savedPapers: SavedPaper[];
  savedPaperIds: Set<string>;
  savedProjects: SavedProject[];
  loading: boolean;
  error: string | null;
  refreshWorkspace: () => Promise<void>;
  savePaper: (arxivId: string) => Promise<void>;
  removeSavedPaper: (arxivId: string) => Promise<void>;
  createProject: (payload: SavedProjectRequest) => Promise<SavedProject>;
  removeSavedProject: (projectId: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: Readonly<{ children: React.ReactNode }>) {
  const { user, isLoaded } = useUser();
  const { getToken } = useClerkAuth();
  const activeUserId = useRef<string | null>(user?.id ?? null);
  activeUserId.current = user?.id ?? null;
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [savedPapers, setSavedPapers] = useState<SavedPaper[]>([]);
  const [savedProjects, setSavedProjects] = useState<SavedProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const clearWorkspace = useCallback(() => {
    setProfile(null);
    setSavedPapers([]);
    setSavedProjects([]);
  }, []);

  const refreshWorkspace = useCallback(async () => {
    if (!user) {
      clearWorkspace();
      return;
    }
    const [nextProfile, nextPapers, nextProjects] = await Promise.all([
      getMyProfile(),
      listSavedPapers(),
      listSavedProjects(),
    ]);
    if (activeUserId.current !== user.id) return;
    setProfile(nextProfile);
    setSavedPapers(nextPapers);
    setSavedProjects(nextProjects);
    setError(null);
  }, [clearWorkspace, user]);

  useEffect(() => {
    setClerkTokenGetter(getToken);
    return () => setClerkTokenGetter(null);
  }, [getToken]);

  useEffect(() => {
    if (!isLoaded) return;
    let active = true;
    if (!user) {
      clearWorkspace();
      setError(null);
      setLoading(false);
      return () => {
        active = false;
      };
    }

    clearWorkspace();
    setLoading(true);
    void refreshWorkspace()
      .catch((loadError: unknown) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Could not load your workspace.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [clearWorkspace, isLoaded, refreshWorkspace, user]);

  useEffect(() => {
    const refresh = () => {
      void refreshWorkspace().catch((refreshError: unknown) => {
        setError(
          refreshError instanceof Error
            ? refreshError.message
            : "Could not refresh your workspace.",
        );
      });
    };
    window.addEventListener("curator:workspace-refresh", refresh);
    return () => window.removeEventListener("curator:workspace-refresh", refresh);
  }, [refreshWorkspace]);

  const savePaper = useCallback(async (arxivId: string) => {
    const savedPaper = await savePaperRequest({ arxiv_id: arxivId });
    setSavedPapers((current) =>
      current.some((paper) => paper.arxiv_id === arxivId)
        ? current
        : [savedPaper, ...current],
    );
    setProfile((current) =>
      current && !savedPapers.some((paper) => paper.arxiv_id === arxivId)
        ? { ...current, saved_papers_count: current.saved_papers_count + 1 }
        : current,
    );
  }, [savedPapers]);

  const removeSavedPaper = useCallback(async (arxivId: string) => {
    await removeSavedPaperRequest(arxivId);
    setSavedPapers((current) => current.filter((paper) => paper.arxiv_id !== arxivId));
    setProfile((current) =>
      current
        ? { ...current, saved_papers_count: Math.max(0, current.saved_papers_count - 1) }
        : current,
    );
  }, []);

  const createProject = useCallback(async (payload: SavedProjectRequest) => {
    const project = await createSavedProject(payload);
    setSavedProjects((current) => [project, ...current]);
    setProfile((current) =>
      current
        ? { ...current, saved_projects_count: current.saved_projects_count + 1 }
        : current,
    );
    return project;
  }, []);

  const removeSavedProject = useCallback(async (projectId: string) => {
    await removeSavedProjectRequest(projectId);
    setSavedProjects((current) =>
      current.filter((project) => project.id !== projectId),
    );
    setProfile((current) =>
      current
        ? { ...current, saved_projects_count: Math.max(0, current.saved_projects_count - 1) }
        : current,
    );
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user: user ?? null,
      profile,
      savedPapers,
      savedPaperIds: new Set(savedPapers.map((paper) => paper.arxiv_id)),
      savedProjects,
      loading: !isLoaded || loading,
      error,
      refreshWorkspace,
      savePaper,
      removeSavedPaper,
      createProject,
      removeSavedProject,
    }),
    [
      createProject,
      error,
      isLoaded,
      loading,
      profile,
      refreshWorkspace,
      removeSavedPaper,
      removeSavedProject,
      savePaper,
      savedPapers,
      savedProjects,
      user,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
