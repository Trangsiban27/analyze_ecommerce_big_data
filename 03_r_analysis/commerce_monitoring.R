args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 1) {
  stop("Usage: Rscript 03_r_analysis/commerce_monitoring.R <commerce-batch-run-dir>")
}

run_dir <- normalizePath(args[[1]], mustWork = TRUE)
manifest_path <- file.path(run_dir, "run_manifest.json")
if (!requireNamespace("digest", quietly = TRUE) || !requireNamespace("filelock", quietly = TRUE)) {
  stop("The digest and filelock R packages are required for Commerce output integrity")
}
manifest_size <- file.info(manifest_path)$size
if (is.na(manifest_size) || manifest_size < 0 || manifest_size > .Machine$integer.max) {
  stop("Commerce run manifest has an invalid size")
}
manifest_bytes <- tryCatch(
  readBin(manifest_path, what = "raw", n = as.integer(manifest_size)),
  error = function(error) stop("Commerce run manifest cannot be read")
)
manifest_sha256 <- digest::digest(manifest_bytes, algo = "sha256", serialize = FALSE)
run_manifest <- tryCatch(
  jsonlite::fromJSON(rawToChar(manifest_bytes), simplifyVector = FALSE),
  error = function(error) stop("Commerce run manifest is missing or invalid JSON")
)
protocol_version <- run_manifest$drift_protocol$version
cohort_month_timezone <- run_manifest$drift_protocol$cohort_month_timezone
raw_approved_input_kinds <- run_manifest$drift_protocol$approved_input_kinds
if (!is.list(raw_approved_input_kinds) || any(!vapply(
  raw_approved_input_kinds,
  function(item) is.character(item) && length(item) == 1,
  logical(1)
))) {
  stop("Commerce drift manifest must declare approved input kinds as an array")
}
approved_input_kinds <- unlist(raw_approved_input_kinds, use.names = FALSE)
if (length(approved_input_kinds) > 1 ||
    anyNA(approved_input_kinds) ||
    any(!approved_input_kinds %in% "COMMERCE_DEMO")) {
  stop("Commerce drift manifest contains unsupported approved input kinds")
}
if (!identical(run_manifest$run_id, basename(run_dir)) ||
    !identical(protocol_version, "E19_COMMERCE_DRIFT_V3") ||
    !identical(cohort_month_timezone, "America/Sao_Paulo") ||
    !identical(run_manifest$cohort_month_timezone, cohort_month_timezone)) {
  stop("Commerce batch must use E19 v3 and the America/Sao_Paulo cohort-month timezone")
}
normalize_input_kind <- function(value) {
  normalized <- trimws(as.character(value))
  missing <- is.na(normalized) | !nzchar(normalized)
  normalized[missing] <- "UNKNOWN"
  normalized
}
r_lock <- filelock::lock(file.path(run_dir, ".commerce-monitoring.lock"), timeout = 0)
if (is.null(r_lock)) {
  stop("Another Commerce R process is already writing this batch run")
}
if (!identical(
  digest::digest(manifest_path, algo = "sha256", file = TRUE, serialize = FALSE),
  manifest_sha256
)) {
  filelock::unlock(r_lock)
  stop("Commerce run manifest changed before the R report started")
}
completion_marker <- file.path(run_dir, "r_complete.txt")
completion_marker_tmp <- paste0(completion_marker, ".tmp")
if (file.exists(completion_marker)) {
  unlink(completion_marker)
}
if (file.exists(completion_marker_tmp)) {
  unlink(completion_marker_tmp)
}
funnel_dir <- file.path(run_dir, "monthly_order_funnel")
parts <- list.files(funnel_dir, pattern = "^part-.*\\.csv$", full.names = TRUE)
if (length(parts) != 1) {
  stop("Expected exactly one Spark CSV part in monthly_order_funnel")
}

