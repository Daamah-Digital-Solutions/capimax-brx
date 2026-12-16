// Minimal API client for the new Django backend.
//
// Scope (Phase 1 / Part C): AUTH ONLY. The base URL is env-driven so the same
// build points at local Django in dev and the VPS in prod. Domain features
// (investments, wallets, …) still talk to Supabase/mock until their phase lands —
// this client deliberately does not touch them.
//
// Token strategy mirrors the SPEC §5.2 SimpleJWT model: a short-lived access token
// + a long-lived refresh token kept in localStorage (same persistence the Supabase
// client used). On a 401 we transparently try the refresh token once.

// Fail-safe base resolution. A PRODUCTION build must NEVER call localhost — not when the
// var is unset/empty, and not even if it's MISCONFIGURED to a localhost value (which would
// otherwise ship a dead bundle). `VITE_API_BASE_URL` still wins for any real (non-localhost)
// value; DEV keeps the local backend default.
const PROD_API_BASE = "https://api.capimaxbrx.com/api";
function resolveApiBase(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "";
  if (import.meta.env.PROD) {
    if (!raw || raw.includes("localhost") || raw.includes("127.0.0.1")) return PROD_API_BASE;
    return raw;
  }
  return raw || "http://localhost:8000/api";
}
const API_BASE_URL: string = resolveApiBase();

const ACCESS_KEY = "capimax.access";
const REFRESH_KEY = "capimax.refresh";

export const tokenStore = {
  get access() {
    return localStorage.getItem(ACCESS_KEY);
  },
  get refresh() {
    return localStorage.getItem(REFRESH_KEY);
  },
  set(access: string | null, refresh?: string | null) {
    if (access) localStorage.setItem(ACCESS_KEY, access);
    else localStorage.removeItem(ACCESS_KEY);
    if (refresh !== undefined) {
      if (refresh) localStorage.setItem(REFRESH_KEY, refresh);
      else localStorage.removeItem(REFRESH_KEY);
    }
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

export interface ApiError extends Error {
  status?: number;
  data?: unknown;
}

function buildError(message: string, status?: number, data?: unknown): ApiError {
  const err = new Error(message) as ApiError;
  err.status = status;
  err.data = data;
  return err;
}

/** Pull the most useful message out of a DRF error body. */
function messageFromBody(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return fallback;
  const b = body as Record<string, unknown>;
  if (typeof b.detail === "string") return b.detail;
  // DRF field errors: { field: ["msg", ...] } — surface the first one.
  for (const key of Object.keys(b)) {
    const v = b[key];
    if (Array.isArray(v) && v.length && typeof v[0] === "string") {
      return key === "non_field_errors" ? (v[0] as string) : `${v[0]}`;
    }
    if (typeof v === "string") return v;
  }
  return fallback;
}

async function parse(res: Response): Promise<unknown> {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean; // attach the access token
  retryOn401?: boolean; // try a refresh once (default true for authed calls)
}

async function rawRequest(path: string, opts: RequestOptions): Promise<unknown> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (opts.auth && tokenStore.access) {
    headers.Authorization = `Bearer ${tokenStore.access}`;
  }
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: opts.method ?? "GET",
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });

  if (res.status === 401 && opts.auth && opts.retryOn401 !== false && tokenStore.refresh) {
    const refreshed = await tryRefresh();
    if (refreshed) {
      return rawRequest(path, { ...opts, retryOn401: false });
    }
  }

  const data = await parse(res);
  if (!res.ok) {
    throw buildError(messageFromBody(data, `Request failed (${res.status})`), res.status, data);
  }
  return data;
}

let refreshInFlight: Promise<boolean> | null = null;

/** Exchange the refresh token for a fresh access token. Returns success. */
export function tryRefresh(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  const refresh = tokenStore.refresh;
  if (!refresh) return Promise.resolve(false);

  refreshInFlight = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auth/token/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh }),
      });
      if (!res.ok) {
        tokenStore.clear();
        return false;
      }
      const data = (await parse(res)) as { access?: string; refresh?: string } | null;
      if (data?.access) {
        tokenStore.set(data.access, data.refresh ?? refresh);
        return true;
      }
      return false;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

// --------------------------------------------------------------------------- //
// Auth API — the exact endpoints the Django core app exposes (SPEC §5.2).
// --------------------------------------------------------------------------- //
export interface ApiUser {
  id: string;
  email: string;
  is_email_verified?: boolean;
  profile?: {
    role?: string;
    role_status?: string;
    full_name?: string | null;
    phone?: string | null;
    avatar_url?: string | null;
    country?: string | null;
    city?: string | null;
    totp_enabled?: boolean;
  } | null;
}
export interface AuthResult {
  user: ApiUser;
  session: { access_token: string; refresh_token: string; session_id?: string };
}

/** The machine-readable `code` of an API error (DRF may wrap it in a list). */
/**
 * Authenticated fetch for the Control Center (/api/control/…): attaches the access token, refreshes
 * it once on a 401 and retries. Returns the raw Response so callers can read JSON, a file (blob) or
 * send multipart forms. Errors are raised as ApiError with the server's message.
 */
export async function authedFetch(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const headers = new Headers(init.headers || {});
  if (tokenStore.access) headers.set("Authorization", `Bearer ${tokenStore.access}`);
  const res = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  if (res.status === 401 && retry && tokenStore.refresh) {
    if (await tryRefresh()) return authedFetch(path, init, false);
  }
  if (!res.ok) {
    const data = await parse(res);
    throw buildError(messageFromBody(data, `Request failed (${res.status})`), res.status, data);
  }
  return res;
}

/** Parse a successful Response body (JSON, text or empty). */
export const parseResponse = parse;

export function apiErrorCode(err: unknown): string | undefined {
  const data = (err as ApiError | undefined)?.data as { code?: unknown } | undefined;
  const code = Array.isArray(data?.code) ? data?.code[0] : data?.code;
  return typeof code === "string" ? code : undefined;
}

export const authApi = {
  async register(payload: {
    email: string;
    password: string;
    full_name?: string;
    first_name?: string;
    last_name?: string;
    phone?: string;
    is_us_citizen?: boolean;
    role?: string;
    ref?: string; // broker referral code carried from a /ref/<code> link (Phase 12 Wave A)
    terms_accepted?: boolean;
    disclosure_accepted?: boolean;
  }): Promise<void> {
    // Creates the account. We intentionally do NOT log the user in here — the
    // frontend shows a "check your email" screen and the user signs in next,
    // exactly as it did with Supabase email confirmation.
    await rawRequest("/auth/register/", { method: "POST", body: payload });
  },

  /** `otp` = the authenticator code, needed when two-factor is on (error code otp_required). */
  async login(email: string, password: string, otp?: string): Promise<AuthResult> {
    const data = (await rawRequest("/auth/login/", {
      method: "POST",
      body: { email, password, ...(otp ? { otp } : {}) },
    })) as AuthResult;
    tokenStore.set(data.session.access_token, data.session.refresh_token);
    return data;
  },

  async me(): Promise<ApiUser> {
    return (await rawRequest("/auth/me/", { auth: true })) as ApiUser;
  },

  async logout(): Promise<void> {
    const refresh = tokenStore.refresh;
    try {
      if (refresh) {
        await rawRequest("/auth/logout/", { method: "POST", auth: true, body: { refresh } });
      }
    } finally {
      tokenStore.clear();
    }
  },

  /** Request a password-reset link. Always resolves (server never reveals if the email exists). */
  async requestPasswordReset(email: string): Promise<void> {
    await rawRequest("/auth/password/reset/", { method: "POST", body: { email } });
  },

  /** Set a new password from the emailed uid+token. Throws on an invalid/expired token (400). */
  async confirmPasswordReset(payload: {
    uid: string;
    token: string;
    new_password: string;
  }): Promise<void> {
    await rawRequest("/auth/password/reset/confirm/", { method: "POST", body: payload });
  },

  /** Email the signed-in user a fresh confirmation link (rate-limited server-side). */
  async resendVerification(): Promise<{ detail: string; verified: boolean }> {
    return (await rawRequest("/auth/email/resend/", { method: "POST", auth: true })) as {
      detail: string;
      verified: boolean;
    };
  },

  /** Confirm an email-verification link (uid+token). Throws on an invalid/expired token (400). */
  async verifyEmail(payload: { uid: string; token: string }): Promise<void> {
    await rawRequest("/auth/email/verify/", { method: "POST", body: payload });
  },

  /** Sign in / up with a Google GIS id_token. Returns the same shape as login. */
  async googleOAuth(idToken: string, ref?: string | null, otp?: string): Promise<AuthResult> {
    const data = (await rawRequest("/auth/oauth/google/", {
      method: "POST",
      body: { id_token: idToken, ...(ref ? { ref } : {}), ...(otp ? { otp } : {}) },
    })) as AuthResult;
    tokenStore.set(data.session.access_token, data.session.refresh_token);
    return data;
  },
};

// --------------------------------------------------------------------------- //
// Settings › account (apps/core/account.py): profile, photo, password, two-factor,
// signed-in devices, deactivate / delete.
// --------------------------------------------------------------------------- //
export interface DeviceSession {
  id: string;
  device: { type: "mobile" | "tablet" | "desktop" | string; os: string; browser: string };
  created_at: string;
  last_seen_at: string;
  current: boolean;
}

export const accountApi = {
  updateProfile: (body: { first_name?: string; last_name?: string; phone?: string; country?: string; city?: string }) =>
    rawRequest("/auth/me/profile/", { method: "PATCH", auth: true, body }) as Promise<ApiUser>,
  uploadAvatar: (file: File) => {
    const form = new FormData();
    form.append("avatar", file);
    return rawUpload("/auth/me/avatar/", form) as Promise<{ avatar_url: string }>;
  },
  removeAvatar: () => rawRequest("/auth/me/avatar/", { method: "DELETE", auth: true }) as Promise<{ avatar_url: null }>,
  changePassword: (current_password: string, new_password: string) =>
    rawRequest("/auth/password/change/", { method: "POST", auth: true, body: { current_password, new_password } }),
  twoFactorSetup: () =>
    rawRequest("/auth/2fa/setup/", { method: "POST", auth: true }) as Promise<{ secret: string; otpauth_uri: string }>,
  twoFactorEnable: (code: string) =>
    rawRequest("/auth/2fa/enable/", { method: "POST", auth: true, body: { code } }) as Promise<{ enabled: boolean }>,
  twoFactorDisable: (code: string) =>
    rawRequest("/auth/2fa/disable/", { method: "POST", auth: true, body: { code } }) as Promise<{ enabled: boolean }>,
  sessions: () => rawRequest("/auth/sessions/", { auth: true }) as Promise<DeviceSession[]>,
  endSession: (id: string) => rawRequest(`/auth/sessions/${id}/`, { method: "DELETE", auth: true }),
  endOtherSessions: () =>
    rawRequest("/auth/sessions/end-others/", { method: "POST", auth: true }) as Promise<{ ended: number }>,
  deactivate: (password: string) =>
    rawRequest("/auth/account/deactivate/", { method: "POST", auth: true, body: { password } }),
  deleteAccount: (password: string, confirm: string) =>
    rawRequest("/auth/account/delete/", { method: "POST", auth: true, body: { password, confirm } }),
};

// --------------------------------------------------------------------------- //
// Property read API (Phase 2) — PUBLIC (no auth). Replaces the static
// src/data/properties.ts as the data source for the property-reading screens.
// Returns the exact `Property` shape the components already consume.
// --------------------------------------------------------------------------- //
async function publicGet(path: string): Promise<unknown> {
  // Property text the admin wrote in French arrives under the usual English keys.
  const french = path.startsWith("/properties/") && localStorage.getItem("language") === "fr";
  const res = await fetch(`${API_BASE_URL}${path}${french ? "?lang=fr" : ""}`, {
    headers: { "Content-Type": "application/json" },
  });
  const data = await parse(res);
  if (!res.ok) {
    throw buildError(messageFromBody(data, `Request failed (${res.status})`), res.status, data);
  }
  return data;
}

export interface UnitPricePoint {
  date: string;
  price: string;
  previousPrice?: string;
  label: string;
  labelAr?: string;
  note: string;
  noteAr?: string;
}

export interface UnitPriceSummary {
  launchPrice: string;
  currentPrice: string;
  changePct: string;
  label: string;           // current phase name ("" when none)
  labelAr: string;
  updatedAt: string | null; // last recorded change (null = unchanged since launch)
  points: UnitPricePoint[];
}

export const propertiesApi = {
  /** Full catalogue (bare array) — Marketplace filters this client-side. */
  list: () => publicGet("/properties/") as Promise<any[]>,
  /** Full detail incl. the model-specific nested block + data room. */
  detail: (idOrSlug: string) => publicGet(`/properties/${idOrSlug}/`),
  /** Index featured carousel. */
  featured: () => publicGet("/properties/featured/") as Promise<any[]>,
  /** Closed deals for FundedProperties. */
  funded: () => publicGet("/properties/funded/") as Promise<any[]>,
  /** Each property's Wyoming registrations (SPV filing, digital asset ID) for the Verification Center. */
  registrations: () =>
    publicGet("/properties/registrations/") as Promise<{
      id: string; name: string; nameAr: string; spvName: string; filingId: string; digitalAssetId: string;
    }[]>,
  /** Off-plan unit price: launch, current, % change since launch, phase name and every
   *  recorded change (oldest first; the first point is the launch price). */
  prices: (idOrSlug: string) =>
    publicGet(`/properties/${idOrSlug}/prices/`) as Promise<UnitPriceSummary>,
  /** Real aggregate platform stats for the Marketplace GlobalStats band (all 0 on an empty catalogue). */
  stats: () =>
    publicGet("/properties/stats/") as Promise<{
      totalProperties: number;
      ready: number;
      construction: number;
      funded: number;
      totalInvestors: number;
      totalValue: number;
      avgYield: number;
      developers: number;
      cities: number;
    }>,
};

