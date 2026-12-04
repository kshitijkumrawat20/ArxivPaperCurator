"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import type { Provider, Session, User } from "@supabase/supabase-js";
import {
  createSavedProject,
  getMyProfile,
  listSavedPapers,
  listSavedProjects,
  removeSavedPaper as removeSavedPaperRequest,
  removeSavedProject as removeSavedProjectRequest,
  savePaper as savePaperRequest,
  type SavedPaper,
  type SavedProject,
  type SavedProjectRequest,
  type UserProfile,
} from "@/lib/api";
import { getSupabaseClient, isSupabaseConfigured } from "@/lib/supabase";

interface AuthContextValue {
  session: Session | null;
  user: User | null;
  profile: UserProfile | null;
  savedPapers: SavedPaper[];
  savedPaperIds: Set<string>;
  savedProjects: SavedProject[];
  loading: boolean;
  configured: boolean;
  error: string | null;
  signInWithOAuth: (provider: Provider) => Promise<void>;
  signOut: () => Promise<void>;
  refreshWorkspace: () => Promise<void>;
  savePaper: (arxivId: string) => Promise<void>;
  removeSavedPaper: (arxivId: string) => Promise<void>;
  createProject: (payload: SavedProjectRequest) => Promise<SavedProject>;
  removeSavedProject: (projectId: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: Readonly<{ children: React.ReactNode }>) {
  const [session, setSession] = useState<Session | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [savedPapers, setSavedPapers] = useState<SavedPaper[]>([]);
  const [savedProjects, setSavedProjects] = useState<SavedProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const configured = isSupabaseConfigured();

  const clearWorkspace = useCallback(() => {
    setProfile(null);
    setSavedPapers([]);
    setSavedProjects([]);
  }, []);

  const refreshWorkspace = useCallback(async () => {
    const client = getSupabaseClient();
    if (!client) {
      clearWorkspace();
      return;
    }
    const {
      data: { session: activeSession },
      error: sessionError,
    } = await client.auth.getSession();
    if (sessionError) throw sessionError;
    if (!activeSession) {
      clearWorkspace();
      return;
    }
    const [nextProfile, nextPapers, nextProjects] = await Promise.all([
      getMyProfile(),
      listSavedPapers(),
      listSavedProjects(),
    ]);
    setProfile(nextProfile);
    setSavedPapers(nextPapers);
    setSavedProjects(nextProjects);
    setError(null);
  }, [clearWorkspace]);

  useEffect(() => {
    const client = getSupabaseClient();
    if (!client) {
      setLoading(false);
      return;
    }

    let active = true;
    const { data: listener } = client.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
      if (!nextSession) {
        clearWorkspace();
        setError(null);
      } else {
        window.setTimeout(() => {
          void refreshWorkspace().catch((refreshError: unknown) => {
            if (active) {
              setError(
                refreshError instanceof Error
                  ? refreshError.message
                  : "Could not load your workspace.",
              );
            }
          });
        }, 0);
      }
    });

    void client.auth
      .getSession()
      .then(({ data, error: sessionError }) => {
        if (!active) return;
        if (sessionError) throw sessionError;
        setSession(data.session);
        if (data.session) {
          return refreshWorkspace();
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Could not initialize authentication.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      listener.subscription.unsubscribe();
    };
  }, [clearWorkspace, refreshWorkspace]);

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

  const signInWithOAuth = useCallback(async (provider: Provider) => {
    const client = getSupabaseClient();
    if (!client) {
      throw new Error(
        "Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY to enable sign-in.",
      );
    }
    const { error: signInError } = await client.auth.signInWithOAuth({
      provider,
      options: { redirectTo: `${window.location.origin}/discover` },
    });
    if (signInError) throw signInError;
  }, []);

  const signOut = useCallback(async () => {
    const client = getSupabaseClient();
    if (!client) return;
    const { error: signOutError } = await client.auth.signOut();
    if (signOutError) throw signOutError;
    setSession(null);
    clearWorkspace();
  }, [clearWorkspace]);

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
      session,
      user: session?.user ?? null,
      profile,
      savedPapers,
      savedPaperIds: new Set(savedPapers.map((paper) => paper.arxiv_id)),
      savedProjects,
      loading,
      configured,
      error,
      signInWithOAuth,
      signOut,
      refreshWorkspace,
      savePaper,
      removeSavedPaper,
      createProject,
      removeSavedProject,
    }),
    [
      configured,
      createProject,
      error,
      loading,
      profile,
      refreshWorkspace,
      removeSavedPaper,
      removeSavedProject,
      savePaper,
      savedPapers,
      savedProjects,
      session,
      signInWithOAuth,
      signOut,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
