export type ClientQuotaMode = "daily" | "weekly" | "monthly" | "lifetime";
export type ClientQuotaStatusCode =
  | "unlimited"
  | "ok"
  | "warning"
  | "exceeded_soft"
  | "blocked"
  | "paused";

export interface ClientQuotaStatus {
  user_id: string;
  has_quota_row: boolean;
  quota_mode: ClientQuotaMode;
  period_key: string;
  period_start?: string | null;
  period_end?: string | null;
  max_spend_usd: number | null;
  bonus_spend_usd: number;
  effective_max_spend_usd: number | null;
  used_spend_usd: number;
  remaining_spend_usd: number | null;
  spend_pct: number | null;
  max_tokens: number | null;
  bonus_tokens: number;
  effective_max_tokens: number | null;
  used_tokens: number;
  remaining_tokens: number | null;
  tokens_pct: number | null;
  enforcement_mode: "hard_block" | "soft_warn";
  warning_threshold_pct: number;
  count_local_tokens: boolean;
  period_reset_at?: string | null;
  is_paused: boolean;
  status: ClientQuotaStatusCode;
  allowed: boolean;
  reason?: string | null;
}