// --------------------------------------------------------------------------- //
// Investment API (Phase 3 Wave 2) — authenticated. SPEC §4.1.
// The server computes amount, price, ownership and symbol from the REAL property;
// the client only chooses which property and how many tokens.
// --------------------------------------------------------------------------- //
export interface CreateInvestmentResult {
  success: boolean;
  investment_id?: string;
  tokens_minted?: boolean;
  certificate_generated?: boolean;
  // Machine-readable error code on rejection (e.g. "kyc_required" — Phase 4 gate).
  code?: string;
  error?: string;
}

export const investmentsApi = {
  /**
   * Create an investment. Normal buy: server charges the full price.
   * Installment (Wave B): pass `is_installment` + the terms — the server charges only
   * the DOWN-PAYMENT (settlement-gated) and mints the full position LOCKED on the webhook.
   */
  create: (payload: {
    property_id: string;
    token_amount: number;
    payment_method: string;
    is_installment?: boolean;
    down_payment_percent?: number;
    n_installments?: number;
    frequency?: "monthly" | "quarterly";
    /** The unit price the buyer saw — the server answers 409 PRICE_CHANGED if it moved. */
    expected_unit_price?: number;
    /** Wallet purchase: "family" asks for the family reinvestment rate (eligible owners only). */
    reinvest_mode?: "standard" | "family";
    /** True only on the "Reinvest returns" path — the one purchase that gets the discount. */
    reinvest?: boolean;
  }) =>
    rawRequest("/investments/", {
      method: "POST",
      auth: true,
      body: payload,
    }) as Promise<CreateInvestmentResult>,
  /** Reinvestment discount rates for the caller (a full purchase paid from the wallet). */
  reinvestSettings: () =>
    rawRequest("/investments/reinvest-settings/", { auth: true }) as Promise<{
      discount_percent: number;
      family_discount_percent: number;
      family_eligible: boolean;
      /** Returns not yet reinvested — the most the discount applies to. */
      available_returns: number;
    }>,
  /** Mint tokens for an already-paid investment (when the wallet came later). */
  mint: (investmentId: string) =>
    rawRequest(`/investments/${investmentId}/mint/`, {
      method: "POST",
      auth: true,
    }) as Promise<CreateInvestmentResult & { tx_hash?: string; pending_reason?: string }>,
  /** Read one of the caller's investments — used to POLL payment/mint status. */
  get: (investmentId: string) =>
    rawRequest(`/investments/${investmentId}/`, { auth: true }) as Promise<{
      id: string;
      payment_status: "pending" | "processing" | "completed" | "failed";
      tokens_minted: boolean;
      token_amount: number;
      token_symbol: string;
      // Nova certificate (sukuk) review state (null for other methods).
      sukuk?: { status: "pending" | "approved" | "rejected"; review_notes: string } | null;
    }>,
  /**
   * Nova certificate (sukuk): attach the PDF + optional reviewer metadata to a PENDING
   * sukuk investment (multipart). Settlement is ADMIN-gated — this only submits for review
   * (no charge, no mint).
   */
  uploadSukukCertificate: (
    investmentId: string,
    file: File,
    meta?: { sukukId?: string; issuer?: string; claimedValue?: string; validityDate?: string },
  ) => {
    const form = new FormData();
    form.append("file", file);
    if (meta?.sukukId) form.append("sukuk_id", meta.sukukId);
    if (meta?.issuer) form.append("issuer", meta.issuer);
    if (meta?.claimedValue) form.append("claimed_value", meta.claimedValue);
    if (meta?.validityDate) form.append("validity_date", meta.validityDate);
    return rawUpload(`/payments/sukuk/${investmentId}/certificate/`, form) as Promise<{
      id: string;
      investment_id: string;
      status: string;
    }>;
  },
  /**
   * The caller's Nova certificate (sukuk) investments that aren't yet holdings — PENDING
   * (certificate under review) or FAILED (rejected + reason). Approved ones appear as real
   * token holdings instead.
   */
  sukukInvestments: () =>
    rawRequest("/investments/sukuk/", { auth: true }) as Promise<SukukInvestmentRow[]>,
};

export interface SukukInvestmentRow {
  id: string;
  property_id: string;
  property_name: string;
  property_name_ar?: string;
  token_amount: number;
  settlement_amount: number;
  state: "under_review" | "rejected";
  review_notes: string;
  created_at: string;
}

// --------------------------------------------------------------------------- //
// Payments API (Phase 5 Wave 1) — Stripe card. SPEC §6.
// Raw card data NEVER passes through here: the browser confirms the card directly
// with Stripe using the client_secret; minting is gated on the Stripe webhook.
// --------------------------------------------------------------------------- //
export const paymentsApi = {
  /** Browser-safe publishable key (configured=false when Stripe is deferred). */
  stripeConfig: () =>
    rawRequest("/payments/stripe/config/", { auth: true }) as Promise<{
      configured: boolean;
      publishable_key: string;
    }>,
  /** Start a card payment for a (pending) investment → returns the client_secret. */
  createStripeIntent: (investmentId: string, savedCardId?: string | null) =>
    rawRequest("/payments/stripe/create-intent/", {
      method: "POST",
      auth: true,
      body: { investment_id: investmentId, ...(savedCardId ? { saved_card_id: savedCardId } : {}) },
    }) as Promise<{
      client_secret: string;
      publishable_key: string;
      payment_id: string;
      investment_id: string;
    }>,
  /**
   * Start a crypto payment (Wave 2, NOW Payments) for a (pending) investment →
   * returns the REAL deposit address + exact crypto amount + currency to display.
   * The buyer pays the address directly; minting is gated on the NOW IPN.
   */
  createNowPayment: (investmentId: string, payCurrency: string) =>
    rawRequest("/payments/nowpayments/create/", {
      method: "POST",
      auth: true,
      body: { investment_id: investmentId, pay_currency: payCurrency },
    }) as Promise<{
      payment_id: string;
      pay_address: string;
      pay_amount: string | null;
      pay_currency: string;
      investment_id: string;
    }>,
  /**
   * Start a crypto payment (Wave 2, NOW Payments) for a (pending) investment via a HOSTED
   * INVOICE → returns a NOW-hosted `invoice_url` the buyer opens to pick the coin + pay on
   * NOW's branded page (address/QR + timer + status). Minting is gated on the NOW IPN, matched
   * back by order_id. 503 ⇒ NOW not configured; 400 `amount_below_minimum` ⇒ under NOW's floor.
   */
  createNowInvoice: (investmentId: string) =>
    rawRequest("/payments/nowpayments/invoice/", {
      method: "POST",
      auth: true,
      body: { investment_id: investmentId },
    }) as Promise<{
      invoice_url: string;
      invoice_id: string;
      investment_id: string;
    }>,
  /**
   * DEPOSIT / top-up (card) — start a Stripe charge that CREDITS the caller's balance
   * (no investment, no mint). Returns the client_secret to confirm with Elements. The
   * balance is credited only on the confirmed webhook. 503 ⇒ Stripe not configured.
   */
  createDepositStripe: (amount: number, target: "wallet" | "lp" = "wallet", savedCardId?: string | null) =>
    rawRequest("/payments/deposit/stripe/", {
      method: "POST",
      auth: true,
      body: { amount, target, ...(savedCardId ? { saved_card_id: savedCardId } : {}) },
    }) as Promise<{
      client_secret: string;
      publishable_key: string;
      payment_id: string;
      deposit_id: string;
    }>,
  /**
   * DEPOSIT / top-up (crypto) — start a NOW Payments charge that CREDITS the balance →
   * returns the REAL deposit address + amount. Credited only on the confirmed IPN.
   * 503 ⇒ NOW not configured.
   */
  createDepositNow: (amount: number, payCurrency: string, target: "wallet" | "lp" = "wallet") =>
    rawRequest("/payments/deposit/nowpayments/", {
      method: "POST",
      auth: true,
      body: { amount, pay_currency: payCurrency, target },
    }) as Promise<{
      payment_id: string;
      pay_address: string;
      pay_amount: string | null;
      pay_currency: string;
      deposit_id: string;
    }>,
  /**
   * DEPOSIT / top-up (crypto, HOSTED INVOICE) — returns a NOW-hosted `invoice_url` the caller
   * completes on NOW's page. The balance is credited only on the confirmed IPN (matched by
   * order_id). 503 ⇒ NOW not configured; 400 `amount_below_minimum` ⇒ under NOW's floor.
   */
  createDepositNowInvoice: (amount: number, target: "wallet" | "lp" = "wallet") =>
    rawRequest("/payments/deposit/nowpayments/invoice/", {
      method: "POST",
      auth: true,
      body: { amount, target },
    }) as Promise<{
      invoice_url: string;
      invoice_id: string;
      deposit_id: string;
    }>,
  /**
   * DEPOSIT / top-up (manual bank transfer) — the platform's receiving-account details the
   * user wires funds to. `configured` is false (details omitted) until the operator sets them.
   */
  bankDepositDetails: () =>
    rawRequest("/payments/deposit/bank/details/", { auth: true }) as Promise<{
      configured: boolean;
      bank_name?: string;
      account_name?: string;
      account_number?: string;
      iban?: string;
      swift?: string;
      address?: string;
      routing_number?: string;
      intermediary_swift?: string;
      beneficiary_address?: string;
      note?: string;
    }>,
  /**
   * DEPOSIT / top-up (manual bank transfer) — create a PENDING deposit with the uploaded
   * payment proof (multipart). Credits NOTHING now; an admin reviews the proof and approves
   * later → the balance is credited. Returns the reference to quote in the transfer. 503 ⇒
   * bank transfers not configured.
   */
  createBankDeposit: (amount: number, file: File, target: "wallet" | "lp" = "wallet") => {
    const form = new FormData();
    form.append("amount", String(amount));
    form.append("target", target);
    form.append("file", file);
    return rawUpload("/payments/deposit/bank/", form) as Promise<{
      deposit_id: string;
      reference: string;
      status: string;
    }>;
  },
};

// --------------------------------------------------------------------------- //
// Payout / payment instruments (client note 11) — real Django endpoints that
// REPLACE the dead Supabase managers (bank accounts, crypto wallets, saved cards).
// Self-scoped (JWT); the backend masks bank/IBAN numbers and stores no PAN.
// --------------------------------------------------------------------------- //
export const paymentMethodsApi = {
  // Bank accounts (send RAW account_number/iban — the server masks + never persists raw).
  listBankAccounts: () =>
    rawRequest("/wallets/payment-methods/bank-accounts/", { auth: true }) as Promise<any[]>,
  addBankAccount: (body: Record<string, unknown>) =>
    rawRequest("/wallets/payment-methods/bank-accounts/", { method: "POST", auth: true, body }) as Promise<any>,
  updateBankAccount: (id: string, body: Record<string, unknown>) =>
    rawRequest(`/wallets/payment-methods/bank-accounts/${id}/`, { method: "PATCH", auth: true, body }) as Promise<any>,
  deleteBankAccount: (id: string) =>
    rawRequest(`/wallets/payment-methods/bank-accounts/${id}/`, { method: "DELETE", auth: true }) as Promise<void>,
  setDefaultBankAccount: (id: string) =>
    rawRequest(`/wallets/payment-methods/bank-accounts/${id}/set-default/`, { method: "POST", auth: true }) as Promise<any>,
  // Crypto wallets
  listCryptoWallets: () =>
    rawRequest("/wallets/payment-methods/crypto-wallets/", { auth: true }) as Promise<any[]>,
  addCryptoWallet: (body: Record<string, unknown>) =>
    rawRequest("/wallets/payment-methods/crypto-wallets/", { method: "POST", auth: true, body }) as Promise<any>,
  updateCryptoWallet: (id: string, body: Record<string, unknown>) =>
    rawRequest(`/wallets/payment-methods/crypto-wallets/${id}/`, { method: "PATCH", auth: true, body }) as Promise<any>,
  deleteCryptoWallet: (id: string) =>
    rawRequest(`/wallets/payment-methods/crypto-wallets/${id}/`, { method: "DELETE", auth: true }) as Promise<void>,
  setDefaultCryptoWallet: (id: string) =>
    rawRequest(`/wallets/payment-methods/crypto-wallets/${id}/set-default/`, { method: "POST", auth: true }) as Promise<any>,
  // Saved cards (brand/last4/expiry/holder only — never a PAN)
  listCards: () =>
    rawRequest("/wallets/payment-methods/cards/", { auth: true }) as Promise<any[]>,
  /** Start saving a card: a Stripe SetupIntent client secret to confirm in the browser. */
  cardSetup: () =>
    rawRequest("/wallets/payment-methods/cards/setup/", { method: "POST", auth: true }) as Promise<{
      client_secret: string;
      setup_intent_id: string;
      publishable_key: string;
    }>,
  /** Save the card once Stripe confirmed the SetupIntent (details are read from Stripe). */
  addCard: (body: { setup_intent_id: string }) =>
    rawRequest("/wallets/payment-methods/cards/", { method: "POST", auth: true, body }) as Promise<any>,
  deleteCard: (id: string) =>
    rawRequest(`/wallets/payment-methods/cards/${id}/`, { method: "DELETE", auth: true }) as Promise<void>,
  setDefaultCard: (id: string) =>
    rawRequest(`/wallets/payment-methods/cards/${id}/set-default/`, { method: "POST", auth: true }) as Promise<any>,
  // Audit trail (read-only, self-scoped)
  auditLog: () =>
    rawRequest("/wallets/payment-methods/audit-log/", { auth: true }) as Promise<any[]>,
};

