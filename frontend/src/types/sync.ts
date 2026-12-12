export type NavPage =
  | 'overview'
  | 'new-sync'
  | 'match-review'
  | 'update-preview'
  | 'reports'
  | 'rules'
  | 'history'
  | 'settings';

export type ReviewStatus = 'auto_matched' | 'manual_review' | 'unmatched';
export type MatchMethod = 'exact' | 'normalized' | 'alias' | 'fuzzy' | 'ai_assisted' | 'none';

export interface DataQualityIssue {
  row_number: number;
  field: string;
  severity: 'warning' | 'error';
  message: string;
  raw_value?: unknown;
}

export interface CatalogueColumnMapping {
  sheet_name: string;
  product_id: string;
  parent_product_name: string;
  child_product_name: string;
  item_code: string;
  sale_price: string;
  mrp: string;
  stock: string;
  quantity: string;
  unit: string;
  product_type: string;
  category: string;
  sub_category: string;
  brand: string;
  status: string;
}

export interface FarmerColumnMapping {
  sheet_name: string;
  product_name: string;
  category: string;
  ordered_quantity: string;
  delivered_quantity: string;
  unit: string;
  cost_price: string;
  pack_size: string;
  count_of_pack: string;
  sale_price: string;
  mrp: string;
}

export interface CatalogueProduct {
  excel_row: number;
  product_id: string;
  parent_product_name: string;
  child_product_name: string;
  item_code: string;
  price: number;
  mrp_price: number;
  stock: number;
  quantity: number;
  unit: string;
  category: string;
  sub_category: string;
  brand: string;
  status: string;
}

export interface FarmerExtractRow {
  excel_row: number;
  product_name: string;
  product_category: string;
  ordered_quantity: number | null;
  delivered_quantity: number;
  unit: string;
  cost_price: number | null;
  pack_size: number;
  count_of_pack: number;
  sale_price: number;
  mrp: number;
}

export interface CandidateAlternative {
  item_code: string;
  product_id: string;
  parent_product_name: string;
  child_product_name: string;
  quantity: number;
  unit: string;
  category: string;
  score: number;
  compatibility_note: string;
}

export interface MatchCheckBreakdown {
  name_status: 'passed' | 'review' | 'failed';
  name_method_detail: string;
  category_status: 'exact' | 'grouped' | 'skipped' | 'failed' | 'not_checked';
  category_group?: string | null;
  unit_status: 'exact' | 'converted' | 'fallback' | 'failed' | 'skipped' | 'not_checked';
  unit_detail: string;
  safety_status: 'passed' | 'tie' | 'duplicate_sku' | 'not_checked';
}

export interface MatchResult {
  farmer_row: FarmerExtractRow;
  source_product: string;
  selected_catalogue_product: CatalogueProduct | null;
  product_identifier: string | null;
  match_method: MatchMethod;
  confidence_score: number;
  candidate_alternatives: CandidateAlternative[];
  review_status: ReviewStatus;
  reason: string;
  checks?: MatchCheckBreakdown;
}

export interface ProposedUpdate {
  item_code: string;
  excel_row: number;
  product_name: string;
  child_product_name: string;
  old_sale_price: number;
  new_sale_price: number;
  old_mrp: number;
  new_mrp: number;
  old_stock: number;
  stock_increment: number;
  new_stock: number;
  source_rows: number[];
  source_products: string[];
  match_method: MatchMethod;
  confidence_score: number;
}

export interface InvalidUpdateRecord {
  source_product: string;
  excel_row: number;
  item_code: string | null;
  reason: string;
}

export interface ReconciliationPlan {
  proposed_updates: ProposedUpdate[];
  invalid_records: InvalidUpdateRecord[];
  manual_review_records: MatchResult[];
  unmatched_records: MatchResult[];
}

export interface UpdateExecutionResult {
  run_id: string;
  status: 'completed' | 'skipped_duplicate';
  output_catalogue_path: string;
  farmer_file_hash: string;
  catalogue_file_hash: string;
  updated_count: number;
  applied_updates: ProposedUpdate[];
  message: string;
}

