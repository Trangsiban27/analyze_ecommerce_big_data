# Summarize selection and available labels on development rows only. Uses base R.
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2 || file.exists(args[2])) {
  stop("Usage: Rscript v6_development_eda.R development.csv.gz fresh-output.csv")
}

connection <- gzfile(args[1], open = "rt")
development <- read.csv(connection, stringsAsFactors = FALSE)
close(connection)
splits <- c("train", "val_tune", "val_calibrate")
required <- c("split", "horizon_days", "matured", "disposition", "label_main",
              "eligible_b", "late_review_observed", "total_price")
if (!all(required %in% names(development))) {
  stop("Development membership fields are missing.")
}
if (anyNA(development$split) || any(!development$split %in% splits)) {
  stop("The EDA input must contain development rows only.")
}

summarize_split <- function(rows, days, split) {
  mature <- rows$matured == 1
  eligible <- rows$disposition == "S_A"
  if (any(eligible != !is.na(rows$label_main)) || any(eligible & !mature)) {
    stop("Unexpected label eligibility or maturity.")
  }
  data.frame(
    horizon_days = days,
    split = split,
    n_orders = nrow(rows),
    n_matured = sum(mature),
    n_delivery_unobserved_at_eval = sum(rows$disposition == "DELIVERY_UNOBSERVED_AT_EVAL"),
    n_delivered_after_h_observed = sum(rows$disposition == "DELIVERED_AFTER_H"),
    n_missing_review_in_h = sum(rows$disposition == "MISSING_REVIEW_IN_H"),
    n_late_review_observed = sum(rows$late_review_observed == 1),
    n_labeled = sum(eligible),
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