// --------------------------------------------------------------------------- //
// Reinvestments — spend accrued internal balance (distribution/sale yield) to buy more
// tokens via the normal invest+mint path (payment_method="balance"; no PSP). The buy is
// the existing investmentsApi.create with payment_method:"balance"; this api only reads
// the self-scoped HISTORY (balance-funded investments). Available balance = walletsApi
// .balance(). NO bonus/discount in v1 (deferred product decision). REINVESTMENTS_SURFACE.md.
// --------------------------------------------------------------------------- //
export interface ReinvestmentRow {
  id: string;
  property_id: string;
  property_name: string;
  property_name_ar?: string;
  source_amount: number;       // amount spent from balance (== net; no discount in v1)
  discount_amount: number;     // always 0 in v1 (bonus deferred)
  net_investment_value: number;
  token_amount: number;
  token_symbol: string;
  tokens_minted: boolean;
  status: "completed" | "pending" | "failed" | string;
  created_at: string;
}

export const reinvestmentsApi = {
  /** The caller's reinvestments (balance-funded buys), newest first. */
  history: () =>
    rawRequest("/investments/reinvestments/", { auth: true }) as Promise<ReinvestmentRow[]>,
};

// --------------------------------------------------------------------------- //
// Family accounts (Wave A) — self-scoped records + allocation config. Repoints the LAST
// Supabase-backed domain onto Django. NO money/tokens/payout this wave: a "transfer" writes a
// record-only FamilyTransaction (status pending), banks are stored MASKED (last-4 only), and
// members are passive sub-records (no user/KYC/wallet). FAMILY_SURFACE.md.
// --------------------------------------------------------------------------- //
export interface FamilyAccountRow {
  id: string;
  investor_id: string;
  member_name: string;
  member_email: string;
  relationship: string;
  status: "pending" | "active" | "suspended";
  access_level: "view_only" | "authorized";
  allocated_returns_percent: number;
  total_transferred: number;
  // Wave B — the REAL internal accrual position (the auto-allocation engine).
  // accrued_total = Σ carved; withdrawn_total = Σ withdrawn; accrued_balance = withdrawable now.
  accrued_total: number;
  accrued_balance: number;
  withdrawn_total: number;
  linked_at: string;
  created_at: string;
  updated_at: string;
}
export interface FamilyAccrualEntryRow {
  id: string;
  family_account_id: string;
  entry_type: "accrual" | "withdrawal";
  amount: number;
  distribution_id: string | null;
  allocation_percent: number;
  owner_share: number;
  withdrawal_id: string | null;
  memo: string | null;
  created_at: string;
}
export interface FamilyAccrualLedger {
  member_id: string;
  member_name: string;
  allocated_returns_percent: number;
  accrued_total: number;
  accrued_balance: number;
  withdrawn_total: number;
  entries: FamilyAccrualEntryRow[];
}
export interface FamilyAccrualWithdrawResult {
  withdrawal: {
    id: string;
    amount: number;
    method: string;
    status: string;
    reference: string;
    created_at: string;
  };
  member: FamilyAccountRow;
}
export interface FamilyBankAccountRow {
  id: string;
  family_account_id: string;
  bank_name: string;
  bank_code: string | null;
  account_holder_name: string;
  account_number_masked: string;
  iban_masked: string | null;
  currency: string;
  is_verified: boolean;
  is_primary: boolean;
  created_at: string;
  updated_at: string;
}
export interface FamilyTransferScheduleRow {
  id: string;
  family_account_id: string;
  bank_account_id: string;
  schedule_type: "immediate" | "weekly" | "monthly" | "quarterly" | "threshold";
  threshold_amount: number | null;
  next_transfer_date: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}
export interface FamilyTransactionRow {
  id: string;
  family_account_id: string;
  bank_account_id: string | null;
  transaction_type: string;
  amount: number | null;
  currency: string;
  status: "pending" | "processing" | "completed" | "failed";
  reference_number: string | null;
  description: string | null;
  metadata: Record<string, unknown> | null;
  initiated_by: string;
  created_at: string;
}

export const familyApi = {
  accounts: () => rawRequest("/family/accounts/", { auth: true }) as Promise<FamilyAccountRow[]>,
  createAccount: (payload: { member_name: string; member_email: string; relationship: string }) =>
    rawRequest("/family/accounts/", { method: "POST", auth: true, body: payload }) as Promise<FamilyAccountRow>,
  /** Partial update: member fields, status, access_level, and/or allocated_returns_percent (≤100% enforced server-side). */
  updateAccount: (id: string, payload: Record<string, unknown>) =>
    rawRequest(`/family/accounts/${id}/`, { method: "PATCH", auth: true, body: payload }) as Promise<FamilyAccountRow>,
  deleteAccount: (id: string) =>
    rawRequest(`/family/accounts/${id}/`, { method: "DELETE", auth: true }),
  banks: () => rawRequest("/family/banks/", { auth: true }) as Promise<FamilyBankAccountRow[]>,
  /** Link a bank. The full account_number/iban are MASKED server-side and never stored. */
  addBank: (payload: Record<string, unknown>) =>
    rawRequest("/family/banks/", { method: "POST", auth: true, body: payload }) as Promise<FamilyBankAccountRow>,
  schedules: () => rawRequest("/family/schedules/", { auth: true }) as Promise<FamilyTransferScheduleRow[]>,
  createSchedule: (payload: Record<string, unknown>) =>
    rawRequest("/family/schedules/", { method: "POST", auth: true, body: payload }) as Promise<FamilyTransferScheduleRow>,
  transactions: () => rawRequest("/family/transactions/", { auth: true }) as Promise<FamilyTransactionRow[]>,
  /** RECORD-ONLY transfer intent (status pending). Moves NO money/tokens this wave. */
  recordTransfer: (payload: { family_account_id: string; bank_account_id?: string; amount: number; transfer_type?: string; description?: string }) =>
    rawRequest("/family/transactions/", { method: "POST", auth: true, body: payload }) as Promise<FamilyTransactionRow>,
  /** Wave B — a member's REAL internal accrual ledger (summary + append-only history). */
  accruals: (accountId: string) =>
    rawRequest(`/family/accounts/${accountId}/accruals/`, { auth: true }) as Promise<FamilyAccrualLedger>,
  /**
   * Wave B — the OWNER withdraws a member's accrued cash himself via the EXISTING wallet
   * withdrawal path (NO external bank rail). `amount` omitted → the full accrued balance.
   */
  withdrawAccrual: (accountId: string, payload: { amount?: number; method?: "bank" | "crypto"; notes?: string } = {}) =>
    rawRequest(`/family/accounts/${accountId}/withdraw/`, { method: "POST", auth: true, body: payload }) as Promise<FamilyAccrualWithdrawResult>,
};

// --------------------------------------------------------------------------- //
// PWA settings — a SINGLETON global-config row (app branding + install-prompt
// toggle), repointed off Supabase. GET is public (the app reads its own branding
// + install gate); the WRITE is ADMIN-ONLY (global config). No PII/secrets.
// --------------------------------------------------------------------------- //