funnel <- read.csv(parts[[1]], stringsAsFactors = FALSE, check.names = FALSE)
required <- c(
  "placed_month", "input_kind", "placed_orders", "confirmed_orders",
  "payments_succeeded", "payments_failed", "payments_refunded",
  "shipped_orders", "delivered_orders", "cancelled_orders", "reviewed_orders"
)
missing <- setdiff(required, names(funnel))
if (length(missing) > 0) {
  stop(paste("Missing expected Spark columns:", paste(missing, collapse = ", ")))
}
funnel$input_kind <- normalize_input_kind(funnel$input_kind)

metrics <- data.frame(
  metric = c("confirmed_per_placed", "payment_succeeded_per_placed",
             "payment_failed_per_placed", "payment_refunded_per_placed",
             "shipped_per_placed", "delivered_per_placed", "cancelled_per_placed",
             "reviewed_per_placed"),
  numerator = c("confirmed_orders", "payments_succeeded", "payments_failed",
                "payments_refunded", "shipped_orders", "delivered_orders",
                "cancelled_orders", "reviewed_orders"),
  stringsAsFactors = FALSE
)

expand_rates <- function(data, period_name) {
  rows <- lapply(seq_len(nrow(data)), function(index) {
    denomin <- as.numeric(data$placed_orders[[index]])
    do.call(rbind, lapply(seq_len(nrow(metrics)), function(metric_index) {
      numerator <- as.numeric(data[[metrics$numerator[[metric_index]]]][[index]])
      data.frame(
        period = period_name(data[index, , drop = FALSE]),
        input_kind = data$input_kind[[index]],
        metric = metrics$metric[[metric_index]],
        numerator = numerator,
        denominator = denomin,
        rate = if (is.finite(denomin) && denomin > 0) numerator / denomin else NA_real_,
        interpretation = if (denomin > 0) "DESCRIPTIVE_PER_ORDER" else "NO_DENOMINATOR",
        stringsAsFactors = FALSE
      )
    }))
  })
  if (length(rows) == 0) {
    return(data.frame(period = character(), input_kind = character(), metric = character(),
                      numerator = numeric(), denominator = numeric(), rate = numeric(),
                      interpretation = character(), stringsAsFactors = FALSE))
  }
  do.call(rbind, rows)
}

monthly <- expand_rates(funnel, function(row) row$placed_month[[1]])
write.csv(monthly, file.path(run_dir, "commerce_kpi_by_month.csv"), row.names = FALSE, na = "")

feature_dir <- file.path(run_dir, "feature_coverage_by_month")
feature_parts <- list.files(feature_dir, pattern = "^part-.*\\.csv$", full.names = TRUE)
if (length(feature_parts) != 1) {
  stop("Expected exactly one Spark CSV part in feature_coverage_by_month")
}
feature_coverage <- read.csv(feature_parts[[1]], stringsAsFactors = FALSE, check.names = FALSE)
required_features <- c(
  "placed_month", "input_kind", "placed_orders", "complete_core_snapshots",
  "missing_or_invalid_zip_prefix", "unsupported_customer_state", "unsupported_currency",
  "invalid_delivery_estimate", "outside_reference_range_orders", "reference_baseline"
)
missing_features <- setdiff(required_features, names(feature_coverage))
if (length(missing_features) > 0) {
  stop(paste("Missing expected feature-coverage columns:", paste(missing_features, collapse = ", ")))
}
feature_coverage$input_kind <- normalize_input_kind(feature_coverage$input_kind)
placed_features <- as.numeric(feature_coverage$placed_orders)
complete_features <- as.numeric(feature_coverage$complete_core_snapshots)
feature_coverage$complete_snapshot_rate <- ifelse(
  placed_features > 0,
  complete_features / placed_features,
  NA_real_
)
feature_coverage$coverage_interpretation <- ifelse(
  placed_features > 0,
  "DESCRIPTIVE_ONLY",
  "NO_DENOMINATOR"
)
feature_coverage$drift_status <- ifelse(
  feature_coverage$input_kind == "SIMULATED_INPUT",
  "EXCLUDED_SIMULATED",
  ifelse(
    feature_coverage$input_kind %in% approved_input_kinds,
    "REFERENCE_READY_PSI_GATED_BY_PROTOCOL",
    "PROVENANCE_NOT_APPROVED"
  )
)
write.csv(feature_coverage, file.path(run_dir, "commerce_feature_coverage_by_month.csv"),
          row.names = FALSE, na = "")

