import type { WorkspaceMode } from "@/types/paper";

export type DirectStyle = "two_stage" | "full";

export interface ChecklistItem {
  id: string;
  step: number;
  label: string;
  checked: boolean;
  locator: string;
  note: string;
}

export interface ChecklistItemPatch {
  id: string;
  checked?: boolean;
  locator?: string;
  note?: string;
}

export interface SessionMessage {
  id: string;
  role: "user" | "assistant" | "system_note";
  content: string;
  step: number;
  sub_round: number;
  mode: WorkspaceMode;
  direct_stage: number | null;
  attached_figure_pages: number[];
  provider_id: string | null;
  provider_name: string | null;
  model: string | null;
  used_fallback: boolean;
  created_at: string;
}

export interface ThreadNotes {
  step1_design_mix: string;
  step2_core_question: string;
  step3_gap_and_mismatch: string;
  step4_top_flaw: string;
  step5_independent_conclusion: string;
  step6_author_comparison: string;
  step7_devils_advocate: string;
}

export interface PanoramaDraft {
  capability_review: string;
  robust_parts: string;
  fragile_parts: string;
  conclusion_strength: string;
}

export interface NextActionHint {
  action:
    | "stay"
    | "start_step"
    | "advance_round"
    | "advance_step"
    | "unlock_stage2"
    | "write_verdict"
    | "completed";
  label: string;
  target_step: number | null;
  target_sub_round: number | null;
}

export interface ReadingSession {
  paper_id: string;
  mode: WorkspaceMode;
  direct_style: DirectStyle;
  direct_stage_unlocked: boolean;
  current_step: number;
  sub_round: number;
  messages: SessionMessage[];
  checklist: ChecklistItem[];
  thread_notes: ThreadNotes;
  panorama: PanoramaDraft;
  final_verdict: string;
  created_at: string;
  updated_at: string;
}

export interface SessionPatchPayload {
  mode?: WorkspaceMode;
  direct_style?: DirectStyle;
  direct_stage_unlocked?: boolean;
  current_step?: number;
  sub_round?: number;
  checklist_updates?: ChecklistItemPatch[];
  final_verdict?: string;
}

export interface SessionStreamMeta {
  provider_id: string | null;
  provider_name: string | null;
  model: string | null;
  used_fallback: boolean;
  step: number;
  sub_round: number;
  spoiler_locked: boolean;
  attached_figure_pages?: number[];
}

export type SessionStreamEvent =
  | ({ type: "meta" } & SessionStreamMeta)
  | { type: "delta"; text: string }
  | {
      type: "done";
      message: SessionMessage;
      next_hint: NextActionHint;
      session: ReadingSession;
    }
  | {
      type: "error";
      code?: "NO_PROVIDER" | "PROVIDER_ERROR";
      message: string;
    };