export interface PWASettingsRow {
  id: number;
  app_name: string;
  app_short_name: string;
  app_description: string;
  theme_color: string;
  background_color: string;
  install_prompt_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export const pwaSettingsApi = {
  /** The singleton config (readable app-wide for branding). */
  get: () => rawRequest("/pwa-settings/") as Promise<PWASettingsRow>,
  /** Admin-only partial update of global app config (403 for non-admins). */
  update: (payload: Partial<PWASettingsRow>) =>
    rawRequest("/pwa-settings/", { method: "PATCH", auth: true, body: payload }) as Promise<PWASettingsRow>,
};

// --------------------------------------------------------------------------- //
// Support / tickets — the backend for Support.tsx (was 100% mock). Self-scoped CRUD:
// the caller's own tickets + a real unresolved count; the New-Ticket form POSTs here.
// Fields mirror the form EXACTLY (subject / category / priority / details + the open/
// pending/resolved status the badges render). AI-assistant + live-chat stay deferred.
// --------------------------------------------------------------------------- //
export interface SupportTicketRow {
  id: string;
  reference: string;             // TKT-#### (the list's mono ref)
  subject: string;
  category: "investment" | "payments" | "account" | "technical" | "other" | string;
  priority: "low" | "medium" | "high" | string;
  details: string;
  status: "open" | "pending" | "resolved" | string;
  created_at: string;
  updated_at: string;
}
export interface SupportTicketsResponse {
  tickets: SupportTicketRow[];
  unresolved_count: number;      // real count (open + pending) for the tab badge
}

export const supportApi = {
  /** The caller's own tickets (newest first) + the real unresolved count. */
  tickets: () =>
    rawRequest("/support/tickets/", { auth: true }) as Promise<SupportTicketsResponse>,
  /** Submit a new ticket (the New-Ticket form). */
  create: (payload: { subject: string; category: string; priority: string; details: string }) =>
    rawRequest("/support/tickets/", { method: "POST", auth: true, body: payload }) as Promise<SupportTicketRow>,
  /** One ticket with its conversation. */
  detail: (id: string) => rawRequest(`/support/tickets/${id}/`, { auth: true }) as Promise<SupportTicketThread>,
  /** Reply on a ticket (reopens it for the support team). */
  reply: (id: string, body: string) =>
    rawRequest(`/support/tickets/${id}/messages/`, { method: "POST", auth: true, body: { body } }) as Promise<SupportTicketThread>,
};

export interface SupportTicketThread extends SupportTicketRow {
  messages: { id: string; from_support: boolean; body: string; created_at: string }[];
}

// --------------------------------------------------------------------------- //
// Wallet + KYC API (Phase 4) — authenticated. SPEC §3.4 / §3.2.
// Repoints the frontend's wallet/KYC/holdings layer off Supabase onto Django.
// --------------------------------------------------------------------------- //
export interface Wallet {
  id: string;
  wallet_address: string;
  network: string;
  wallet_type: string;
  created_at: string;
}

export interface KycStatus {
  status: "pending" | "submitted" | "approved" | "rejected";
  submitted_at: string | null;
  approved_at: string | null;
  rejected_at?: string | null;
  rejection_reason?: string | null;
}

export interface KycAccessToken {
  configured: boolean;
  token?: string;
  code?: string;
  /** True when the access-token request failed with 401 — the session is dead (re-login),
   * NOT that the provider is unconfigured. Lets the UI prompt sign-in instead of the dev path. */
  unauthorized?: boolean;
}

export const kycApi = {
  /** The caller's KYC status (defaults to a `pending` record server-side). */
  me: () => rawRequest("/kyc/me/", { auth: true }) as Promise<KycStatus>,
  /** Create/advance the KYC record to `submitted` and persist any personal info. */
  submit: (payload: Record<string, unknown> = {}) =>
    rawRequest("/kyc/submit/", { method: "POST", auth: true, body: payload }) as Promise<KycStatus>,
  /**
   * Issue a Sumsub WebSDK access token. When the provider is unconfigured (keys
   * deferred), the backend returns 503 + a machine code — we normalise that into
   * `{ configured: false, code }` so the UI degrades to the dev path, never throws.
   */
  accessToken: async (): Promise<KycAccessToken> => {
    try {
      return (await rawRequest("/kyc/access-token/", {
        method: "POST",
        auth: true,
      })) as KycAccessToken;
    } catch (err) {
      // A 401 means the SESSION is dead (the access token was rejected and the refresh
      // failed) — NOT that the provider is unconfigured. Surface it distinctly so the UI
      // prompts a re-login instead of silently taking the "unconfigured (dev)" path.
      if ((err as ApiError).status === 401) {
        return { configured: false, unauthorized: true };
      }
      const data = ((err as ApiError).data ?? {}) as { configured?: boolean; code?: string };
      return { configured: false, code: data.code || "kyc_provider_unconfigured" };
    }
  },
};

/** An internal-balance ledger entry (credit/debit). `source` localized on the frontend. */
export interface BalanceTransactionRow {
  id: string;
  entry_type: "credit" | "debit";
  amount: number;
  source: string;   // distribution | secondary_sale | broker_commission | primary_sale | withdrawal | ...
  reference: string;
  memo: string;
  created_at: string;
}

export type CardWaitlistType = "personal" | "family" | "dependent";
export type CardWaitlistStatus = { joined: boolean; card_type: CardWaitlistType | null; joined_at: string | null };

export const walletsApi = {
  /** The caller's custodial wallet, or null when none exists yet (404). */
  me: async (): Promise<Wallet | null> => {
    try {
      return (await rawRequest("/wallets/me/", { auth: true })) as Wallet;
    } catch (err) {
      if ((err as ApiError).status === 404) return null;
      throw err;
    }
  },
  /** Create (or return the existing) custodial wallet. KYC-gated server-side. */
  create: () => rawRequest("/wallets/", { method: "POST", auth: true }) as Promise<Wallet>,
  /** The wallet's OwnershipToken positions (owner-only). */
  tokens: (walletId: string) =>
    rawRequest(`/wallets/${walletId}/tokens/`, { auth: true }) as Promise<any[]>,
  /** The wallet's on-chain transactions (owner-only). */
  transactions: (walletId: string) =>
    rawRequest(`/wallets/${walletId}/transactions/`, { auth: true }) as Promise<any[]>,
  /** The caller's internal USD proceeds balance (withdrawable). Phase 6 Wave 3. */
  balance: () =>
    rawRequest("/wallets/balance/", { auth: true }) as Promise<{
      current_balance: number;
      currency: string;
    }>,
  /** The caller's internal-balance ledger history (credits/debits, self-scoped). */
  balanceTransactions: () =>
    rawRequest("/wallets/balance/transactions/", { auth: true }) as Promise<BalanceTransactionRow[]>,
  /** BRX Visa cards are "Coming soon": the caller's place on the card waitlist. */
  cardWaitlist: () =>
    rawRequest("/wallets/card-waitlist/", { auth: true }) as Promise<CardWaitlistStatus>,
  /** Join the card waitlist (or change the card asked for). */
  joinCardWaitlist: (card_type: CardWaitlistType) =>
    rawRequest("/wallets/card-waitlist/", { method: "POST", auth: true, body: { card_type } }) as Promise<CardWaitlistStatus>,
  /** The caller's withdrawal history. */
  withdrawals: () => rawRequest("/wallets/withdrawals/", { auth: true }) as Promise<any[]>,
  /** Request a withdrawal of internal balance (debits it + records a pending request). The
   *  destination id points at one of the caller's saved payout methods (required server-side). */
  requestWithdrawal: (payload: {
    amount: number;
    method: string;
    notes?: string;
    bank_account_id?: string;
    crypto_wallet_id?: string;
    route?: "manual" | "auto";
    speed?: "standard" | "instant";
  }) => rawRequest("/wallets/withdrawals/", { method: "POST", auth: true, body: payload }),
  /** What the withdraw form can offer: automatic bank payouts via Stripe, instant fee/limits. */
  payoutOptions: () =>
    rawRequest("/wallets/payouts/options/", { auth: true }) as Promise<PayoutOptions>,
  /** A Stripe-hosted link to set up the caller's payout account (bank + optional debit card). */
  payoutConnect: (country?: string) =>
    rawRequest("/wallets/payouts/connect/", {
      method: "POST",
      auth: true,
      body: country ? { country } : {},
    }) as Promise<{ url: string }>,
};

export interface PayoutOptions {
  bank_auto: boolean;
  connect_status: "none" | "pending" | "verified";
  auto_approve_limit: number;
  instant_enabled: boolean;
  instant_fee_percent: number;
  instant_max: number;
}

// --------------------------------------------------------------------------- //
// Investor PEER secondary market (Phase 6 Wave 3) — one-shot listings, on-chain
// settlement server-side. SPEC §2.8/§3.9. (NOT the bid/ask order book — deferred.)
// --------------------------------------------------------------------------- //
/** The fees and net for each side of a secondary sale (GET /secondary-market/fee-preview/). */
export interface SecondaryFeePreview {
  total: number;
  units: number;
  lp_units: number;
  lp_value: number;
  buyer_fee_percent: number;
  buyer_fee: number;
  buyer_total: number;
  seller_fee_percent: number;
  seller_fee: number;
  seller_net: number;
  lp_share_percent: number;
  lp_share: number;
  platform: number;
}

export const secondaryMarketApi = {
  /** What selling `units` at `price` means for each side now (2026-11 fee schedule). */
  feePreview: (propertyId: string, units: number, price: number) =>
    rawRequest(
      `/secondary-market/fee-preview/?property_id=${encodeURIComponent(propertyId)}&units=${units}&price=${price}`,
      { auth: true },
    ) as Promise<SecondaryFeePreview>,
  /** Browse: `my_listings` (own) + `listings` (others' listed inventory) + the resale fee %
   *  (paid by the buyer on top of the price). */
  market: () =>
    rawRequest("/secondary-market/", { auth: true }) as Promise<{
      my_listings: any[];
      listings: any[];
      fee_percent?: number;
    }>,
  /** List your UNLOCKED tokens (KYC-approved; server escrow-locks + computes the resale fee). */
  listAsset: (payload: Record<string, unknown>) =>
    rawRequest("/secondary-market/", { method: "POST", auth: true, body: payload }),
  /** Seller-scoped cancel → unlock escrow. */
  cancelListing: (listingId: string) =>
    rawRequest(`/secondary-market/${listingId}/cancel/`, { method: "POST", auth: true }),
  /** Buy a listing (KYC-approved investor) → on-chain transfer + UserBalance settlement. A
   *  position listing also needs the cash + fee the buyer saw (else 409 POSITION_CHANGED). */
  purchaseListing: (
    listingId: string,
    expected?: { expected_cash: number; expected_fee: number; units?: number },
  ) =>
    rawRequest(`/secondary-market/${listingId}/purchase/`, {
      method: "POST",
      auth: true,
      body: expected ?? {},
    }) as Promise<{ completed: boolean; already?: boolean; tx_hash?: string; explorer_tx?: string; plan_id?: string }>,
  /** List a whole active installment plan as one position (off-plan §6), or `units` of it. */
  listPosition: (payload: { plan_id: string; price_per_unit?: number; units?: number }) =>
    rawRequest("/secondary-market/positions/", { method: "POST", auth: true, body: payload }),
  /** A buyer's figures for `units` of a part listing: what they pay now and their schedule. */
  planPartQuote: (listingId: string, units: number) =>
    rawRequest(`/secondary-market/${listingId}/plan-part/?units=${units}`, { auth: true }) as Promise<PlanPartQuote>,
  /** Completed trades involving the caller (trade history). */
  trades: () => rawRequest("/secondary-market/trades/", { auth: true }) as Promise<any[]>,
};

// --------------------------------------------------------------------------- //
// Certificate API (Phase 3 Wave 3) — SPEC §4.1 / §4.2 / §2.3.
// list/generate/download are authenticated; verify is PUBLIC (curated projection).
// --------------------------------------------------------------------------- //
export const certificatesApi = {
  /** The authenticated user's certificates. */
  list: () => rawRequest("/certificates/", { auth: true }) as Promise<any[]>,
  /** Generate (idempotent) the PDF for one of the user's investments. */
  generate: (investmentId: string, status: "provisional" | "final" = "provisional") =>
    rawRequest("/certificates/generate/", {
      method: "POST",
      auth: true,
      body: { investment_id: investmentId, status },
    }) as Promise<{ success: boolean; certificate?: any; error?: string }>,
  /** Owner download of the PDF blob (authenticated). */
  async downloadPdf(certificateId: string): Promise<Blob> {
    const res = await fetch(`${API_BASE_URL}${withDocLang(`/certificates/${certificateId}/pdf/`)}`, {
      headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
    });
    if (!res.ok) {
      throw buildError(`Certificate download failed (${res.status})`, res.status);
    }
    return res.blob();
  },
  /** PUBLIC verification by code — returns the curated projection only. */
  verify: (code: string) => publicGet(`/certificates/verify/${code}/`),
};

// --------------------------------------------------------------------------- //
// Liquidity Provider API (Phase 6 Wave 1) — authenticated. SPEC §2.7 / §3.8.
// Repoints the LP onboarding layer (profile / KYB / wallet / transactions /
// documents) off Supabase onto Django. KYB approval is automatic via the signed
// Sumsub webhook (business level); the WebSDK access-token degrades to 503 (then
// the form/dev path) when keys are deferred. The LP secondary market is a later
// wave and is intentionally NOT touched here.
// --------------------------------------------------------------------------- //

/** Authed multipart upload (files). Retries once on a 401, like rawRequest. */
async function rawUpload(
  path: string,
  form: FormData,
  method = "POST",
  retryOn401 = true,
): Promise<unknown> {
  const headers: Record<string, string> = {};
  if (tokenStore.access) headers.Authorization = `Bearer ${tokenStore.access}`;
  const res = await fetch(`${API_BASE_URL}${path}`, { method, headers, body: form });
  if (res.status === 401 && retryOn401 && tokenStore.refresh) {
    const refreshed = await tryRefresh();
    if (refreshed) return rawUpload(path, form, method, false);
  }
  const data = await parse(res);
  if (!res.ok) {
    throw buildError(messageFromBody(data, `Upload failed (${res.status})`), res.status, data);
  }
  return data;
}

export interface LpKybAccessToken {
  configured: boolean;
  token?: string;
  code?: string;
}

// --------------------------------------------------------------------------- //
// Entity-KYB document vault (Owner / Developer / Partner) — manual-admin-approval
// support. Mirrors the LP KYB-doc pattern: multipart upload + self-scoped blob
// download. Shared row shape + download helper so the three role APIs stay DRY.
// --------------------------------------------------------------------------- //
export interface KybDocumentRow {
  id: string;
  document_name: string;
  document_type: string;
  file_path: string | null;
  file_size: number | null;
  status: string;
  created_at: string;
}

/** Fetch a self-scoped KYB document blob (auth header) and trigger a browser save.
 *  Mirrors partnerApi.downloadDeliverableDocument. */
/** Documents the platform issues come in the language the person has the site in. */
function withDocLang(path: string): string {
  const lang = localStorage.getItem("language");
  if (lang !== "ar" && lang !== "fr") return path;
  return `${path}${path.includes("?") ? "&" : "?"}lang=${lang}`;
}

async function downloadKybDocumentBlob(path: string, filename?: string): Promise<void> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
  });
  if (!res.ok) throw buildError(`Document download failed (${res.status})`, res.status);
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const name = /filename="?([^"]+)"?/.exec(cd)?.[1] || filename || "kyb-document";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export interface ExitTerms {
  discount_percent: number;
  fee_percent: number;
  ttl_minutes: number;
  secondary_fee_percent: number;
  // The 2026-11 fee schedule (apps/secondary_market/fees.py).
  secondary_buyer_fee_percent?: number;
  secondary_seller_fee_percent?: number;
  lp_market_seller_fee_percent?: number;
  lp_fee_share_percent?: number;
  platform_secondary_percent?: number;
  platform_lp_percent?: number;
}

export const lpApi = {
  /** The caller's LP profile, or null when none exists yet (404). */
  profile: async (): Promise<any | null> => {
    try {
      return await rawRequest("/lp/profile/", { auth: true });
    } catch (err) {
      if ((err as ApiError).status === 404) return null;
      throw err;
    }
  },
  /** Apply as an LP (idempotent server-side). */
  apply: (payload: Record<string, unknown>) =>
    rawRequest("/lp/profile/", { method: "POST", auth: true, body: payload }),
  updateBankDetails: (payload: Record<string, unknown>) =>
    rawRequest("/lp/profile/bank-details/", { method: "PATCH", auth: true, body: payload }),
  updateCryptoDetails: (payload: Record<string, unknown>) =>
    rawRequest("/lp/profile/crypto-details/", { method: "PATCH", auth: true, body: payload }),
  /** The caller's LP ledger. */
  transactions: () => rawRequest("/lp/transactions/", { auth: true }) as Promise<any[]>,
  /** Create a withdrawal request (a pending transaction). */
  requestWithdrawal: (payload: Record<string, unknown>) =>
    rawRequest("/lp/withdrawals/", { method: "POST", auth: true, body: payload }),
  /** Own documents + shared templates. */
  documents: () => rawRequest("/lp/documents/", { auth: true }) as Promise<any[]>,
  uploadDocument: (file: File, documentType: string, documentName: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("document_type", documentType);
    form.append("document_name", documentName);
    return rawUpload("/lp/documents/", form);
  },
  deleteDocument: (docId: string) =>
    rawRequest(`/lp/documents/${docId}/`, { method: "DELETE", auth: true }),
  /** Owner/template file blob (the frontend triggers a browser download). */
  async downloadDocument(docId: string): Promise<Blob> {
    const res = await fetch(`${API_BASE_URL}/lp/documents/${docId}/download/`, {
      headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
    });
    if (!res.ok) throw buildError(`Document download failed (${res.status})`, res.status);
    return res.blob();
  },
  /** Persist business info → KYB under_review. */
  submitKYB: (payload: Record<string, unknown>) =>
    rawRequest("/lp/kyb/submit/", { method: "POST", auth: true, body: payload }),
  uploadKYBDocument: (file: File, documentType: string, documentName: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("document_type", documentType);
    form.append("document_name", documentName);
    return rawUpload("/lp/kyb/documents/", form);
  },
  /**
   * Sumsub WebSDK access token for KYB. When the provider is unconfigured (keys
   * deferred), the backend returns 503 + a machine code — we normalise that into
   * `{ configured: false, code }` so the UI keeps the form/dev path, never throws.
   */
  kybAccessToken: async (): Promise<LpKybAccessToken> => {
    try {
      return (await rawRequest("/lp/kyb/access-token/", {
        method: "POST",
        auth: true,
      })) as LpKybAccessToken;
    } catch (err) {
      const data = ((err as ApiError).data ?? {}) as { configured?: boolean; code?: string };
      return { configured: false, code: data.code || "kyb_provider_unconfigured" };
    }
  },

  /** Public: the exit fees the server charges (LP discount + fee, secondary resale fee). */
  exitTerms: () => publicGet("/lp/exit-terms/") as Promise<ExitTerms>,
  // --- LP secondary market (Phase 6 Wave 2) — on-chain settlement server-side. --- //
  /** Both arrays the market hook needs: `my_listings` (always) + `listings` (approved LPs only). */
  market: () =>
    rawRequest("/lp/market/", { auth: true }) as Promise<{
      my_listings: any[];
      listings: any[];
      // Decision 6: how the platform prices an exit request.
      exit_terms?: { discount_percent: number; fee_percent: number; ttl_minutes: number };
    }>,
  /** List your UNLOCKED tokens for sale (server escrow-locks them + computes fees). */
  listAsset: (payload: Record<string, unknown>) =>
    rawRequest("/lp/market/", { method: "POST", auth: true, body: payload }),
  /** Seller-scoped cancel → unlock the escrow. */
  cancelListing: (listingId: string) =>
    rawRequest(`/lp/market/${listingId}/cancel/`, { method: "POST", auth: true }),
  /** Approved-LP purchase → on-chain transfer + balance settlement (returns the real tx). */
  purchaseListing: (listingId: string) =>
    rawRequest(`/lp/market/${listingId}/purchase/`, { method: "POST", auth: true }) as Promise<{
      completed: boolean;
      already?: boolean;
      tx_hash?: string;
      explorer_tx?: string;
    }>,
  /** The caller's LP holdings. */
  holdings: () => rawRequest("/lp/holdings/", { auth: true }) as Promise<any[]>,
  /** Update a holding's status (resale lifecycle). */
  updateHolding: (holdingId: string, payload: Record<string, unknown>) =>
    rawRequest(`/lp/holdings/${holdingId}/`, { method: "PATCH", auth: true, body: payload }),
};