drift_dir <- file.path(run_dir, "feature_drift_by_month")
drift_parts <- list.files(drift_dir, pattern = "^part-.*\\.csv$", full.names = TRUE)
if (length(drift_parts) != 1) {
  stop("Expected exactly one Spark CSV part in feature_drift_by_month")
}
feature_drift <- read.csv(drift_parts[[1]], stringsAsFactors = FALSE, check.names = FALSE)
required_drift <- c(
  "placed_month", "input_kind", "cohort_month_timezone", "reference_baseline", "reference_status", "protocol_version",
  "feature", "feature_type", "metric_status", "eligibility_reason", "n_cohort", "n_reference",
  "excluded_technical_fixture_orders", "bin_count", "smoothing_alpha", "reference_bin_counts",
  "cohort_bin_counts", "reference_mean", "reference_sample_stddev", "cohort_sum", "cohort_sum_sq",
  "placed_orders"
)
missing_drift <- setdiff(required_drift, names(feature_drift))
if (length(missing_drift) > 0) {
  stop(paste("Missing expected feature-drift columns:", paste(missing_drift, collapse = ", ")))
}
feature_drift$input_kind <- normalize_input_kind(feature_drift$input_kind)
if (nrow(feature_drift) > 0 && any(
  is.na(feature_drift$cohort_month_timezone) |
    is.na(feature_drift$protocol_version) |
    feature_drift$cohort_month_timezone != cohort_month_timezone |
    feature_drift$protocol_version != protocol_version
)) {
  stop("Feature drift rows do not match the run manifest protocol/timezone")
}

parse_bin_counts <- function(value) {
  if (is.na(value) || !nzchar(value)) return(numeric())
  counts <- suppressWarnings(as.numeric(strsplit(value, "|", fixed = TRUE)[[1]]))
  if (any(!is.finite(counts)) || any(counts < 0) || any(counts != floor(counts))) {
    stop("Feature drift contains invalid aggregate bin counts")
  }
  counts
}

feature_drift$psi <- NA_real_
feature_drift$smd <- NA_real_
feature_drift$smd_status <- ifelse(feature_drift$feature_type == "CATEGORICAL", "NOT_APPLICABLE", "NOT_COMPUTED")
unapproved_drift_rows <- !(feature_drift$input_kind %in% approved_input_kinds)
feature_drift$metric_status[unapproved_drift_rows] <- ifelse(
  feature_drift$input_kind[unapproved_drift_rows] == "SIMULATED_INPUT",
  "EXCLUDED_SIMULATED",
  "PROVENANCE_NOT_APPROVED"
)
feature_drift$eligibility_reason[unapproved_drift_rows] <- ifelse(
  feature_drift$input_kind[unapproved_drift_rows] == "SIMULATED_INPUT",
  "SIMULATED_INPUT_EXCLUDED",
  "PROVENANCE_NOT_APPROVED"
)
for (index in seq_len(nrow(feature_drift))) {
  status <- feature_drift$metric_status[[index]]
  if (status != "ELIGIBLE_FOR_CALCULATION") next

  reference_counts <- parse_bin_counts(feature_drift$reference_bin_counts[[index]])
  cohort_counts <- parse_bin_counts(feature_drift$cohort_bin_counts[[index]])
  alpha <- as.numeric(feature_drift$smoothing_alpha[[index]])
  bin_count <- as.integer(feature_drift$bin_count[[index]])
  if (length(reference_counts) != bin_count || length(cohort_counts) != bin_count ||
      bin_count < 1 || !is.finite(alpha) || alpha <= 0 ||
      sum(reference_counts) != as.numeric(feature_drift$n_reference[[index]]) ||
      sum(cohort_counts) != as.numeric(feature_drift$n_cohort[[index]])) {
    stop("Feature drift bin counts do not reconcile with the protocol denominators")
  }
  reference_probs <- (reference_counts + alpha) / (sum(reference_counts) + alpha * bin_count)
  cohort_probs <- (cohort_counts + alpha) / (sum(cohort_counts) + alpha * bin_count)
  feature_drift$psi[[index]] <- sum((cohort_probs - reference_probs) * log(cohort_probs / reference_probs))

  if (feature_drift$feature_type[[index]] == "NUMERIC") {
    n <- as.numeric(feature_drift$n_cohort[[index]])
    total <- as.numeric(feature_drift$cohort_sum[[index]])
    total_sq <- as.numeric(feature_drift$cohort_sum_sq[[index]])
    ref_sd <- as.numeric(feature_drift$reference_sample_stddev[[index]])
    ref_mean <- as.numeric(feature_drift$reference_mean[[index]])
    if (n > 1 && all(is.finite(c(total, total_sq, ref_sd, ref_mean)))) {
      variance <- max(0, (total_sq - total * total / n) / (n - 1))
      pooled_sd <- sqrt((ref_sd * ref_sd + variance) / 2)
      if (pooled_sd > 0) {
        feature_drift$smd[[index]] <- (total / n - ref_mean) / pooled_sd
        feature_drift$smd_status[[index]] <- "COMPUTED"
      } else {
        feature_drift$smd_status[[index]] <- "ZERO_POOLED_VARIANCE"
      }
    } else {
      feature_drift$smd_status[[index]] <- "INSUFFICIENT_VARIANCE"
    }
  }
  feature_drift$metric_status[[index]] <- "DESCRIPTIVE_ONLY"
}

