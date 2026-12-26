export type SectionKey =
  | "metadata"
  | "abstract"
  | "introduction"
  | "methods"
  | "results"
  | "discussion_conclusion"
  | "references";

export interface SectionInfo {
  detected: boolean;
  start_page: number | null;
  end_page: number | null;
  text: string;
}

export interface MetadataSectionInfo extends SectionInfo {
  funding_page: number | null;
  competing_interests_page: number | null;
  funding_text: string;
}

export interface IntroductionSectionInfo extends SectionInfo {
  last_paragraph_page: number | null;
  last_paragraph_text: string;
}

export interface DiscussionSectionInfo extends SectionInfo {
  redacted: boolean;
}

export interface PaperSections {
  metadata: MetadataSectionInfo;
  abstract: SectionInfo;
  introduction: IntroductionSectionInfo;
  methods: SectionInfo;
  results: SectionInfo;
  discussion_conclusion: DiscussionSectionInfo;
  references: SectionInfo;
}

export interface PageTextItem {
  page_num: number;
  text: string;
  redacted: boolean;
}

export interface PaperSummary {
  paper_id: string;
  filename: string;
  title: string;
  sha256: string;
  total_pages: number;
  figure_pages: number[];
  discussion_start_page: number | null;
  created_at: string;
  updated_at: string;
  reading_mode?: WorkspaceMode | null;
  current_step?: number;
  is_completed?: boolean;
  has_session_activity?: boolean;
  last_read_at?: string | null;
  parse_engine?: string;
  parse_engine_name?: string;
  needs_ocr?: boolean;
  ocr_updated_at?: string | null;
  extracted_figures_count?: number;
  used_ocr_fallback?: boolean;
  ocr_notice?: string | null;
}

export interface PaperDetail extends PaperSummary {
  sections: PaperSections;
  pages: PageTextItem[];
}

export interface SectionRangePatch {
  detected?: boolean | null;
  start_page?: number | null;
  end_page?: number | null;
  last_paragraph_page?: number | null;
  funding_page?: number | null;
  competing_interests_page?: number | null;
}

export interface PaperSectionsPatchRequest {
  sections: Partial<Record<SectionKey, SectionRangePatch>>;
}

export type WorkspaceMode = "coach" | "direct";

export interface SevenStepDefinition {
  step: number;
  phase: 1 | 2 | 3;
  phaseName: string;
  title: string;
  shortTitle: string;
  goal: string;
  maxSubRounds: 1 | 2;
  spoilerLocked: boolean;
  recommendedTarget:
    | "abstract"
    | "intro_last"
    | "methods"
    | "results"
    | "figures"
    | "discussion"
    | "funding";
  recommendedLabel: string;
}

export const NATURE_PHASES = [
  { phase: 1 as const, label: "阶段一 · 定位与立论", steps: [1, 2, 3] },
  { phase: 2 as const, label: "阶段二 · 方法与数据", steps: [4, 5] },
  { phase: 3 as const, label: "阶段三 · 对照与反证", steps: [6, 7] },
] as const;

export const NATURE_SEVEN_STEPS: SevenStepDefinition[] = [
  {
    step: 1,
    phase: 1,
    phaseName: "阶段一 · 定位与立论",
    title: "总览概貌",
    shortTitle: "总览概貌",
    goal: "先勿深入方法细节，扫描摘要与图表概貌，把宽泛分类校准为证据层级清晰的混合设计组合（如体外功能 + 体内动物 + 回顾性临床关联）。",
    maxSubRounds: 1,
    spoilerLocked: true,
    recommendedTarget: "abstract",
    recommendedLabel: "定位至摘要",
  },
  {
    step: 2,
    phase: 1,
    phaseName: "阶段一 · 定位与立论",
    title: "核心研究问题",
    shortTitle: "核心问题",
    goal: "强制只看引言末段、一句话提炼；区分宽泛 Topic 与可检验问题（Testable Question），识别引言末段是否仅停留在宽泛空白。",
    maxSubRounds: 1,
    spoilerLocked: true,
    recommendedTarget: "intro_last",
    recommendedLabel: "定位至引言末段",
  },
  {
    step: 3,
    phase: 1,
    phaseName: "阶段一 · 定位与立论",
    title: "知识空白",
    shortTitle: "知识空白",
    goal: "拆解「已知 / 缺失 / 为什么重要」，禁止复述第 2 步问题；识别引言空白与实验范围的潜在落差，留作 Step 6 呼应。",
    maxSubRounds: 1,
    spoilerLocked: true,
    recommendedTarget: "intro_last",
    recommendedLabel: "回看引言区",
  },
  {
    step: 4,
    phase: 2,
    phaseName: "阶段二 · 方法与数据",
    title: "评估方法学",
    shortTitle: "方法评估",
    goal: "两轮制：Round 1 逐项核查 5 项硬核清单（有/无 + 原文位置）；Round 2 进行 Anti-Hedging 挑战，强制选出威胁核心结论的最大单一缺陷并排序。",
    maxSubRounds: 2,
    spoilerLocked: true,
    recommendedTarget: "methods",
    recommendedLabel: "定位至方法区",
  },
  {
    step: 5,
    phase: 2,
    phaseName: "阶段二 · 方法与数据",
    title: "独立结论",
    shortTitle: "独立结论",
    goal: "硬闸门防剧透：完全跳过 Discussion，只看 Results 与 Figures（可勾选图表页发给读图模型）；形成独立结论边界，对错评判留待 Step 6。",
    maxSubRounds: 1,
    spoilerLocked: true,
    recommendedTarget: "figures",
    recommendedLabel: "展开图表抽屉",
  },
  {
    step: 6,
    phase: 3,
    phaseName: "阶段三 · 对照与反证",
    title: "对照作者结论",
    shortTitle: "对照结论",
    goal: "Discussion 已解锁：引用原文关键句，对比第 5 步独立结论与作者声称的差距，重点核查「标题/摘要 vs 讨论正文」措辞落差并双向评估夸大与克制。",
    maxSubRounds: 1,
    spoilerLocked: false,
    recommendedTarget: "discussion",
    recommendedLabel: "跳转至 Discussion",
  },
  {
    step: 7,
    phase: 3,
    phaseName: "阶段三 · 对照与反证",
    title: "替代解释与终局裁决",
    shortTitle: "终局裁决",
    goal: "两轮制：Round 1 显式唱反调（资助利益、混杂/替代解释、局限遗漏）；Round 2 输出能力复盘与三栏全景底稿，并提交你的一句话最终裁决。",
    maxSubRounds: 2,
    spoilerLocked: false,
    recommendedTarget: "funding",
    recommendedLabel: "定位资助声明",
  },
];
