import { fetchWithTimeout } from "@/lib/fetchWithTimeout.mjs";
import { apiErrorMessage } from "@/lib/api-error.mjs";

const API = process.env.NEXT_PUBLIC_API_URL ?? (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000/api/v1" : "/api/v1");

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const csrf = typeof document === "undefined" ? "" : document.cookie.split(";").map(v => v.trim())
    .find(v => v.startsWith("vinculo_csrf="))?.slice("vinculo_csrf=".length) ?? "";
  const method = (init?.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(init?.headers as Record<string, string> | undefined) };
  if (csrf && !["GET", "HEAD", "OPTIONS"].includes(method)) headers["X-CSRF-Token"] = decodeURIComponent(csrf);
  const response = await fetchWithTimeout(`${API}${path}`, { ...init, credentials: "include", headers, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(apiErrorMessage(response.status, path, body), response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export type AuthSession = { id: string; name: string; username: string; role: "owner" | "cashier" | "customer"; expires_at?: string | null };
export type LoyaltyVisit = { id: string; created_at: string; purchase_total: number; stamps: number };
export type LoyaltyRedemption = { id: string; created_at: string; reward_name: string; stamps_spent: number };
export type LoyaltyAccount = { member_id: string; program_id: string; merchant_id: string; merchant_name: string; display_name: string; program: string; balance: number; reward_stamps: number; rewards: { id: string; name: string; stamps_cost: number; available: boolean }[]; visits: LoyaltyVisit[]; redemptions: LoyaltyRedemption[] };
export type MerchantProgram = { id: string; name: string; reward_stamps: number; stamps_per_purchase: number; joined: boolean };
export type Merchant = { id: string; slug: string; name: string; sector: string; branch_name: string | null; programs: MerchantProgram[] };
export type CustomerAccountSummary = { member_id: string; program_id: string; program_name: string; merchant_id: string; merchant_name: string; sector: string; balance: number; reward_stamps: number };
export type StaffContext = { merchant_id: string; merchant_name: string; sector: string; branch_name: string | null; programs: { id: string; name: string; code?: string; reward_stamps?: number; stamps_per_purchase?: number }[] };
export type OwnerMember = { member_id: string; display_name: string; program_id: string; program_name: string; balance: number };
export type LoyaltyQr = { token: string; purpose: "visit" | "redemption"; expires_at: string; expires_in_seconds: number; reward_name?: string | null };
export type LoyaltyAnalytics = { merchant_id: string; merchant_name: string; as_of: string; inactive_days: number; members_active: number; visits_last_30_days: number; stamps_earned_last_30_days: number; redemptions_last_30_days: number; inactive_members: { member_id: string; display_name: string; last_visit: string | null; days_inactive: number | null; never_visited: boolean }[]; pattern_breaks: { member_id: string; display_name: string; last_visit: string; usual_interval_days: number; days_since_visit: number }[]; members_without_pattern_data: number; members_never_visited: number; campaign_drafts: { id: string; status: "DRAFT"; label: string; basis: string; suggestion: string; message: string | null }[]; llm_available: boolean };
export type IntelligenceLifecycle = "new" | "enrolled_no_visits" | "insufficient_history" | "established";
export type IntelligenceEvidence = { lifecycle_status: string; temporal_status: string; sufficient: boolean };
export type IntelligenceSignal = { code: string; reason: string; indicators: Record<string, number | string | null>; reference: { source: "individual" | "merchant" | "sector" | "none"; days: number | null }; evidence: IntelligenceEvidence };
export type IntelligenceOpportunity = { code: string; reason: string; indicators: Record<string, number>; status: "suggested" };
export type IntelligenceCard = { merchant_id: string; program_id: string; member_id: string; lifecycle: IntelligenceLifecycle; evidence: IntelligenceEvidence; signals: IntelligenceSignal[]; opportunities: IntelligenceOpportunity[] };
export type IntelligenceAggregate = { members: number; lifecycle: Partial<Record<IntelligenceLifecycle, number>>; signals: Record<string, number>; opportunities: Record<string, number> };
export type LoyaltyIntelligence = { merchant_id: string; as_of: string; rules_version: string; features_version: string; thresholds: { delay_ratio: number; high_inactivity_ratio: number; prolonged_interval_ratio: number; frequency_change_ratio: number }; merchant: IntelligenceAggregate; programs: ({ program_id: string } & IntelligenceAggregate)[]; cards: IntelligenceCard[] };
export type CopilotTopic = "overview" | "activation" | "recovery" | "rewards" | "loyalty" | "behavior";
export type CopilotEvidence = { key: string; label: string; value: number };
export type CopilotAnswer = { mode: "rules" | "llm"; provider_status: "unconfigured" | "available" | "error"; topic: CopilotTopic; as_of: string; rules_version: string; evidence_level: "limited" | "adequate"; facts: CopilotEvidence[]; interpretation: string; recommendations: { code: string; title: string; reason: string; evidence: CopilotEvidence[] }[]; campaign_draft: { status: "draft"; title: string; audience_count: number; audience_basis: string; message: string } | null };
export type LoyaltyDemoCashierConfig = { merchant_id: string; merchant_name: string; program_id: string; program_name: string; product_name: string; purchase_total: string; minimum_purchase: string; stamps_per_purchase: number; reward_stamps: number; payment_label: string };
export type LoyaltyDemoPurchase = { purchase_id: string; member_id: string; display_name: string; purchase_total: string; stamps_awarded: number; balance: number; already_processed: boolean; simulated: true };
export type LoyaltyRedemptionResult = { redemption_id: string; member_id: string; display_name: string; reward_name: string; stamps_spent: number; balance: number; already_consumed: boolean };

export const api = {
  login: (username: string, password: string) => request<AuthSession>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  currentUser: () => request<AuthSession>("/auth/me"),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  loyaltyMe: () => request<LoyaltyAccount>("/loyalty/me"),
  merchants: () => request<Merchant[]>("/merchants"),
  merchant: (id: string) => request<Merchant>(`/merchants/${encodeURIComponent(id)}`),
  joinProgram: (merchantId: string, programId: string) => request<{ member_id: string; joined: boolean }>(`/merchants/${encodeURIComponent(merchantId)}/programs/${encodeURIComponent(programId)}/join`, { method: "POST" }),
  loyaltyAccounts: () => request<CustomerAccountSummary[]>("/loyalty/accounts"),
  loyaltyAccount: (programId: string) => request<LoyaltyAccount>(`/loyalty/accounts/${encodeURIComponent(programId)}`),
  issueProgramQr: (programId: string, body: { purpose: "visit" | "redemption"; reward_id?: string }) => request<LoyaltyQr>(`/loyalty/accounts/${encodeURIComponent(programId)}/qr`, { method: "POST", body: JSON.stringify(body) }),
  ownerContext: () => request<StaffContext>("/loyalty/owner/context"),
  ownerMembers: () => request<OwnerMember[]>("/loyalty/owner/members"),
  cashierContext: () => request<StaffContext>("/loyalty/cashier/context"),
  issueLoyaltyQr: (body: { purpose: "visit" | "redemption"; reward_id?: string }) => request<LoyaltyQr>("/loyalty/qr", { method: "POST", body: JSON.stringify(body) }),
  consumeLoyaltyRedemption: (token: string) => request<LoyaltyRedemptionResult>("/loyalty/qr/redemption/consume", { method: "POST", body: JSON.stringify({ token }) }),
  loyaltyAnalytics: () => request<LoyaltyAnalytics>("/loyalty/analytics"),
  loyaltyIntelligence: () => request<LoyaltyIntelligence>("/loyalty/intelligence"),
  askLoyaltyCopilot: (body: { question: string; draft_campaign?: boolean; previous_topic?: CopilotTopic }) => request<CopilotAnswer>("/loyalty/intelligence/copilot", { method: "POST", body: JSON.stringify(body) }),
  explainLoyaltyInsights: (explain_with_llm = false) => request<{ mode: "deterministic" | "llm"; explanation: string }>("/loyalty/insights/explain", { method: "POST", body: JSON.stringify({ explain_with_llm }) }),
  loyaltyDemoCashierConfig: () => request<LoyaltyDemoCashierConfig>("/loyalty/demo/cashier/config"),
  loyaltyDemoPurchase: (token: string) => request<LoyaltyDemoPurchase>("/loyalty/demo/cashier/purchase", { method: "POST", body: JSON.stringify({ token }) }),
};