non_eligible <- feature_drift$metric_status != "DESCRIPTIVE_ONLY"
if (any(non_eligible & (!is.na(feature_drift$psi) | !is.na(feature_drift$smd)))) {
  stop("Ineligible drift rows must not contain PSI or SMD")
}
feature_drift$interpretation <- ifelse(
  feature_drift$metric_status == "DESCRIPTIVE_ONLY",
  "DESCRIPTIVE_ONLY_NO_RELEASE_THRESHOLD",
  feature_drift$metric_status
)
write.csv(feature_drift, file.path(run_dir, "commerce_feature_drift_by_month.csv"),
          row.names = FALSE, na = "")

score_dir <- file.path(run_dir, "score_operations_by_month")
score_parts <- list.files(score_dir, pattern = "^part-.*\\.csv$", full.names = TRUE)
if (length(score_parts) != 1) {
  stop("Expected exactly one Spark CSV part in score_operations_by_month")
}
score_operations <- read.csv(score_parts[[1]], stringsAsFactors = FALSE, check.names = FALSE)
required_score <- c(
  "placed_month", "input_kind", "placed_orders", "assessed_orders", "scored_orders",
  "unavailable_orders", "latency_observed_orders", "mean_order_to_assessment_seconds",
  "median_order_to_assessment_seconds", "p90_order_to_assessment_seconds"
)
missing_score <- setdiff(required_score, names(score_operations))
if (length(missing_score) > 0) {
  stop(paste("Missing expected score-operation columns:", paste(missing_score, collapse = ", ")))
}
score_operations$input_kind <- normalize_input_kind(score_operations$input_kind)
placed <- as.numeric(score_operations$placed_orders)
scored <- as.numeric(score_operations$scored_orders)
latency_n <- as.numeric(score_operations$latency_observed_orders)
score_operations$score_coverage <- ifelse(placed > 0, scored / placed, NA_real_)
score_operations$availability_interpretation <- ifelse(placed > 0, "DESCRIPTIVE_ONLY", "NO_DENOMINATOR")
score_operations$latency_interpretation <- ifelse(
  latency_n > 0,
  "END_TO_END_WORKER_LATENCY_DESCRIPTIVE_ONLY",
  "NO_VALID_LATENCY"
)
write.csv(score_operations, file.path(run_dir, "commerce_score_operations_by_month.csv"),
          row.names = FALSE, na = "")

