export interface Violation {
  rule_id: string;
  severity: "low" | "medium" | "high" | "critical";
  category: string;
  message: string;
  turn_index: number | null;
  evidence: string | null;
  matched_phrase: string | null;
  clause_index: number | null;
  metadata: Record<string, unknown>;
}

export interface EvaluationResult {
  record_index: number | null;
  line: number | null;
  call_id: string | null;
  call_id_ref: string | null;
  status: "pass" | "review" | "fail" | "invalid" | "error" | "conflict";
  content_hash: string | null;
  duplicate_of: string | null;
  policy_version: string;
  violations: Violation[];
  error: string | null;
  duration_ms: number;
  ignored_fields: string[];
  ignored_fields_count: number;
}

export interface EvaluationSummary {
  records_total: number;
  total_calls: number;
  unique_calls: number;
  duplicates: number;
  conflicts: number;
  invalid: number;
  invalid_records: number;
  errors: number;
  pass: number;
  review: number;
  fail: number;
  violation_count: number;
  severity_counts: Record<string, number>;
  rule_counts: Record<string, number>;
  critical_findings: number;
  conflict_violation_count: number;
  conflict_severity_counts: Record<string, number>;
  compliance_rate: number;
  conflict_call_ids: string[];
  adapted_records: number;
  dropped_empty_turns: number;
  consent_status_unknown: number;
  latency_ms: {
    p50: number;
    p95: number;
    p99: number;
  };
  wall_time_seconds: number;
  throughput_calls_per_second: number;
}

export interface EvaluateJsonlResponse {
  policy_version: string;
  summary: EvaluationSummary;
  invalid_records: EvaluationResult[];
  results: EvaluationResult[];
}

export interface PolicyRule {
  id: string;
  description: string;
}

export interface PoliciesResponse {
  policy_version: string;
  rules: PolicyRule[];
}

export interface HealthResponse {
  status: string;
  unique_calls_evaluated: number;
}
