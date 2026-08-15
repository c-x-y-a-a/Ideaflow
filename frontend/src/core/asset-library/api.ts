import { throwGatewayApiError } from "@/core/api/errors";
import { fetch } from "@/core/api/fetcher";

import type {
  AssetItem,
  AssetListParams,
  AssetListResponse,
  UploadAssetPayload,
} from "./types";

function assetLibraryUrl(path: string): string {
  return `/api/asset-library${path}`;
}

function appendQuery(path: string, params?: AssetListParams): string {
  const query = new URLSearchParams();
  if (params?.q) query.set("q", params.q);
  if (params?.asset_type && params.asset_type !== "all") {
    query.set("asset_type", params.asset_type);
  }
  if (params?.category) query.set("category", params.category);
  if (params?.tag) query.set("tag", params.tag);
  const search = query.toString();
  return search ? `${path}?${search}` : path;
}

export async function fetchAssets(
  params?: AssetListParams,
): Promise<AssetListResponse> {
  const response = await fetch(assetLibraryUrl(appendQuery("/assets", params)));
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to load assets: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function uploadAsset(
  payload: UploadAssetPayload,
): Promise<AssetItem> {
  const form = new FormData();
  form.set("file", payload.file);
  form.set("title", payload.title ?? "");
  form.set("category", payload.category ?? "");
  form.set("tags", payload.tags ?? "");
  form.set("manual_description", payload.manual_description ?? "");
  form.set("notes", payload.notes ?? "");

  const response = await fetch(assetLibraryUrl("/assets"), {
    method: "POST",
    body: form,
  });
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to upload asset: ${response.statusText}`,
    );
  }
  return response.json();
}

export async function analyzeAsset(assetId: string): Promise<AssetItem> {
  const response = await fetch(
    assetLibraryUrl(`/assets/${encodeURIComponent(assetId)}/analyze`),
    { method: "POST" },
  );
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to analyze asset: ${response.statusText}`,
    );
  }
  const payload = await response.json();
  return payload.asset;
}

export async function deleteAsset(
  assetId: string,
): Promise<{ deleted: boolean }> {
  const response = await fetch(
    assetLibraryUrl(`/assets/${encodeURIComponent(assetId)}`),
    { method: "DELETE" },
  );
  if (!response.ok) {
    await throwGatewayApiError(
      response,
      `Failed to delete asset: ${response.statusText}`,
    );
  }
  return response.json();
}