delay_dir <- file.path(run_dir, "review_delay_by_month")
delay_parts <- list.files(delay_dir, pattern = "^part-.*\\.csv$", full.names = TRUE)
if (length(delay_parts) != 1) {
  stop("Expected exactly one Spark CSV part in review_delay_by_month")
}
review_delay <- read.csv(delay_parts[[1]], stringsAsFactors = FALSE, check.names = FALSE)
required_delay <- c(
  "placed_month", "input_kind", "valid_review_delay_orders", "reviews_within_horizon",
  "mean_review_delay_days", "median_review_delay_days", "p90_review_delay_days"
)
missing_delay <- setdiff(required_delay, names(review_delay))
if (length(missing_delay) > 0) {
  stop(paste("Missing expected review-delay columns:", paste(missing_delay, collapse = ", ")))
}
review_delay$input_kind <- normalize_input_kind(review_delay$input_kind)
review_delay$interpretation <- ifelse(
  as.numeric(review_delay$valid_review_delay_orders) > 0,
  "DESCRIPTIVE_ONLY",
  "NO_VALID_REVIEW_DELAY"
)
write.csv(review_delay, file.path(run_dir, "commerce_review_delay_by_month.csv"),
          row.names = FALSE, na = "")

if (nrow(funnel) > 0) {
  grouped <- aggregate(
    funnel[setdiff(required, c("placed_month", "input_kind"))],
    by = list(input_kind = funnel$input_kind),
    FUN = sum
  )
  by_input_kind <- expand_rates(grouped, function(row) "ALL_MONTHS")
} else {
  by_input_kind <- expand_rates(funnel, function(row) "ALL_MONTHS")
}
write.csv(by_input_kind, file.path(run_dir, "commerce_kpi_by_input_kind.csv"), row.names = FALSE, na = "")

writeLines(c(
  paste0("run_id=", basename(run_dir)),
  paste0("protocol_version=", protocol_version),
  paste0("cohort_month_timezone=", cohort_month_timezone),
  "status=DESCRIPTIVE_ONLY",
  "online_quality_status=NOT_EVALUABLE_YET",
  "inference=NOT_PERFORMED",
  "model_metrics=NOT_COMPUTED",
  "denominator=placed_orders",
  "independent_customer_clusters=UNAVAILABLE_IN_PRIVACY_MINIMIZED_INPUT"
), file.path(run_dir, "r_report_status.txt"))
capture.output(sessionInfo(), file = file.path(run_dir, "r_sessionInfo.txt"))
complete_outputs <- c(
  "commerce_kpi_by_month.csv",
  "commerce_feature_coverage_by_month.csv",
  "commerce_feature_drift_by_month.csv",
  "commerce_score_operations_by_month.csv",
  "commerce_review_delay_by_month.csv",
  "commerce_kpi_by_input_kind.csv",
  "r_report_status.txt",
  "r_sessionInfo.txt"
)
if (!identical(
  digest::digest(manifest_path, algo = "sha256", file = TRUE, serialize = FALSE),
  manifest_sha256
)) {
  stop("Commerce run manifest changed while the R report was being generated")
}
writeLines(c(
  "status=COMPLETE",
  paste0("run_id=", basename(run_dir)),
  paste0("protocol_version=", protocol_version),
  paste0("cohort_month_timezone=", cohort_month_timezone),
  paste0("manifest_sha256=", manifest_sha256),
  paste0("output=", complete_outputs),
  paste0("output_sha256=", complete_outputs, ":", vapply(
    complete_outputs,
    function(filename) digest::digest(
      file.path(run_dir, filename), algo = "sha256", file = TRUE, serialize = FALSE
    ),
    character(1)
  ))
), completion_marker_tmp, useBytes = TRUE)
if (!file.rename(completion_marker_tmp, completion_marker)) {
  unlink(completion_marker_tmp)
  stop("Could not publish the Commerce R completion marker atomically")
}
filelock::unlock(r_lock)
cat("Commerce R KPI tables written to", run_dir, "\n")
