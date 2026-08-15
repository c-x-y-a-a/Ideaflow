import { throwGatewayApiError } from "@/core/api/errors";
import { fetch } from "@/core/api/fetcher";

import type {
  CreativeIdeaDetail,
  CreativeIdeaListResponse,
  CreativeLibrary,
  CreativeLibraryListResponse,
  CreativeCreateLibraryPayload,
  CreativeImportJob,
  CreativeImportUrlPayload,
  CreativeImportUrlResponse,
  CreativeSearchResponse,
} from "./types";

function creativeLibraryUrl(path: string): string {
  return `/api/creative-library${path}`;
}

export type CreativeIdeaListParams = {
  library_id?: string;
  q?: string;
  tag?: string;
  status?: string;
};

function appendQuery(path: string, params?: CreativeIdeaListParams): string {
  const query = new URLSearchParams();
  if (params?.library_id) {
    query.set("library_id", params.library_id);
  }
  if (params?.q) {
    query.set("q", params.q);
  }
  if (params?.tag) {
    query.set("tag", params.tag);
  }
  if (params?.status) {
    query.set("status", params.status);
  }
  const search = query.toString();
  return search ? `${path}?${search}` : path;
}

export async function importCreativeUrl(
  payload: CreativeImportUrlPayload,
): Promise<CreativeImportUrlResponse> {
  const response = await fetch(creativeLibraryUrl("/import-url"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to import creative URL: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function fetchCreativeLibraries(): Promise<CreativeLibraryListResponse> {
  const response = await fetch(creativeLibraryUrl("/libraries"));
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to load creative libraries: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function createCreativeLibrary(
  payload: CreativeCreateLibraryPayload,
): Promise<CreativeLibrary> {
  const response = await fetch(creativeLibraryUrl("/libraries"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to create creative library: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function deleteCreativeLibrary(
  libraryId: string,
): Promise<{ deleted: boolean }> {
  const response = await fetch(
    creativeLibraryUrl(`/libraries/${encodeURIComponent(libraryId)}`),
    { method: "DELETE" },
  );
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to delete knowledge base connection: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function fetchCreativeJob(
  jobId: string,
): Promise<CreativeImportJob> {
  const response = await fetch(
    creativeLibraryUrl(`/jobs/${encodeURIComponent(jobId)}`),
  );
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to load creative import job: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function fetchCreativeIdeas(
  params?: CreativeIdeaListParams,
): Promise<CreativeIdeaListResponse> {
  const response = await fetch(creativeLibraryUrl(appendQuery("/ideas", params)));
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to load creative ideas: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function fetchCreativeIdea(
  ideaId: string,
): Promise<CreativeIdeaDetail> {
  const response = await fetch(
    creativeLibraryUrl(`/ideas/${encodeURIComponent(ideaId)}`),
  );
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to load creative idea: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function searchCreativeIdeas(payload: {
  query: string;
  library_id?: string;
  tags?: string[];
  limit?: number;
}): Promise<CreativeSearchResponse> {
  const response = await fetch(creativeLibraryUrl("/search"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to search creative ideas: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function deleteCreativeIdea(
  ideaId: string,
): Promise<{ id: string; deleted: boolean }> {
  const response = await fetch(
    creativeLibraryUrl(`/ideas/${encodeURIComponent(ideaId)}`),
    { method: "DELETE" },
  );
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to delete creative idea: ${response.statusText}`,
    );
  }
  return response.json();
}