// --------------------------------------------------------------------------- //
// Property Owner API (Phase 7 Wave A) — authenticated. OWNER_SURFACE.md.
// Owner ENTITY verification (business KYB) only — mirrors lpApi's KYB subset. KYB
// approval is automatic via the signed Sumsub webhook (owner business level); the
// WebSDK access-token degrades to 503 (then the form/dev path) when keys are
// deferred. Property submission / earnings are later waves and NOT touched here.
// --------------------------------------------------------------------------- //
export interface OwnerKybAccessToken {
  configured: boolean;
  token?: string;
  code?: string;
}

/** One of the owner's own properties with its real figures (GET /owner/assets/). */
export interface OwnerAsset {
  slug: string;
  name: string;
  name_ar: string;
  location: string;
  location_ar: string;
  image: string;
  model: string;
  status: string;
  is_published: boolean;
  token_price: number;
  total_value: number;
  token_supply: number;
  units_sold: number;
  units_available: number;
  funded_pct: number;
  raised: number;
  investors: number;
  last_sale_at: string | null;
  distributions_paid: number;
  distributions_count: number;
  last_distribution_date: string | null;
}

export interface OwnerAssetDetail extends OwnerAsset {
  prices: { date: string; previous_price: number; price: number; label: string }[];
  distributions: { pay_date: string | null; amount: number; period: string }[];
  investors_list: { investor: string; units: number; value: number }[];
  documents: { title: string; title_ar: string; type: string }[];
}

export const ownerApi = {
  /** My Assets: the caller's own properties with their figures. */
  assets: () => rawRequest("/owner/assets/", { auth: true }) as Promise<OwnerAsset[]>,
  /** One of the caller's own properties in detail (404 for anyone else's). */
  asset: (slug: string) =>
    rawRequest(`/owner/assets/${encodeURIComponent(slug)}/`, { auth: true }) as Promise<OwnerAssetDetail>,
  /** The caller's owner profile, or null when none exists yet (404). */
  profile: async (): Promise<any | null> => {
    try {
      return await rawRequest("/owner/profile/", { auth: true });
    } catch (err) {
      if ((err as ApiError).status === 404) return null;
      throw err;
    }
  },
  /** Apply as a property owner (idempotent server-side). */
  apply: (payload: Record<string, unknown>) =>
    rawRequest("/owner/profile/", { method: "POST", auth: true, body: payload }),
  /** Persist business info → owner KYB under_review. */
  submitKYB: (payload: Record<string, unknown>) =>
    rawRequest("/owner/kyb/submit/", { method: "POST", auth: true, body: payload }),
  /**
   * Sumsub WebSDK access token for owner KYB. When the provider is unconfigured
   * (keys deferred), the backend returns 503 + a machine code — we normalise that
   * into `{ configured: false, code }` so the UI keeps the form/dev path, never throws.
   */
  kybAccessToken: async (): Promise<OwnerKybAccessToken> => {
    try {
      return (await rawRequest("/owner/kyb/access-token/", {
        method: "POST",
        auth: true,
      })) as OwnerKybAccessToken;
    } catch (err) {
      const data = ((err as ApiError).data ?? {}) as { configured?: boolean; code?: string };
      return { configured: false, code: data.code || "kyb_provider_unconfigured" };
    }
  },
  /** The caller's own entity-KYB documents (self-scoped). */
  kybDocuments: () =>
    rawRequest("/owner/kyb/documents/", { auth: true }) as Promise<KybDocumentRow[]>,
  /** Upload an entity-KYB document (multipart). Gated on "applied first", not Sumsub. */
  uploadKYBDocument: (file: File, documentType: string, documentName: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("document_type", documentType);
    form.append("document_name", documentName);
    return rawUpload("/owner/kyb/documents/", form) as Promise<KybDocumentRow>;
  },
  /** Download one of the caller's OWN entity-KYB documents (self-scoped blob save). */
  downloadKYBDocument: (docId: string, filename?: string) =>
    downloadKybDocumentBlob(`/owner/kyb/documents/${docId}/download/`, filename),

  // --- Property submission intake (Phase 7 Wave B) — gated to approved owners. --- //
  /** The caller's property submissions (drafts + submitted). */
  submissions: () => rawRequest("/owner/submissions/", { auth: true }) as Promise<any[]>,
  /** One of the caller's submissions (owner-scoped; 404 otherwise). */
  submission: (id: string) =>
    rawRequest(`/owner/submissions/${id}/`, { auth: true }),
  /** Create a new DRAFT submission. */
  createSubmission: (payload: Record<string, unknown>) =>
    rawRequest("/owner/submissions/", { method: "POST", auth: true, body: payload }),
  /** Edit a draft submission's content (draft only, server-enforced). */
  updateSubmission: (id: string, payload: Record<string, unknown>) =>
    rawRequest(`/owner/submissions/${id}/`, { method: "PATCH", auth: true, body: payload }),
  /** Transition a draft → submitted (server validates required documents). */
  submitSubmission: (id: string) =>
    rawRequest(`/owner/submissions/${id}/submit/`, { method: "POST", auth: true }),
  /** A submission's documents. */
  submissionDocuments: (id: string) =>
    rawRequest(`/owner/submissions/${id}/documents/`, { auth: true }) as Promise<any[]>,
  /** Upload a document to a draft submission (multipart). */
  uploadSubmissionDocument: (id: string, file: File, documentType: string, documentName: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("document_type", documentType);
    form.append("document_name", documentName);
    return rawUpload(`/owner/submissions/${id}/documents/`, form);
  },
  /** Delete a document from a draft submission. */
  deleteSubmissionDocument: (id: string, docId: string) =>
    rawRequest(`/owner/submissions/${id}/documents/${docId}/`, { method: "DELETE", auth: true }),

  // --- Owner analytics (Phase 7 Wave D + OwnerReports realness) — all period-aware. --- //
  /** The caller's primary-sale earnings per owned property + totals. `period` narrows by date. */
  earnings: (period?: OwnerPeriod) =>
    rawRequest(`/owner/earnings/${_periodQ(period)}`, { auth: true }) as Promise<{
      total_net_proceeds: number;
      total_units_sold: number;
      total_investors: number;
      properties: Array<{
        property_id: string;
        property_name: string;
        property_name_ar?: string;
        is_published: boolean;
        token_supply: number;
        units_sold: number;
        investors: number;
        gross_proceeds: number;
        fees: number;
        net_proceeds: number;
      }>;
    }>,
  /** This owner's properties' rental-yield distribution history + totals (real, owner-scoped). */
  distributions: (period?: OwnerPeriod) =>
    rawRequest(`/owner/distributions/${_periodQ(period)}`, { auth: true }) as Promise<{
      total_distributed: number;
      distribution_count: number;
      properties: Array<{
        property_id: string;
        property_name: string;
        property_name_ar?: string;
        total_distributed: number;
        distribution_count: number;
        last_pay_date: string | null;
        distributions: Array<{
          period_label: string | null;
          dist_type: string | null;
          pay_date: string;
          amount: number;
        }>;
      }>;
    }>,
  /** The distinct investor base across this owner's properties (PII masked, owner-scoped). */
  investors: (period?: OwnerPeriod) =>
    rawRequest(`/owner/investors/${_periodQ(period)}`, { auth: true }) as Promise<{
      total_investors: number;
      total_units: number;
      total_value: number;
      investors: Array<{
        label: string;
        units: number;
        value: number;
        properties: string[];
        property_count: number;
      }>;
      by_property: Array<{
        property_id: string;
        property_name: string;
        property_name_ar?: string;
        investors: number;
        units: number;
        value: number;
      }>;
    }>,
};

export type OwnerPeriod = "month" | "quarter" | "year" | "all";
/** Build a `?period=` query string; omitted/"all" → no param (server defaults to all-time). */
function _periodQ(period?: OwnerPeriod): string {
  return period && period !== "all" ? `?period=${period}` : "";
}

// --------------------------------------------------------------------------- //
// Owner-documents — a self-scoped personal document VAULT, repointed off Supabase
// onto Django. Mirrors the lpApi document pattern verbatim: list / multipart upload
// (rawUpload) / delete / owner-only blob download (FileResponse, not a signed URL).
// Server-side type+size validation lives on the backend. NO Property FK; the
// PropertyDetail data-room is a separate deferred surface. OWNER_DOCUMENTS.md.
// --------------------------------------------------------------------------- //

export interface OwnerDocumentRow {
  id: string;
  user_id: string;
  document_name: string;
  document_type: string;
  file_path: string | null;
  file_size: number | null;
  file_type: string | null;
  description: string | null;
  property_name: string | null;
  status: string;
  uploaded_at: string;
  created_at: string;
}

export const ownerDocumentsApi = {
  /** The caller's own documents (self-scoped, newest first). */
  list: () => rawRequest("/owner-documents/", { auth: true }) as Promise<OwnerDocumentRow[]>,
  /** Upload a document (multipart). The server validates type + size. */
  upload: (
    file: File,
    documentType: string,
    opts?: { documentName?: string; propertyName?: string; description?: string },
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("document_type", documentType);
    form.append("document_name", opts?.documentName || file.name);
    if (opts?.propertyName) form.append("property_name", opts.propertyName);
    if (opts?.description) form.append("description", opts.description);
    return rawUpload("/owner-documents/", form) as Promise<OwnerDocumentRow>;
  },
  /** Delete one of the caller's own documents (removes row + file). */
  delete: (docId: string) =>
    rawRequest(`/owner-documents/${docId}/`, { method: "DELETE", auth: true }),
  /** Owner-only file blob (the frontend opens or downloads it). */
  async download(docId: string): Promise<Blob> {
    const res = await fetch(`${API_BASE_URL}/owner-documents/${docId}/download/`, {
      headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
    });
    if (!res.ok) throw buildError(`Document download failed (${res.status})`, res.status);
    return res.blob();
  },
};

// --------------------------------------------------------------------------- //
// Developer ENTITY verification (business KYB) only — Phase 8 Wave A. Mirrors
// ownerApi's KYB subset exactly. KYB approval is automatic via the signed Sumsub
// webhook (developer business level); the WebSDK access-token degrades to 503 (then
// the form/dev path) when keys are deferred. Property submission / earnings are later
// waves that REUSE the owner surfaces and are NOT touched here. (NOTE: unrelated to
// the /developers API hub — that is for software developers, not the property role.)
// --------------------------------------------------------------------------- //
export interface DeveloperKybAccessToken {
  configured: boolean;
  token?: string;
  code?: string;
}

export const developerApi = {
  /** The caller's developer profile, or null when none exists yet (404). */
  profile: async (): Promise<any | null> => {
    try {
      return await rawRequest("/developer/profile/", { auth: true });
    } catch (err) {
      if ((err as ApiError).status === 404) return null;
      throw err;
    }
  },
  /** Apply as a property developer (idempotent server-side). */
  apply: (payload: Record<string, unknown>) =>
    rawRequest("/developer/profile/", { method: "POST", auth: true, body: payload }),
  /** Persist business info → developer KYB under_review. */
  submitKYB: (payload: Record<string, unknown>) =>
    rawRequest("/developer/kyb/submit/", { method: "POST", auth: true, body: payload }),
  /**
   * Sumsub WebSDK access token for developer KYB. When the provider is unconfigured
   * (keys deferred), the backend returns 503 + a machine code — we normalise that into
   * `{ configured: false, code }` so the UI keeps the form/dev path, never throws.
   */
  kybAccessToken: async (): Promise<DeveloperKybAccessToken> => {
    try {
      return (await rawRequest("/developer/kyb/access-token/", {
        method: "POST",
        auth: true,
      })) as DeveloperKybAccessToken;
    } catch (err) {
      const data = ((err as ApiError).data ?? {}) as { configured?: boolean; code?: string };
      return { configured: false, code: data.code || "kyb_provider_unconfigured" };
    }
  },
  /** The caller's own entity-KYB documents (self-scoped). */
  kybDocuments: () =>
    rawRequest("/developer/kyb/documents/", { auth: true }) as Promise<KybDocumentRow[]>,
  /** Upload an entity-KYB document (multipart). Gated on "applied first", not Sumsub. */
  uploadKYBDocument: (file: File, documentType: string, documentName: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("document_type", documentType);
    form.append("document_name", documentName);
    return rawUpload("/developer/kyb/documents/", form) as Promise<KybDocumentRow>;
  },
  /** Download one of the caller's OWN entity-KYB documents (self-scoped blob save). */
  downloadKYBDocument: (docId: string, filename?: string) =>
    downloadKybDocumentBlob(`/developer/kyb/documents/${docId}/download/`, filename),
};