export interface StageState {
  key: string;
  label: string;
  status: 'pending' | 'in_progress' | 'completed' | 'failed';
  detail: string;
}

export interface BatchExecutionState {
  batch_index: number;
  status: 'pending' | 'success';
  item_count: number;
  model_used: string | null;
  attempts: number;
}

export interface AIMatchRunSummary {
  api_calls_used: number;
  batches_total: number;
  batches_succeeded: number;
  batches_pending: number;
  model_used: string | null;
  batches: BatchExecutionState[];
}

export interface SyncSessionState {
  session_id: string;
  created_at: string;
  catalogue_filename: string;
  farmer_filename: string;
  catalogue_columns: string[];
  farmer_columns: string[];
  catalogue_total_rows: number;
  farmer_total_rows: number;
  catalogue_sample_rows: Record<string, unknown>[];
  farmer_sample_rows: Record<string, unknown>[];
  catalogue_summary?: {
    unique_skus?: number;
    categories_count?: number;
    units?: string[];
  };
  farmer_summary?: {
    total_packs?: number;
    categories_count?: number;
    units?: string[];
  };
  catalogue_issues: DataQualityIssue[];
  farmer_issues: DataQualityIssue[];
  catalogue_mapping: CatalogueColumnMapping;
  farmer_mapping: FarmerColumnMapping;
  status: 'uploaded' | 'running' | 'ready_for_review' | 'committed' | 'failed';
  stages: StageState[];
  matches: MatchResult[];
  plan: ReconciliationPlan | null;
  execution: UpdateExecutionResult | null;
  report_path: string | null;
  error_message: string | null;
  preflight_unmapped_categories: string[];
  preflight_candidate_words: string[];
  preflight_candidate_symbols: string[];
  session_api_calls: Record<string, number>;
  ai_batch_summary: AIMatchRunSummary | null;
}

export interface RulesConfigResponse {
  noise_words: string[];
  strip_symbols: string[];
  compatible_category_groups: Record<string, string[]>;
  product_aliases: Record<string, string[]>;
  cumulative_api_calls: Record<string, number>;
}

export interface PreflightSuggestResponse {
  noise_suggestion: {
    suggested_noise_words: string[];
    suggested_strip_symbols: string[];
    reason: string;
    api_calls_used: number;
    batches?: {
      batch_index: number;
      min_count: number;
      max_count: number;
      suggested_noise_words: string[];
      model_used?: string | null;
    }[];
  } | null;
  category_suggestion: {
    mappings: {
      category: string;
      suggested_group: string;
      confidence: number;
      reason: string;
    }[];
    api_calls_used: number;
  } | null;
  session_api_calls: Record<string, number>;
  cumulative_api_calls: Record<string, number>;
}

export interface LedgerRunEntry {
  run_id: string;
  session_id?: string;
  timestamp: string;
  farmer_file: string;
  catalogue_file: string;
  updated_count: number;
  status: string;
  total_catalogue_products?: number;
  total_incoming_records?: number;
  auto_matched_count?: number;
  manual_review_count?: number;
  unmatched_count?: number;
  invalid_count?: number;
}

export interface OverviewResponse {
  has_history: boolean;
  latest_run: LedgerRunEntry | null;
  recent_runs: LedgerRunEntry[];
  total_runs: number;
}

export interface AppSettingsResponse {
  auto_match_threshold: number;
  review_threshold: number;
  ai_auto_approve_threshold: number;
  size_tolerance_ratio: number;
  ambiguity_margin: number;
  noise_min_frequency: number;
  ai_batch_size: number;
  stock_unit_convention: 'pack_count' | 'base_unit';
  ai_provider: string;
  ai_model: string;
  active_model: string | null;
  cached_models: string[];
  cache_expires_at: string | null;
  masked_api_key: string;
  ai_configured: boolean;
}
