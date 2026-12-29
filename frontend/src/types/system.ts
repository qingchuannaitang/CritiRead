export const APP_VERSION = "0.1.3";

export interface ReleaseAssetInfo {
  name: string;
  download_url: string;
  size_bytes: number;
}

export interface UpdateCheckResponse {
  checked: boolean;
  current_version: string;
  latest_version: string | null;
  latest_tag: string | null;
  has_update: boolean;
  release_url: string;
  release_title: string | null;
  release_notes: string | null;
  published_at: string | null;
  macos_asset: ReleaseAssetInfo | null;
  windows_asset: ReleaseAssetInfo | null;
  checked_at: string;
  error: string | null;
}