// --------------------------------------------------------------------------- //
// Investor distributions API (Phase 9) — authenticated, READ-ONLY. SPEC §3.
// Backs Distributions.tsx (rental/appreciation cash yield paid to token holders).
// Declaring a distribution is an admin-only action (Django admin), never a client
// write — so this exposes only the self-scoped read. DISTRIBUTIONS_SURFACE.md.
// --------------------------------------------------------------------------- //
export interface DistributionRow {
  id: string;
  propertyId: string;
  property: string;    // Arabic name
  propertyEn: string;  // English name
  amount: number;
  type: string;        // cadence: "monthly" | "quarterly" | …
  period: string;      // e.g. "Q4 2024"
  date: string;        // pay date (ISO)
  status: string;      // "paid" in v1
  yield: number;       // annual % (from the property)
}
export interface DistributionByProperty {
  id: string;          // property slug
  name: string;        // Arabic name
  nameEn: string;      // English name
  totalDistributed: number;
  annualYield: number;
  type: string;        // cadence
  nextPayment: string | null;
  status: string;      // "active"
  series: number[];    // real monthly payout totals (USD), chronological — sparkline
}
export interface DistributionsResponse {
  stats: {
    totalReceived: number;
    pendingAmount: number;
    nextPaymentDate: string | null;
    yearToDate: number;
    averageMonthly: number;
    propertiesDistributing: number;
    vsLastYear: number | null;  // real YoY % change; null when no prior-year data
  };
  distributions: DistributionRow[];
  by_property: DistributionByProperty[];
}

export const distributionsApi = {
  /** The caller's own distribution payouts: summary + history rows + per-property rollup. */
  list: () =>
    rawRequest("/distributions/", { auth: true }) as Promise<DistributionsResponse>,
};

// --------------------------------------------------------------------------- //
// Installments API (Wave A) — authenticated, self-scoped. Backs the investor
// Installments.tsx page: the caller's own installment PLANS + their cent-exact
// schedules. READ-ONLY this wave — there is NO "pay installment" endpoint yet
// (the down-payment charge + full-mint-then-lock + per-installment payments are
// later waves). INSTALLMENTS_SURFACE.md.
// --------------------------------------------------------------------------- //
export interface InstallmentSchedulePayment {
  sequence: number;                 // 0 = synthesized down-payment display row; 1..N = installments
  type: "down_payment" | "installment";
  date: string;                     // ISO date
  amount: number;
  // The installment row id (absent on the synthesized down-payment row) — for its receipt.
  id?: string;
  // Off-plan §4: installment fee on the row (0 on older plans) and what is charged (amount + fee).
  fee?: number;
  charge?: number;
  status: "pending" | "paid" | "missed";
}

export interface InstallmentPlanRow {
  id: string;
  propertyId: string;               // Property.slug (links to /property/:slug)
  property: string;                 // AR name
  propertyEn: string;               // EN name
  image?: string | null;            // the property's main image (null if none)
  status: "draft" | "active" | "completed" | "defaulted";
  totalAmount: number;
  downPayment: number;
  downPaymentPercent: number;
  installmentAmount: number;
  totalInstallments: number;
  paidInstallments: number;
  remainingInstallments: number;
  frequency: "monthly" | "quarterly";
  durationMonths: number;
  nextDueDate: string | null;
  progress: number;                 // released/paid % (down-payment once confirmed; + installments in Wave C)
  downPaid: boolean;                // the down-payment has confirmed (plan active)
  // Real on-chain token split (full-mint-then-lock). null until the down-payment mints.
  // After a DEFAULT (Wave D), tokenAmount/releasedTokens reflect the KEPT (paid) position.
  tokenAmount: number | null;
  releasedTokens: number | null;
  lockedTokens: number | null;
  forfeitedTokens: number;          // unpaid tokens forfeited on default (0 otherwise)
  defaultedAt: string | null;       // ISO when the plan defaulted (null otherwise)
  payments: InstallmentSchedulePayment[];
  // Off-plan §4 (absent on older API responses): next charge incl. its fee, overdue rows
  // (no penalty — debited from the wallet once it holds enough), the term and fee rate.
  nextPaymentAmount?: number;
  overdueInstallments?: number;
  termMonths?: number | null;
  unitPrice?: number | null;
  feeRate?: number;
  installmentFee?: number;
  // Off-plan §6: the active plan as a sellable position (null when not active).
  position?: PlanPosition | null;
}

/** An active plan valued at today's unit price, measured from the holder's own entry price. */
export interface PlanPosition {
  currentPrice: number;
  units: number;
  value: number;               // units × today's price
  remainingPrincipal: number;  // installments not paid yet (principal)
  paidPrincipal: number;
  equity: number;              // what a buyer would pay today: value − remaining (≥ 0)
  entryPrice: number;
  cost: number;
  gain: number;
  acquiredAt: string | null;
  feePercent: number;          // resale fee, paid by the buyer on top
  // Why it can't be listed now: not_active | not_minted | fully_paid | below_remaining.
  blocked: string | null;
  listingId: string | null;
  listingPrice: number | null;
  listingCash: number | null;
  // Part sales / transfers: units not already offered, installments past due (a part sale
  // waits for them), and whether the open listing is a part listing (and of how many units).
  freeUnits?: number;
  overdueInstallments?: number;
  listingIsPart?: boolean;
  listingUnits?: number | null;
}

/** One installment still to pay on a plan someone takes over (or keeps). */
export interface PlanScheduleRow {
  sequence: number;
  due_date: string;
  amount: number;
  fee: number;
  charge: number;
  overdue: boolean;
}

/** GET /installments/plans/{id}/part/ — selling or transferring `units` of a plan. */
export interface PlanPartPreview {
  units: number;
  planUnits: number;
  freeUnits: number;
  keptUnits: number;
  taker: { total: number; paid: number; remaining: number; schedule: PlanScheduleRow[] };
  keeper: { total: number; remaining: number; schedule: PlanScheduleRow[] };
  market: { pricePerUnit: number; value: number; cash: number; feePercent: number; buyerFee: number; buyerTotal: number };
  lp: { pricePerUnit: number; discountPercent: number; cash: number; feePercent: number; fee: number; net: number };
  transfer: { valuePerUnit: number };
}

/** GET /secondary-market/{id}/plan-part/?units=N — a buyer's figures for N units of a part listing. */
export interface PlanPartQuote {
  listing_id: string;
  units: number;
  units_offered: number;
  price_per_unit: number;
  position_value: number;
  paid_principal: number;
  assumed_principal: number;
  cash: number;
  fee_percent: number;
  fee: number;
  buyer_total: number;
  remaining_charge: number;
  frequency: string;
  schedule: PlanScheduleRow[];
}

export interface InstallmentsResponse {
  stats: {
    totalCommitment: number;
    totalPaid: number;
    remainingAmount: number;
    nextPaymentAmount: number;
    nextPaymentDate: string | null;
    activePlans: number;
    completedPlans: number;
  };
  plans: InstallmentPlanRow[];
}

/** Wave C: the gated charge for the NEXT due installment (Stripe client_secret OR NOW address). */
export interface PayNextStripeResult {
  provider: "stripe";
  client_secret: string;
  publishable_key: string;
  payment_id: string;
  installment_payment_id: string;
  sequence: number;
  amount: string;
}
export interface PayNextNowResult {
  provider: "nowpayments";
  /** NOW-hosted invoice link the buyer completes on NOW's page (address/QR + status live there). */
  invoice_url: string;
  invoice_id: string;
  installment_payment_id: string;
  sequence: number;
  amount: string;
}
export type PayNextResult = PayNextStripeResult | PayNextNowResult;

/** One installment row in a live preview (enriched with the running cumulative/ownership). */
export interface InstallmentPreviewRow {
  sequence: number;
  dueDate: string;                  // ISO date
  amount: number;
  cumulative: number;               // down-payment + installments paid through this row
  balance: number;                  // total − cumulative
  ownershipPercent: number;         // cumulative / total × 100
  fee?: number;                     // off-plan §4: installment fee on this row
  charge?: number;                  // amount + fee — what the investor pays for the row
}

/**
 * A live, cent-exact plan preview from the engine (POST /installments/preview/) — the SINGLE
 * source of truth every property-page calculator renders from, so they all agree. Priced on
 * the per-investor position (units × unitPrice), never the full property value; `fee` is the
 * real buyer-borne fee and `amountDueNow` (down + fee) is exactly what checkout charges.
 */
export interface InstallmentPreview {
  property: string;                 // slug
  units: number;
  unitPrice: number;
  total: number;                    // position value = units × unitPrice
  fee: number;                      // buyer-borne platform + management fee
  downPayment: number;
  downPaymentPercent: number;
  installmentAmount: number;        // headline per-installment (final row may differ by a cent)
  numberOfInstallments: number;
  durationMonths: number;
  frequency: "monthly" | "quarterly";
  amountDueNow: number;             // downPayment + fee (the installment charge at checkout)
  rows: InstallmentPreviewRow[];
  feeRate?: number;                 // off-plan §4: installment fee % (fee = on the down payment)
  installmentFee?: number;          // fee on a regular installment
  termMonths?: number;              // the term (down payment + numberOfInstallments monthly)
}

export interface InstallmentPreviewParams {
  property: string;                 // Property.slug
  units: number;
  down_payment_percent: number;
  n_installments: number;
  frequency: "monthly" | "quarterly";
  /** Off-plan §4: the term in months (down payment + term-1 monthly installments). */
  term_months?: number;
}

