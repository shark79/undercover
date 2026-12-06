import type {
  Application,
  Instructions,
  PreviousApplication,
  Recruiter,
  Run,
  Step,
  Summary,
} from "./types";

async function request<T>(path: string, method = "GET", body?: object) {
  const init: RequestInit = { method };
  if (body) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) {
    const error = (await response.json().catch(() => null)) as {
      detail?: unknown;
    } | null;
    throw new Error(
      typeof error?.detail === "string"
        ? error.detail
        : `Request failed (${response.status.toString()})`,
    );
  }
  return (await response.json()) as T;
}

export const checkHealth = () => request<object>("/health");
export const listApplications = () => request<Summary[]>("/applications");
export const getApplication = (id: string) =>
  request<Application>(`/applications/${id}`);
export const getHistory = (id: string) =>
  request<PreviousApplication[]>(`/applications/${id}/history`);
export const getSteps = (id: string) =>
  request<Step[]>(`/applications/${id}/steps`);
export const listRecruiters = () => request<Recruiter[]>("/recruiters");
export const getInstructions = () => request<Instructions>("/instructions");
export const signOff = (id: string, recruiterId: string) =>
  request<Application>(`/applications/${id}/sign-off`, "POST", {
    recruiter_id: recruiterId,
  });
export const release = (id: string) =>
  request<Application>(`/applications/${id}/release`, "POST");
export const getLatestRun = () => request<Run | null>("/runs/latest");
