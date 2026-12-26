export type ExportStyle = "template" | "ai_polish";
export type StorageMode = "standalone" | "obsidian";
export type SettingsTab = "models" | "ocr" | "storage";

export interface ExportSettingsResponse {
  storage_mode: StorageMode;
  standalone_dir: string;
  default_standalone_dir: string;
  standalone_subdirs: string[];
  obsidian_vault_dir: string;
  obsidian_subfolder: string;
  is_valid_obsidian_vault: boolean;
  effective_notes_dir: string;
  export_dir: string;
  is_valid: boolean;
  updated_at: string;
}

export interface ExportSettingsUpdatePayload {
  storage_mode?: StorageMode;
  standalone_dir?: string;
  reset_standalone_dir?: boolean;
  obsidian_vault_dir?: string;
  obsidian_subfolder?: string;
  export_dir?: string;
}

export interface PickFolderResponse {
  supported: boolean;
  cancelled: boolean;
  path: string | null;
  is_valid_obsidian_vault: boolean;
  message: string | null;
}

export interface OpenFolderResponse {
  ok: boolean;
  opened_path: string;
  revealed_file: boolean;
}

export interface ExportMarkdownResponse {
  paper_id: string;
  style: ExportStyle;
  suggested_filename: string;
  markdown: string;
  provider_id: string | null;
  provider_name: string | null;
  model: string | null;
  used_fallback: boolean;
  generated_at: string;
}

export interface ExportSaveResponse {
  ok: boolean;
  saved_path: string;
  filename: string;
  export_dir: string;
  storage_mode: StorageMode;
}