export const installmentsApi = {
  /**
   * Live plan preview — PUBLIC, writes nothing. Delegates to the same engine
   * (compute_schedule + fee_amount_for) that checkout persists, so what the calculators
   * show equals what is later charged. Backs InstallmentCalculator, DynamicInstallmentPlanner,
   * InstallmentScheduleSection + PostConstructionPaymentPlan (one identical plan across all).
   */
  preview: (params: InstallmentPreviewParams) =>
    rawRequest("/installments/preview/", {
      method: "POST",
      body: params,
    }) as Promise<InstallmentPreview>,
  /** The same preview as a branded PDF, saved to the device (PUBLIC, writes nothing). */
  async downloadPreviewPdf(params: InstallmentPreviewParams, filename: string): Promise<void> {
    const res = await fetch(`${API_BASE_URL}${withDocLang("/installments/preview/pdf/")}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) {
      throw buildError(`Plan PDF failed (${res.status})`, res.status);
    }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  },
  /** The caller's own installment plans + schedules. */
  plans: () =>
    rawRequest("/installments/plans/", { auth: true }) as Promise<InstallmentsResponse>,
  /** Selling / transferring `units` of a plan: both plans and the money, before doing it. */
  partPreview: (planId: string, units: number, price?: number) =>
    rawRequest(
      `/installments/plans/${planId}/part/?units=${units}${price ? `&price=${price}` : ""}`,
      { auth: true },
    ) as Promise<PlanPartPreview>,
  /**
   * Wave C: start a GATED charge for the plan's NEXT due installment. Card returns a Stripe
   * client_secret (confirmed in-browser); crypto returns a real NOW deposit address. On the
   * confirmed webhook/IPN the server progressively releases locked→released tokens + credits
   * the owner/broker on that installment — there is NO new mint.
   */
  payNext: (
    planId: string,
    provider: "stripe" | "nowpayments" | "balance",
    payCurrency?: string,
    savedCardId?: string | null,
  ) =>
    rawRequest(`/installments/plans/${planId}/pay-next/`, {
      method: "POST",
      auth: true,
      body: {
        provider,
        ...(payCurrency ? { pay_currency: payCurrency } : {}),
        ...(savedCardId ? { saved_card_id: savedCardId } : {}),
      },
    }) as Promise<PayNextResult>,
  /**
   * Early payoff: start ONE gated charge for ALL remaining installments of the plan. Same
   * Stripe/NOW shape as payNext (`amount` is the summed remainder). On the confirmed
   * webhook/IPN the server settles every remaining row → full unlock + completes the plan;
   * there is NO new mint.
   */
  payoff: (
    planId: string,
    provider: "stripe" | "nowpayments" | "balance",
    payCurrency?: string,
    savedCardId?: string | null,
  ) =>
    rawRequest(`/installments/plans/${planId}/pay-off/`, {
      method: "POST",
      auth: true,
      body: {
        provider,
        ...(payCurrency ? { pay_currency: payCurrency } : {}),
        ...(savedCardId ? { saved_card_id: savedCardId } : {}),
      },
    }) as Promise<PayNextResult>,
};

// --------------------------------------------------------------------------- //
// In-app notifications API (Phase 10) — authenticated, self-scoped. Backs the bell
// + the Notifications page. The backend stores type + params + action_url (NO display
// strings); the frontend renders EN/AR copy from its i18n layer keyed by `type`.
// Emitted server-side at event points; no client create. NOTIFICATIONS_SURFACE.md.
// --------------------------------------------------------------------------- //
export interface ApiNotification {
  id: string;
  type: string;                       // event type (kyc_approved, distribution_credited, …)
  params: Record<string, unknown>;    // interpolation values for the copy
  action_url: string;
  read: boolean;
  created_at: string;
}

export const notificationsApi = {
  /** The caller's notifications (own, not deleted, newest first). */
  list: () => rawRequest("/notifications/", { auth: true }) as Promise<ApiNotification[]>,
  /** The caller's unread count (drives the bell badge). */
  unreadCount: () =>
    rawRequest("/notifications/unread-count/", { auth: true }) as Promise<{ unread: number }>,
  /** Mark one notification read. */
  markRead: (id: string) =>
    rawRequest(`/notifications/${id}/read/`, { method: "POST", auth: true }) as Promise<ApiNotification>,
  /** Mark all the caller's unread notifications read. */
  markAllRead: () =>
    rawRequest("/notifications/mark-all-read/", { method: "POST", auth: true }) as Promise<{ updated: number }>,
  /** Soft-delete one notification (hidden from the list). */
  delete: (id: string) =>
    rawRequest(`/notifications/${id}/delete/`, { method: "POST", auth: true }),
  /** The caller's per-type notification preferences (the 7 settings toggles). */
  preferences: () =>
    rawRequest("/notifications/preferences/", { auth: true }) as Promise<NotificationPreferences>,
  /** Update one or more per-type toggles (partial). Returns the full saved prefs. */
  updatePreferences: (patch: Partial<NotificationPreferences>) =>
    rawRequest("/notifications/preferences/", { method: "PATCH", auth: true, body: patch }) as Promise<NotificationPreferences>,
};

// Inbox — messages from the platform team (apps/notifications/inbox.py).
export interface InboxMessage {
  id: string;
  subject: string;
  created_at: string;
  read: boolean;
  preview: string;
  body?: string;
}

export const inboxApi = {
  list: () =>
    rawRequest("/notifications/messages/", { auth: true }) as Promise<{ messages: InboxMessage[]; unread: number }>,
  /** One message (opening it marks it read). */
  get: (id: string) => rawRequest(`/notifications/messages/${id}/`, { auth: true }) as Promise<InboxMessage>,
  readAll: () => rawRequest("/notifications/messages/read-all/", { method: "POST", auth: true }),
};

// The 7 per-type toggles the Notifications settings column persists (in-app only).
// Channel (email/SMS) + digest toggles are NOT here — no mailer/SMS/scheduler exists.
export interface NotificationPreferences {
  distributions: boolean;
  installments: boolean;
  newProperties: boolean;
  reports: boolean;
  priceAlerts: boolean;
  marketUpdates: boolean;
  security: boolean;
  /** Email copies of notifications (account-security emails are always sent). */
  emailEnabled: boolean;
}

// --------------------------------------------------------------------------- //
// Strategic Partner API (Phase 11 Wave A) — partner ENTITY verification (business KYB)
// + the partner's own public-directory details + the PUBLIC partners directory.
// Mirrors developerApi for the KYB half: apply → submit business info → request a
// Sumsub WebSDK token (partner business level); approval is driven by the signed webhook
// on the backend. The partner is a SERVICE VENDOR (NON-EARNING) — NO money endpoints.
//
// TWO INDEPENDENT states the partner sees: `status`/`kyb_status` (verification) and
// `directory_status` (whether they appear in the public directory — a separate admin
// approve/reject step). PARTNERS_SURFACE.md.
// --------------------------------------------------------------------------- //
export interface PartnerKybAccessToken {
  configured: boolean;
  token?: string;
  code?: string;
}

// Wave B — assignment / deliverable work portal (StrategicPartners.tsx). Shaped to the
// AssignedAsset/Deliverable mock so the page maps 1:1; `type`/`location` are localized on
// the frontend from `service_type` + the bilingual fields. NON-EARNING — no money fields.
export interface ApiDeliverable {
  id: string;
  name: string;        // Arabic (falls back to English)
  nameEn: string;
  status: "pending" | "submitted" | "approved" | "revision";
  dueDate: string | null;
  has_document: boolean;
  document_id: string | null;  // latest uploaded doc (null until uploaded) → Download
  document_name: string;       // its original filename (for the saved download)
}
export interface ApiAssignment {
  id: string;
  name: string;        // Arabic property name
  nameEn: string;      // English property name
  service_type: "valuation" | "property-management" | "insurance";
  location: string;    // English
  location_ar: string; // Arabic
  assignedDate: string;
  dueDate: string | null;
  status: "pending" | "in-progress" | "submitted" | "approved" | "revision";
  progress: number;
  notes: string;
  review_notes: string;
  deliverables: ApiDeliverable[];
}
export interface ApiAssignmentEvent {
  id: string;
  event_type: "assigned" | "uploaded" | "submitted" | "approved" | "revision_requested" | "completed";
  property: string;     // English
  property_ar: string;  // Arabic
  deliverable: string;
  created_at: string;
}
export interface AssignmentsResponse {
  assignments: ApiAssignment[];
  activity: ApiAssignmentEvent[];
}

/** A public-directory row (Partners.tsx shape). Only directory-approved partners. */
export interface PublicPartner {
  id: string;
  name: string | null;
  nameAr: string | null;
  category: string | null;
  description: string | null;
  descriptionAr: string | null;
  logo_url: string | null;
  country: string | null;
  countryAr: string | null;
  website: string | null;
  verified: boolean;
}

export const partnerApi = {
  /** The caller's partner profile, or null when none exists yet (404). */
  profile: async (): Promise<any | null> => {
    try {
      return await rawRequest("/partner/profile/", { auth: true });
    } catch (err) {
      if ((err as ApiError).status === 404) return null;
      throw err;
    }
  },
  /** Apply as a partner (idempotent server-side); may carry directory fields. */
  apply: (payload: Record<string, unknown>) =>
    rawRequest("/partner/profile/", { method: "POST", auth: true, body: payload }),
  /** Update the partner's own public-directory fields (no status change). */
  updateDirectory: (payload: Record<string, unknown>) =>
    rawRequest("/partner/profile/", { method: "POST", auth: true, body: payload }),
  /** Persist business info → partner KYB under_review. */
  submitKYB: (payload: Record<string, unknown>) =>
    rawRequest("/partner/kyb/submit/", { method: "POST", auth: true, body: payload }),
  /**
   * Sumsub WebSDK access token for partner KYB. When the provider is unconfigured
   * (keys deferred), the backend returns 503 + a machine code — we normalise that into
   * `{ configured: false, code }` so the UI keeps the form/dev path, never throws.
   */
  kybAccessToken: async (): Promise<PartnerKybAccessToken> => {
    try {
      return (await rawRequest("/partner/kyb/access-token/", {
        method: "POST",
        auth: true,
      })) as PartnerKybAccessToken;
    } catch (err) {
      const data = ((err as ApiError).data ?? {}) as { configured?: boolean; code?: string };
      return { configured: false, code: data.code || "kyb_provider_unconfigured" };
    }
  },
  /** The caller's own entity-KYB documents (self-scoped). SEPARATE from deliverables. */
  kybDocuments: () =>
    rawRequest("/partner/kyb/documents/", { auth: true }) as Promise<KybDocumentRow[]>,
  /** Upload an entity-KYB document (multipart). Gated on "applied first", not Sumsub. */
  uploadKYBDocument: (file: File, documentType: string, documentName: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("document_type", documentType);
    form.append("document_name", documentName);
    return rawUpload("/partner/kyb/documents/", form) as Promise<KybDocumentRow>;
  },
  /** Download one of the caller's OWN entity-KYB documents (self-scoped blob save). */
  downloadKYBDocument: (docId: string, filename?: string) =>
    downloadKybDocumentBlob(`/partner/kyb/documents/${docId}/download/`, filename),
  /** The PUBLIC partners directory (AllowAny) — only directory-approved partners. */
  directory: () =>
    rawRequest("/partners/directory/", {}) as Promise<PublicPartner[]>,

  // --- Wave B: the partner's own assignments / deliverable work portal. ----- //
  /** The caller-partner's assignments + the derived activity feed. */
  assignments: () =>
    rawRequest("/partner/assignments/", { auth: true }) as Promise<AssignmentsResponse>,
  /** One of the caller-partner's own assignments. */
  assignment: (id: string) =>
    rawRequest(`/partner/assignments/${id}/`, { auth: true }) as Promise<ApiAssignment>,
  /** Mark an assignment ready for review (→ submitted). */
  submitAssignment: (id: string) =>
    rawRequest(`/partner/assignments/${id}/submit/`, { method: "POST", auth: true }) as Promise<ApiAssignment>,
  /**
   * Upload a document for one deliverable (multipart). Returns the refreshed assignment
   * (updated status/progress). Uses fetch directly for the FormData body.
   */
  uploadDeliverable: async (deliverableId: string, file: File): Promise<ApiAssignment> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${API_BASE_URL}/partner/deliverables/${deliverableId}/upload/`, {
      method: "POST",
      headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
      body: form,
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw buildError((data as any)?.detail || `Upload failed (${res.status})`, res.status, data);
    }
    return (await res.json()) as ApiAssignment;
  },
  /**
   * Download one of the caller-partner's OWN deliverable documents (self-scoped blob;
   * cross-partner → 404). Mirrors the LP/Owner doc-vault FileResponse pattern: fetch the
   * blob with the auth header, then trigger a browser save with the original filename.
   */
  downloadDeliverableDocument: async (documentId: string, filename?: string): Promise<void> => {
    const res = await fetch(
      `${API_BASE_URL}/partner/deliverables/documents/${documentId}/download/`,
      { headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {} },
    );
    if (!res.ok) throw buildError(`Document download failed (${res.status})`, res.status);
    const blob = await res.blob();
    const cd = res.headers.get("Content-Disposition") || "";
    const name = /filename="?([^"]+)"?/.exec(cd)?.[1] || filename || "deliverable";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};

// --------------------------------------------------------------------------- //
// Broker API (Phase 12 Wave A) — BROKER_SURFACE.md. HYBRID verification: identity reuses
// the EXISTING investor KYC surface (/api/kyc/*); the broker-specific half is a
// professional LICENCE (admin-approved hinge). Plus referral attribution.
//
// THIS WAVE has NO money/commission endpoints — only verification + the referral code.
// --------------------------------------------------------------------------- //
export interface BrokerProfile {
  id: string;
  user_id: string;
  contact_name: string;
  email: string;
  phone: string | null;
  status: "pending" | "approved" | "rejected" | "suspended";
  applied_at: string;
  approved_at: string | null;
  rejected_at: string | null;
  license_number: string | null;
  license_authority: string | null;
  license_expiry: string | null;
  has_license_document: boolean;
  license_submitted_at: string | null;
  license_reviewed_at: string | null;
  review_notes: string | null;
  referral_code: string;
  referral_link: string; // relative `/ref/<code>`; the UI prepends the origin
  // Commission accumulators (Wave B; read-only, unwritten this wave).
  commission_rate: string;
  total_commission_earned: string;
  pending_commission: string;
  // Mirrored identity status from the shared UserKYC (NOT a broker field).
  kyc_status: "pending" | "submitted" | "approved" | "rejected";
  created_at: string;
  updated_at: string;
}

export interface ReferralResolveResult {
  valid: boolean;
  broker_name?: string;
}

// Wave B commission ledger (broker-scoped). Amounts are decimal strings.
export interface BrokerCommissionRow {
  id: string;
  referral: string;        // referred investor's display name
  investor_email: string;
  property: string;
  amount: string;          // the investor's purchase amount
  commission: string;      // the broker's commission
  rate: string | null;     // the rate STAMPED at conversion; null = legacy → UI "—"
  is_legacy: boolean;      // backfilled row reconstructed from a pre-existing tx
  status: "paid";          // credited to the broker's balance at settlement
  date: string;
}
export interface BrokerReferralRow {
  id: string;
  name: string;
  email: string;
  status: "invested" | "registered";
  property: string;
  amount: string;          // total invested by this referral
  commission: string;      // total commission this referral generated
  date: string;
}
export interface BrokerCommissions {
  stats: {
    total_referrals: number;
    converted_referrals: number;
    conversion_rate: number;
    total_commission: string;
    pending_commission: string;
    this_month_commission: string;
  };
  referrals: BrokerReferralRow[];
  commissions: BrokerCommissionRow[];
}

// Broker referrals made by hand (apps/broker/leads.py): invite a client, or bring a property
// with its owner's authorization (uploaded, or confirmed by the owner from an emailed link).
export interface BrokerLeadRow {
  id: string;
  kind: "client" | "property";
  status: string;
  name: string;
  email: string;
  phone: string;
  details: Record<string, string>;
  authorization: "none" | "requested" | "uploaded" | "confirmed";
  auth_confirmed_at: string | null;
  auth_requested_at: string | null;
  admin_note: string;
  property_slug: string | null;
  documents: { id: string; kind: "document" | "authorization"; name: string }[];
  created_at: string;
}

export const brokerLeadsApi = {
  list: () => rawRequest("/broker/leads/", { auth: true }) as Promise<BrokerLeadRow[]>,
  inviteClient: (body: { name: string; email: string; phone?: string; notes?: string }) =>
    rawRequest("/broker/leads/clients/", { method: "POST", auth: true, body }) as Promise<BrokerLeadRow>,
  referProperty: (form: FormData) => rawUpload("/broker/leads/properties/", form) as Promise<BrokerLeadRow>,
  uploadAuthorization: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return rawUpload(`/broker/leads/${id}/authorization/upload/`, form) as Promise<BrokerLeadRow>;
  },
  requestAuthorization: (id: string) =>
    rawRequest(`/broker/leads/${id}/authorization/request/`, { method: "POST", auth: true }) as Promise<BrokerLeadRow>,
  cancel: (id: string) => rawRequest(`/broker/leads/${id}/cancel/`, { method: "POST", auth: true }) as Promise<BrokerLeadRow>,
  downloadDocument: (id: string, docId: string, name: string) =>
    downloadKybDocumentBlob(`/broker/leads/${id}/documents/${docId}/download/`, name),
  /** PUBLIC — what the owner is asked to confirm (from the emailed link). */
  ownerRequest: (token: string) => publicGet(`/broker/authorize/${token}/`) as Promise<{
    property: string; location: string; property_type: string; owner_name: string;
    broker_name: string; broker_license: string; confirmed: boolean; confirmed_at: string | null;
  }>,
  ownerConfirm: (token: string, name: string) =>
    rawRequest(`/broker/authorize/${token}/`, { method: "POST", body: { name, confirm: true } }) as Promise<{ confirmed: boolean }>,
};

