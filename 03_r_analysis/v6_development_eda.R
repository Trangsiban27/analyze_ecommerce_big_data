# Summarize selection and available labels on development rows only. Uses base R.
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 4 || any(file.exists(args[2:4]))) {
  stop("Usage: Rscript v6_development_eda.R development.csv.gz summary.csv features.csv groups.csv")
}

connection <- gzfile(args[1], open = "rt")
development <- read.csv(connection, stringsAsFactors = FALSE)
close(connection)
splits <- c("train", "val_tune", "val_calibrate")
required <- c("split", "horizon_days", "matured", "disposition", "label_main",
              "eligible_b", "late_review_observed", "total_price", "dataset_slice",
              "split_version", "label_policy_version", "observation_end", "created_at_utc")
if (!all(required %in% names(development))) {
  stop("Development membership fields are missing.")
}
if (anyNA(development$split) || any(!development$split %in% splits)) {
  stop("The EDA input must contain development rows only.")
}
metadata_fields <- c("dataset_slice", "split_version", "label_policy_version", "observation_end", "created_at_utc")
for (field in metadata_fields) {
  values <- unique(development[[field]])
  if (length(values) != 1 || is.na(values[1]) || !nzchar(values[1])) {
    stop(paste("Expected one non-empty provenance value for", field))
  }
}
if (development$dataset_slice[1] != "development_only") {
  stop("The R EDA dataset_slice must be development_only.")
}

summarize_split <- function(rows, days, split) {
  mature <- rows$matured == 1
  eligible <- rows$disposition == "S_A"
  if (any(eligible != !is.na(rows$label_main)) || any(eligible & !mature)) {
    stop("Unexpected label eligibility or maturity.")
  }
  data.frame(
    dataset_slice = rows$dataset_slice[1],
    horizon_days = days,
    split = split,
    split_version = rows$split_version[1],
    label_policy_version = rows$label_policy_version[1],
    observation_end = rows$observation_end[1],
    created_at_utc = rows$created_at_utc[1],
    n_orders = nrow(rows),
    n_matured = sum(mature),
    n_delivery_unobserved_at_eval = sum(rows$disposition == "DELIVERY_UNOBSERVED_AT_EVAL"),
    n_delivered_after_h_observed = sum(rows$disposition == "DELIVERED_AFTER_H"),
    n_missing_review_in_h = sum(rows$disposition == "MISSING_REVIEW_IN_H"),
    n_late_review_observed = sum(rows$late_review_observed == 1),
    n_labeled = sum(eligible),
    n_all_orders = nrow(rows),
    n_eligible = sum(mature),
    n_with_label = sum(eligible),
    n_positive = sum(rows$label_main == 1, na.rm = TRUE),
    n_negative = sum(rows$label_main == 0, na.rm = TRUE),
    n_eligible_b = sum(rows$eligible_b == 1),
    labeled_share_of_matured = if (any(mature)) mean(eligible[mature]) else NA_real_,
    positive_share_of_labeled = if (any(eligible)) mean(rows$label_main[eligible]) else NA_real_,
    median_items_total_labeled_brl = median(rows$total_price[eligible], na.rm = TRUE),
    median_items_total_matured_unlabeled_brl = median(rows$total_price[mature & !eligible], na.rm = TRUE)
  )
}

summaries <- list()
for (days in sort(unique(development$horizon_days))) {
  for (split in splits) {
    selected <- development$horizon_days == days & development$split == split
    summaries[[length(summaries) + 1]] <- summarize_split(development[selected, ], days, split)
  }
}
write.csv(do.call(rbind, summaries), args[2], row.names = FALSE, na = "")

numeric_features <- c("item_count", "seller_count", "total_price", "total_freight", "est_days")
if (!all(numeric_features %in% names(development))) {
  stop("Development feature fields are missing.")
}
metadata <- function(rows, days, split) {
  data.frame(
    dataset_slice = rows$dataset_slice[1], horizon_days = days, split = split,
    split_version = rows$split_version[1], label_policy_version = rows$label_policy_version[1],
    observation_end = rows$observation_end[1], created_at_utc = rows$created_at_utc[1],
    stringsAsFactors = FALSE
  )
}

feature_rows <- list()
group_rows <- list()
group_features <- c("customer_state", "purchase_month", "purchase_weekday", "item_count", "seller_count")
for (days in sort(unique(development$horizon_days))) {
  for (split in splits) {
    selected <- development$horizon_days == days & development$split == split
    rows <- development[selected, ]
    for (feature in numeric_features) {
      x <- rows[[feature]]
      observed <- x[!is.na(x)]
      quantiles <- if (length(observed)) {
        as.numeric(quantile(observed, probs = c(.05, .25, .5, .75, .95), names = FALSE, type = 7))
      } else {
        rep(NA_real_, 5)
      }
      scope <- if (feature == "est_days") "sensitivity_only" else "A_core"
      feature_rows[[length(feature_rows) + 1]] <- cbind(
        metadata(rows, days, split),
        data.frame(feature = feature, feature_scope = scope, n_all_orders = nrow(rows),
                   n_observed = length(observed), n_missing = sum(is.na(x)),
                   missing_rate = if (nrow(rows)) mean(is.na(x)) else NA_real_,
                   p05 = quantiles[1], p25 = quantiles[2], median = quantiles[3],
                   p75 = quantiles[4], p95 = quantiles[5], stringsAsFactors = FALSE)
      )
    }
    for (feature in group_features) {
      keys <- as.character(rows[[feature]])
      keys[is.na(keys)] <- "(missing)"
      for (value in sort(unique(keys))) {
        group <- rows[keys == value, ]
        n_with_label <- sum(!is.na(group$label_main))
        n_positive <- sum(group$label_main == 1, na.rm = TRUE)
        group_rows[[length(group_rows) + 1]] <- cbind(
          metadata(group, days, split),
          data.frame(feature = feature, feature_value = value, n_all_orders = nrow(group),
                     n_eligible = sum(group$matured == 1), n_with_label = n_with_label,
                     n_positive = n_positive,
                     positive_share_of_labeled = if (n_with_label) n_positive / n_with_label else NA_real_,
                     label_coverage_of_eligible = if (any(group$matured == 1)) {
                       n_with_label / sum(group$matured == 1)
                     } else NA_real_, stringsAsFactors = FALSE)
        )
      }
    }
  }
}
write.csv(do.call(rbind, feature_rows), args[3], row.names = FALSE, na = "")
write.csv(do.call(rbind, group_rows), args[4], row.names = FALSE, na = "")