export const brokerApi = {
  /** The caller's broker profile, or null when none exists yet (404). */
  profile: async (): Promise<BrokerProfile | null> => {
    try {
      return (await rawRequest("/broker/profile/", { auth: true })) as BrokerProfile;
    } catch (err) {
      if ((err as ApiError).status === 404) return null;
      throw err;
    }
  },
  /** Apply as a broker (idempotent server-side). */
  apply: (payload: { contact_name: string; email: string; phone?: string }) =>
    rawRequest("/broker/profile/", { method: "POST", auth: true, body: payload }) as Promise<BrokerProfile>,
  /** Persist licence number/authority/expiry (status stays pending until admin approves). */
  submitLicense: (payload: { license_number: string; license_authority: string; license_expiry?: string | null }) =>
    rawRequest("/broker/license/submit/", { method: "POST", auth: true, body: payload }) as Promise<BrokerProfile>,
  /** Upload the licence document (multipart). Returns the refreshed profile. */
  uploadLicense: async (file: File): Promise<BrokerProfile> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${API_BASE_URL}/broker/license/upload/`, {
      method: "POST",
      headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
      body: form,
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw buildError((data as any)?.detail || `Upload failed (${res.status})`, res.status, data);
    }
    return (await res.json()) as BrokerProfile;
  },
  /** PUBLIC: validate a referral code at signup (no auth). */
  resolveReferral: (code: string) =>
    publicGet(`/broker/referral/resolve/?code=${encodeURIComponent(code)}`) as Promise<ReferralResolveResult>,
  /** The caller-broker's commission ledger + totals + referred-investor roster (Wave B). */
  commissions: () =>
    rawRequest("/broker/commissions/", { auth: true }) as Promise<BrokerCommissions>,
  /** Per-property broker stats overlay for Broker Listings (broker-scoped — only the
   *  caller-broker's own attributed conversions/investors/raised; leads null in Phase 1). */
  propertyStats: () =>
    rawRequest("/broker/property-stats/", { auth: true }) as Promise<BrokerPropertyStats>,
};

export interface BrokerPropertyStatRow {
  property_id: string;
  conversions: number;
  investors: number;
  raised: number;
  commission: string;
  leads: number | null; // Phase 2 — null today → UI shows "—"
}
export interface BrokerPropertyStats {
  broker_rate: string;  // the broker's own % — effective = property rate ?? this
  by_property: Record<string, BrokerPropertyStatRow>;
}

// --------------------------------------------------------------------------- //
// Reports-export API (Phase 13) — self-scoped CSV/PDF downloads of EXISTING data.
// The endpoints stream a FileResponse; we fetch it as a blob and trigger a browser
// download (filename comes from Content-Disposition). NB: the format param is `fmt`
// (not `format`, which DRF reserves for content negotiation).
// --------------------------------------------------------------------------- //
export interface ReceiptRow {
  kind: "ledger" | "payment";
  id: string;
  number: string;
  date: string;
  title: string;
  /** The same title in Arabic (for the Arabic site). */
  title_ar?: string;
  amount: number;
  direction: "credit" | "debit";
  method?: string;
}

export type ReportContext =
  | "wallet"
  | "portfolio"
  | "analytics"
  | "distributions"
  | "installments"
  | "owner-earnings"
  | "lp"
  | "broker-commissions";

export const reportsApi = {
  async download(path: string): Promise<void> {
    const res = await fetch(`${API_BASE_URL}${withDocLang(path)}`, {
      headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw buildError((data as any)?.detail || `Export failed (${res.status})`, res.status, data);
    }
    const blob = await res.blob();
    const cd = res.headers.get("Content-Disposition") || "";
    const filename = /filename="?([^"]+)"?/.exec(cd)?.[1] || "capimax-report";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  /** Every receipt the caller can download (wallet movements + card/crypto payments). */
  receipts: () => rawRequest("/reports/receipts/", { auth: true }) as Promise<ReceiptRow[]>,
  /** Download one receipt PDF. */
  receipt(kind: "ledger" | "payment" | "installment", id: string): Promise<void> {
    return reportsApi.download(`/reports/receipts/${kind}/${id}/`);
  },
  /** Export a report context as csv|pdf. `period`: month | quarter | year (this one, to
   * date); or a full `year`; or `start`/`end` dates (YYYY-MM-DD). Nothing → all time. */
  export(
    context: ReportContext,
    fmt: "csv" | "pdf",
    params?: { year?: number | string; period?: string; start?: string; end?: string },
  ): Promise<void> {
    const q = new URLSearchParams({ fmt });
    if (params?.year) q.set("year", String(params.year));
    if (params?.period) q.set("period", params.period);
    if (params?.start) q.set("start", params.start);
    if (params?.end) q.set("end", params.end);
    return reportsApi.download(`/reports/${context}/export/?${q.toString()}`);
  },
  /** One installment plan's schedule (PDF). */
  installmentPlan(planId: string): Promise<void> {
    return reportsApi.download(`/reports/installments/${planId}/pdf/`);
  },
  /** Informational annual distribution-income summary (PDF). NOT a tax document. */
  tax(year?: number | string): Promise<void> {
    const q = new URLSearchParams();
    if (year) q.set("year", String(year));
    return reportsApi.download(`/reports/distributions/tax/?${q.toString()}`);
  },
};

export { API_BASE_URL };

// --------------------------------------------------------------------------- //
// Gifts, family transfers and inheritance (/api/transfers/, apps/transfers). What is given
// is held at once and reaches the recipient once they have a verified email + approved KYC.
// --------------------------------------------------------------------------- //
export interface TransferRow {
  id: string;
  reference: string;
  kind: "gift" | "family" | "estate";
  asset: "units" | "cash";
  status: "scheduled" | "waiting" | "delivered" | "cancelled" | "expired" | "failed";
  direction: "sent" | "received";
  counterparty: string;
  recipient_email: string;
  recipient_name: string;
  property_slug: string;
  property_name: string;
  property_name_ar?: string;
  units: number;
  amount: number;
  fee_amount: number;
  message: string;
  occasion: string;
  deliver_on: string;
  expires_at: string | null;
  delivered_at: string | null;
  closed_reason: string;
  created_at: string;
}

export interface GiftablePlan {
  plan_id: string;
  property_slug: string;
  property_name: string;
  property_name_ar?: string;
  plan_units: number;
  free_units: number;
  unit_value: number;
  remaining_principal: number;
  overdue_installments: number;
}

export interface Giftable {
  positions: { property_slug: string; property_name: string; property_name_ar?: string; free_units: number; unit_value: number }[];
  /** Running installment plans: their units go with the recipient's share of the plan. */
  plans?: GiftablePlan[];
  balance: number;
  gift_fee_percent: number;
  family_fee_percent: number;
  claim_days: number;
}

export type BeneficiaryRole = "beneficiary" | "heir" | "authorized" | "legal";
export type BeneficiaryTrigger = "death" | "inactivity_1y" | "authorized" | "manual";
export type BeneficiaryScope = "ownership" | "passive_income" | "rental_returns" | "wallet" | "portfolio";

export interface BeneficiaryDocument {
  id: string;
  filename: string;
  content_type: string;
  size: number;
  uploaded_at: string | null;
}

/** One person in the holder's beneficiary register (the same register as Capimax PropShare's). */
export interface BeneficiaryRow {
  id: string;
  full_name: string;
  relationship: string;
  role: BeneficiaryRole;
  email: string;
  phone: string;
  id_type: string;
  id_number: string;
  percent: number;
  scope: BeneficiaryScope[];
  trigger: BeneficiaryTrigger;
  notes: string;
  status: "active" | "pending";
  certificate_no: string;
  version: number;
  documents: BeneficiaryDocument[];
  locked: boolean;
}

export type BeneficiaryInput = Pick<
  BeneficiaryRow,
  "full_name" | "relationship" | "role" | "email" | "phone" | "id_type" | "id_number" | "percent" | "scope" | "trigger" | "notes"
>;

export interface BeneficiariesPayload {
  beneficiaries: BeneficiaryRow[];
  locked: boolean;
  claim_url: string;
}

/** An authed file from the API; a refusal carries the server's own message (e.g. what the
 *  certificate still needs). */
async function authedBlob(path: string): Promise<{ blob: Blob; filename: string | null }> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {},
  });
  if (!res.ok) {
    const data = await parse(res);
    throw buildError(messageFromBody(data, `Request failed (${res.status})`), res.status, data);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  return { blob: await res.blob(), filename: /filename="?([^"]+)"?/.exec(cd)?.[1] ?? null };
}

export const transfersApi = {
  list: () => rawRequest("/transfers/", { auth: true }) as Promise<TransferRow[]>,
  giftable: () => rawRequest("/transfers/giftable/", { auth: true }) as Promise<Giftable>,
  gift: (body: {
    recipient_email: string;
    recipient_name?: string;
    asset: "units" | "cash";
    property_slug?: string;
    units?: number;
    amount?: number;
    deliver_on?: string | null;
    occasion?: string;
    message?: string;
    plan_id?: string | null;
  }) => rawRequest("/transfers/gifts/", { method: "POST", auth: true, body }) as Promise<TransferRow>,
  family: (body: {
    family_account_id: string;
    asset: "units" | "cash";
    property_slug?: string;
    units?: number;
    amount?: number;
    message?: string;
    plan_id?: string | null;
  }) => rawRequest("/transfers/family/", { method: "POST", auth: true, body }) as Promise<TransferRow>,
  cancel: (id: string) =>
    rawRequest(`/transfers/${id}/cancel/`, { method: "POST", auth: true }) as Promise<TransferRow>,
  beneficiaries: () =>
    rawRequest("/transfers/estate/beneficiaries/", { auth: true }) as Promise<BeneficiariesPayload>,
  addBeneficiary: (body: BeneficiaryInput) =>
    rawRequest("/transfers/estate/beneficiaries/", { method: "POST", auth: true, body }) as Promise<BeneficiaryRow>,
  updateBeneficiary: (id: string, body: Partial<BeneficiaryInput>) =>
    rawRequest(`/transfers/estate/beneficiaries/${id}/`, { method: "PATCH", auth: true, body }) as Promise<BeneficiaryRow>,
  removeBeneficiary: (id: string) =>
    rawRequest(`/transfers/estate/beneficiaries/${id}/`, { method: "DELETE", auth: true }),
  addBeneficiaryDocument: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return rawUpload(`/transfers/estate/beneficiaries/${id}/documents/`, form) as Promise<BeneficiaryRow>;
  },
  removeBeneficiaryDocument: (id: string, docId: string) =>
    rawRequest(`/transfers/estate/beneficiaries/${id}/documents/${docId}/`, {
      method: "DELETE",
      auth: true,
    }) as Promise<BeneficiaryRow>,
  beneficiaryDocument: async (id: string, docId: string) =>
    (await authedBlob(`/transfers/estate/beneficiaries/${id}/documents/${docId}/`)).blob,
  beneficiaryCertificate: (id: string) =>
    authedBlob(withDocLang(`/transfers/estate/beneficiaries/${id}/certificate/`)),
  submitClaim: (fields: { certificate_number: string; date_of_death?: string; notes?: string; file: File }) => {
    const form = new FormData();
    form.append("certificate_number", fields.certificate_number);
    if (fields.date_of_death) form.append("date_of_death", fields.date_of_death);
    if (fields.notes) form.append("notes", fields.notes);
    form.append("death_certificate", fields.file);
    return rawUpload("/transfers/estate/claims/", form);
  },
};

// --------------------------------------------------------------------------- //
// Multi-role accounts (/api/roles/, apps/roles). Every account is an Investor; Property
// Owner is granted instantly, the other roles by an application an admin approves.
// --------------------------------------------------------------------------- //
export type RoleKey = "investor" | "owner" | "broker" | "lp" | "developer" | "partner";

export interface RoleRow {
  role: RoleKey;
  slug: string;
  label: string;
  approval: "none" | "instant" | "admin";
  status: "active" | "pending" | "rejected" | "available";
  dashboard: string;
  review_note: string;
}

export interface RolesOverview {
  current: string;
  is_admin: boolean;
  roles: RoleRow[];
}

export interface RoleApplicationInfo {
  role: RoleKey;
  status: RoleRow["status"];
  form: { fields: string[]; choices: Record<string, string[]>; docs: string[]; optional_docs: string[] } | null;
  application: {
    id: string;
    status: "pending" | "approved" | "rejected";
    data: Record<string, string>;
    review_note: string;
    submitted_at: string | null;
    documents: { kind: string; name: string; size: number; uploaded_at: string }[];
  } | null;
}

export const rolesApi = {
  overview: () => rawRequest("/roles/", { auth: true }) as Promise<RolesOverview>,
  becomeOwner: () => rawRequest("/roles/owner/", { method: "POST", auth: true }) as Promise<RolesOverview>,
  switchRole: (role: string) =>
    rawRequest("/roles/switch/", { method: "POST", auth: true, body: { role } }) as Promise<RolesOverview>,
  application: (slug: string) =>
    rawRequest(`/roles/applications/${slug}/`, { auth: true }) as Promise<RoleApplicationInfo>,
  submitApplication: (slug: string, data: Record<string, string>, files: Record<string, File>) => {
    const form = new FormData();
    Object.entries(data).forEach(([k, v]) => form.append(k, v));
    Object.entries(files).forEach(([k, f]) => form.append(k, f));
    return rawUpload(`/roles/applications/${slug}/`, form);
  },
};
