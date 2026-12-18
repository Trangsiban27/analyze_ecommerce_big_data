# Current-lineage Chapter 4 analyses for the repaired Olist V6 cohort.
# Inputs are materialized from hash-verified Parquet by 04_ml/run_v6_chapter4_r.py.
args <- commandArgs(trailingOnly = TRUE)
stopifnot(length(args) == 4L)
dev <- read.csv(gzfile(args[1]), stringsAsFactors = FALSE, na.strings = c("", "NA", "null"))
test <- read.csv(gzfile(args[2]), stringsAsFactors = FALSE, na.strings = c("", "NA", "null"))
pred <- read.csv(gzfile(args[3]), stringsAsFactors = FALSE, na.strings = c("", "NA", "null"))
out <- args[4]
dir.create(out, recursive = TRUE, showWarnings = FALSE)
set.seed(42)

write_table <- function(x, name) write.csv(x, file.path(out, paste0(name, ".csv")), row.names = FALSE, na = "")
today <- format(Sys.Date(), "%Y-%m-%d")
provenance <- function(x, slice, observation_end = NA_character_) {
  x$dataset_slice <- slice
  x$H_days <- 60L
  x$split_version <- "v6-g0-current-lineage-H60"
  x$label_policy_version <- "FIRST_VALID_REVIEW_ANSWER"
  x$observation_end <- observation_end
  x$created_on <- today
  x
}

dev$label_main <- as.integer(dev$label_main)
dev$label_sens <- as.integer(dev$label_sens)
dev$eligible_b <- as.logical(dev$eligible_b)
dev$matured <- as.logical(dev$matured)
dev$review_score <- as.integer(dev$review_score)
dev$customer_state <- as.character(dev$customer_state)
dev$purchase_month <- as.integer(dev$purchase_month)
dev$total_price <- as.numeric(dev$total_price)
dev$total_freight <- as.numeric(dev$total_freight)
dev$item_count <- as.numeric(dev$item_count)
dev$seller_count <- as.numeric(dev$seller_count)
dev$est_days <- as.numeric(dev$est_days)
dev$delivery_days <- as.numeric(dev$delivery_days)
dev$delay_days <- as.numeric(dev$delay_days)
test$label_main <- as.integer(test$label_main)
test$eligible_b <- as.logical(test$eligible_b)
test$matured <- as.logical(test$matured)
test$review_score <- as.integer(test$review_score)
test$customer_state <- as.character(test$customer_state)
test$purchase_month <- as.integer(test$purchase_month)
for (name in c("total_price", "total_freight", "item_count", "seller_count", "est_days", "delivery_days", "delay_days")) {
  test[[name]] <- as.numeric(test[[name]])
}

dev$split <- as.character(dev$split)
test$split <- "test_retrospective"
test$dataset_slice <- "test_retrospective"
test$review_score[is.na(test$label_main)] <- NA_integer_
cohorts <- rbind(
  data.frame(order_id = dev$order_id, split = dev$split, matured = dev$matured,
             eligible_b = dev$eligible_b, label_main = dev$label_main,
             review_score = dev$review_score, customer_state = dev$customer_state,
             purchase_month = dev$purchase_month, total_price = dev$total_price,
             total_freight = dev$total_freight, item_count = dev$item_count,
             seller_count = dev$seller_count, est_days = dev$est_days,
             delivery_days = dev$delivery_days, delay_days = dev$delay_days),
  data.frame(order_id = test$order_id, split = test$split, matured = test$matured,
             eligible_b = test$eligible_b, label_main = test$label_main,
             review_score = test$review_score, customer_state = test$customer_state,
             purchase_month = test$purchase_month, total_price = test$total_price,
             total_freight = test$total_freight, item_count = test$item_count,
             seller_count = test$seller_count, est_days = test$est_days,
             delivery_days = test$delivery_days, delay_days = test$delay_days)
)
cohorts <- cohorts[!duplicated(cohorts[c("order_id", "split")]), ]
cohorts$cohort_month <- substr(as.character(c(dev$order_purchase_timestamp,
                                               test$order_purchase_timestamp)), 1L, 7L)
stopifnot(!anyDuplicated(dev$order_id), !anyDuplicated(test$order_id),
          all(cohorts$label_main[!is.na(cohorts$label_main)] %in% 0:1))

split_order <- c("train", "val_tune", "val_calibrate", "test_retrospective")
split_names <- c(train = "train", val_tune = "validation_tune", val_calibrate = "validation_calibrate",
                 test_retrospective = "test_retrospective")
flow <- do.call(rbind, lapply(split_order, function(s) {
  d <- cohorts[cohorts$split == s, ]
  labeled <- d[!is.na(d$label_main), ]
  data.frame(split = unname(split_names[s]), n_all = nrow(d), n_matured = sum(d$matured, na.rm = TRUE),
             n_eligible_b = sum(d$eligible_b, na.rm = TRUE), n_labeled = nrow(labeled),
             n_low = sum(labeled$label_main == 1L), prevalence_low = mean(labeled$label_main == 1L),
             n_review_score_1 = sum(labeled$review_score == 1L, na.rm = TRUE),
             n_review_score_2 = sum(labeled$review_score == 2L, na.rm = TRUE),
             n_review_score_3 = sum(labeled$review_score == 3L, na.rm = TRUE),
             n_review_score_4 = sum(labeled$review_score == 4L, na.rm = TRUE),
             n_review_score_5 = sum(labeled$review_score == 5L, na.rm = TRUE))
}))
write_table(flow, "sample_flow")

review_distribution <- do.call(rbind, lapply(split_order, function(s) {
  d <- cohorts[cohorts$split == s & !is.na(cohorts$label_main), ]
  counts <- tabulate(d$review_score, nbins = 5L)
  data.frame(split = unname(split_names[s]), review_score = 1:5, n_with_label = nrow(d),
             n_all_orders = sum(cohorts$split == s), count = counts,
             share_of_labeled = counts / max(1, nrow(d)))
}))
write_table(review_distribution, "review_distribution")

describe <- function(x) {
  observed <- x[is.finite(x)]
  if (!length(observed)) return(data.frame(n_observed = 0L, n_missing = length(x), missing_rate = 1,
                                           mean = NA_real_, sd = NA_real_, p05 = NA_real_, p25 = NA_real_,
                                           median = NA_real_, p75 = NA_real_, p95 = NA_real_))
  q <- quantile(observed, c(.05, .25, .5, .75, .95), names = FALSE, type = 7)
  data.frame(n_observed = length(observed), n_missing = length(x) - length(observed),
             missing_rate = (length(x) - length(observed)) / length(x), mean = mean(observed),
             sd = sd(observed), p05 = q[1], p25 = q[2], median = q[3], p75 = q[4], p95 = q[5])
}
numeric_vars <- c("total_price", "total_freight", "item_count", "seller_count", "est_days")
numeric_summary <- do.call(rbind, lapply(split_order, function(s) {
  d <- cohorts[cohorts$split == s, ]
  do.call(rbind, lapply(numeric_vars, function(v) cbind(data.frame(split = unname(split_names[s]), variable = v),
                                                       describe(d[[v]]))))
}))
write_table(numeric_summary, "numeric_summary")

smd <- function(a, b) {
  a <- a[is.finite(a)]; b <- b[is.finite(b)]
  if (length(a) < 2L || length(b) < 2L) return(NA_real_)
  s <- sqrt((stats::var(a) + stats::var(b)) / 2)
  if (s == 0) return(0)
  (mean(b) - mean(a)) / s
}
feature_drift <- do.call(rbind, lapply(setdiff(split_order, "train"), function(s) {
  a <- cohorts[cohorts$split == "train", ]; b <- cohorts[cohorts$split == s, ]
  do.call(rbind, lapply(numeric_vars, function(v) data.frame(
    reference = "train", comparison = unname(split_names[s]), feature = v,
    n_reference = sum(is.finite(a[[v]])), n_comparison = sum(is.finite(b[[v]])),
    smd = smd(a[[v]], b[[v]])
  )))
}))
write_table(feature_drift, "feature_drift_smd")

wilson <- function(success, n, level = .95) {
  if (!n) return(c(NA_real_, NA_real_))
  z <- qnorm(1 - (1 - level) / 2); p <- success / n
  denom <- 1 + z^2 / n
  center <- (p + z^2 / (2 * n)) / denom
  half <- z * sqrt(p * (1 - p) / n + z^2 / (4 * n^2)) / denom
  c(max(0, center - half), min(1, center + half))
}
rate_table <- function(group_var, name) {
  values <- as.character(cohorts[[group_var]])
  values[is.na(values)] <- "Unknown"
  keys <- unique(paste(cohorts$split, values, sep = "\r"))
  rows <- lapply(keys, function(key) {
    bits <- strsplit(key, "\r", fixed = TRUE)[[1]]; s <- bits[1]; value <- bits[2]
    all <- cohorts[cohorts$split == s & values == value, ]
    labeled <- all[!is.na(all$label_main), ]
    n <- nrow(labeled); low <- sum(labeled$label_main == 1L)
    ci <- wilson(low, n)
    data.frame(split = unname(split_names[s]), group = value, n_all = nrow(all),
               n_eligible = sum(all$eligible_b, na.rm = TRUE), n_labeled = n,
               n_low = low, low_rate = if (n) low / n else NA_real_,
               ci95_lower = ci[1], ci95_upper = ci[2])
  })
  result <- do.call(rbind, rows)
  result <- provenance(result, name, "2018-09-02T23:59:59")
  write_table(result, name)
}
rate_table("customer_state", "low_rate_by_state")
rate_table("cohort_month", "low_rate_by_month")
cohorts$seller_count_band <- cut(cohorts$seller_count, breaks = c(-Inf, 1, 2, 3, Inf),
                                 labels = c("1", "2", "3", "4+"), right = TRUE)
rate_table("seller_count_band", "low_rate_by_seller_count")

cohorts$delay_band <- cut(cohorts$delay_days,
                          breaks = c(-Inf, 0, 3, 7, 14, Inf),
                          labels = c("on_time_or_early", "1_3_days", "4_7_days", "8_14_days", "over_14_days"),
                          right = TRUE)
rate_table("delay_band", "low_rate_by_delay_band")
write_table(data.frame(status = "NOT_AVAILABLE_IN_CURRENT_A_CORE_INPUT",
                       reason = "Distance-band feature is absent from the hash-pinned G0/E8 A_core cohort; no legacy output substituted."),
            "low_rate_by_distance_band")

# Development and retrospective hypothesis tests are reported separately.
association_sets <- list(
  train = cohorts[cohorts$split == "train" & !is.na(cohorts$label_main), ],
  validation_tune = cohorts[cohorts$split == "val_tune" & !is.na(cohorts$label_main), ],
  validation_calibrate = cohorts[cohorts$split == "val_calibrate" & !is.na(cohorts$label_main), ],
  test_retrospective = cohorts[cohorts$split == "test_retrospective" & !is.na(cohorts$label_main), ]
)
spearman_rows <- list(); mw_rows <- list(); kw_rows <- list(); dunn_rows <- list(); chi_rows <- list()
for (slice in names(association_sets)) {
  d <- association_sets[[slice]]
  for (v in c("total_price", "total_freight", "delivery_days")) {
    ok <- is.finite(d[[v]]) & is.finite(d$review_score)
    if (sum(ok) < 5L) next
    test_result <- suppressWarnings(cor.test(d[[v]][ok], d$review_score[ok], method = "spearman", exact = FALSE))
    spearman_rows[[length(spearman_rows) + 1L]] <- data.frame(
      dataset_slice = slice, feature = v, n = sum(ok), rho = unname(test_result$estimate),
      p_value = test_result$p.value, ci_lower = NA_real_, ci_upper = NA_real_,
      ci_method = "not computed for iid split; E8 provides cluster-bootstrap CIs for primary test")
  }
  for (v in c("total_price", "total_freight", "item_count", "seller_count")) {
    ok <- !is.na(d$label_main) & is.finite(d[[v]])
    low <- d[[v]][ok & d$label_main == 1L]; nonlow <- d[[v]][ok & d$label_main == 0L]
    if (length(low) < 2L || length(nonlow) < 2L) next
    wt <- suppressWarnings(wilcox.test(low, nonlow, exact = FALSE, conf.int = TRUE))
    ranks <- rank(c(low, nonlow), ties.method = "average")
    u <- sum(ranks[seq_along(low)]) - length(low) * (length(low) + 1) / 2
    mw_rows[[length(mw_rows) + 1L]] <- data.frame(
      dataset_slice = slice, feature = v, n_low = length(low), n_nonlow = length(nonlow),
      median_low = median(low), median_nonlow = median(nonlow), U = u,
      rank_biserial_low_minus_nonlow = 2 * u / (length(low) * length(nonlow)) - 1,
      p_value = wt$p.value)
  }
  valid_state <- !is.na(d$customer_state) & !is.na(d$review_score)
  states <- droplevels(factor(d$customer_state[valid_state]))
  score <- d$review_score[valid_state]
  if (nlevels(states) > 1L) {
    kw <- kruskal.test(score ~ states)
    epsilon <- max(0, (as.numeric(kw$statistic) - nlevels(states) + 1) / (length(score) - nlevels(states)))
    kw_rows[[length(kw_rows) + 1L]] <- data.frame(dataset_slice = slice, outcome = "review_score",
      group = "customer_state", n = length(score), k = nlevels(states), H = as.numeric(kw$statistic),
      epsilon_squared = epsilon, p_value = kw$p.value)
    all_ranks <- rank(score, ties.method = "average")
    tie_counts <- as.numeric(table(score))
    tie_factor <- 1 - sum(tie_counts^3 - tie_counts) / (length(score)^3 - length(score))
    groups <- levels(states)
    pairs <- combn(groups, 2, simplify = FALSE)
    for (pair in pairs) {
      i <- states == pair[1]; j <- states == pair[2]
      ni <- sum(i); nj <- sum(j)
      z <- (mean(all_ranks[i]) - mean(all_ranks[j])) /
        sqrt((length(score) * (length(score) + 1) / 12 * tie_factor) * (1 / ni + 1 / nj))
      dunn_rows[[length(dunn_rows) + 1L]] <- data.frame(dataset_slice = slice,
        group1 = pair[1], group2 = pair[2], n1 = ni, n2 = nj, z = z,
        p_value = 2 * pnorm(-abs(z)))
    }
  }
  # Inferential delivery association uses only labeled orders where B evidence is available.
  db <- d[!is.na(d$label_main) & !is.na(d$delay_days), ]
  if (nrow(db) > 0L) {
    db$low <- factor(db$label_main, levels = c(0, 1), labels = c("non_low", "low"))
    db$is_late <- factor(db$delay_days > 0, levels = c(FALSE, TRUE), labels = c("on_time", "late"))
    db$multi_seller <- factor(db$seller_count > 1, levels = c(FALSE, TRUE), labels = c("single", "multi"))
    for (group in c("is_late", "multi_seller")) {
      tab <- table(db[[group]], db$low)
      if (all(dim(tab) == c(2L, 2L))) {
        expected <- suppressWarnings(chisq.test(tab, correct = FALSE)$expected)
        method <- if (any(expected < 5)) "fisher" else "pearson_chisq"
        ht <- if (method == "fisher") fisher.test(tab) else chisq.test(tab, correct = FALSE)
        chi_rows[[length(chi_rows) + 1L]] <- data.frame(dataset_slice = slice, group = group,
          n = sum(tab), effect = sqrt(as.numeric(ht$statistic) / sum(tab)),
          effect_name = "Cramers_V", p_value = ht$p.value, method = method)
      }
    }
  }
}
spearman_df <- if (length(spearman_rows)) do.call(rbind, spearman_rows) else data.frame()
if (nrow(spearman_df)) spearman_df$p_adjusted_holm <- ave(spearman_df$p_value, spearman_df$dataset_slice,
                                                           FUN = function(x) p.adjust(x, "holm"))
write_table(spearman_df, "hypothesis_spearman")
mw_df <- if (length(mw_rows)) do.call(rbind, mw_rows) else data.frame()
if (nrow(mw_df)) mw_df$p_adjusted_holm <- ave(mw_df$p_value, mw_df$dataset_slice, FUN = function(x) p.adjust(x, "holm"))
write_table(mw_df, "hypothesis_mann_whitney")
kw_df <- if (length(kw_rows)) do.call(rbind, kw_rows) else data.frame()
if (nrow(kw_df)) kw_df$p_adjusted_holm <- p.adjust(kw_df$p_value, "holm")
write_table(kw_df, "hypothesis_kruskal_wallis")
dunn_df <- if (length(dunn_rows)) do.call(rbind, dunn_rows) else data.frame()
if (nrow(dunn_df)) dunn_df$p_adjusted_holm <- ave(dunn_df$p_value, dunn_df$dataset_slice, FUN = function(x) p.adjust(x, "holm"))
write_table(dunn_df, "hypothesis_dunn_holm")
chi_df <- if (length(chi_rows)) do.call(rbind, chi_rows) else data.frame()
if (nrow(chi_df)) chi_df$p_adjusted_holm <- ave(chi_df$p_value, chi_df$dataset_slice, FUN = function(x) p.adjust(x, "holm"))
write_table(chi_df, "hypothesis_chisquare")

# Ordinal model is an explicitly secondary development-only analysis.
ordinal_data <- dev[dev$eligible_b & !is.na(dev$label_main) & !is.na(dev$review_score), ]
ordinal_data$multi_seller <- as.integer(ordinal_data$seller_count > 1)
ordinal_data$log2_price_plus_one <- log2(1 + pmax(0, ordinal_data$total_price))
ordinal_data$log2_freight_plus_one <- log2(1 + pmax(0, ordinal_data$total_freight))
ordinal_data$delivery_weeks <- ordinal_data$delivery_days / 7
ordinal_data$state_group <- ifelse(ordinal_data$customer_state %in% c("SP", "RJ", "MG", "PR", "RS"),
                                   ordinal_data$customer_state, "Other")
ordinal_data$state_group <- relevel(factor(ordinal_data$state_group), "SP")
ordinal_data$purchase_month <- factor(ordinal_data$purchase_month)
ordinal_data$review_ordered <- ordered(ordinal_data$review_score, levels = 1:5)
ordinal_rows <- list(); ordinal_status <- data.frame(status = "NOT_TESTED", method = "Brant/proportional-odds test",
  reason = "No validated proportional-odds diagnostic package is installed; MASS::polr fit is descriptive only.")
if (nrow(ordinal_data) > 100L && requireNamespace("MASS", quietly = TRUE)) {
  fit <- MASS::polr(review_ordered ~ log2_price_plus_one + log2_freight_plus_one + item_count +
                       multi_seller + state_group + purchase_month + delivery_weeks,
                     data = ordinal_data, Hess = TRUE, method = "logistic", control = list(maxit = 300))
  co <- coef(summary(fit)); beta <- co[, "Value"]; se <- co[, "Std. Error"]
  ordinal_rows[[1L]] <- data.frame(term = names(beta), estimate = beta, std_error = se,
    odds_ratio = exp(beta), ci95_lower = exp(beta - 1.96 * se), ci95_upper = exp(beta + 1.96 * se),
    p_value = 2 * pnorm(-abs(beta / se)), n = nrow(ordinal_data), split = "train_and_validation",
    interpretation = "secondary ordinal association; proportional odds unverified")
  if (requireNamespace("brant", quietly = TRUE)) {
    diagnostic <- tryCatch(brant::brant(fit), error = function(e) e)
    if (!inherits(diagnostic, "error")) {
      ordinal_status <- data.frame(status = "TESTED", method = "Brant test",
                                   reason = paste(capture.output(print(diagnostic)), collapse = " | "))
    }
  }
}
write_table(if (length(ordinal_rows)) do.call(rbind, ordinal_rows) else data.frame(), "ordinal_polr")
write_table(ordinal_status, "ordinal_diagnostic")

# Paired ROC-AUC DeLong and cluster bootstrap for fixed E1 test predictions.
pred$model_name <- as.character(pred$model_name)
pred$order_id <- as.character(pred$order_id)
pred$cluster_id <- as.character(pred$cluster_id)
pred$y_true <- as.integer(pred$y_true)
pred$risk_score <- as.numeric(pred$risk_score)
pred$calibrated_score <- as.numeric(pred$calibrated_score)
pred$threshold <- as.numeric(pred$threshold)
pred <- pred[order(pred$order_id, pred$model_name), ]
models <- sort(unique(pred$model_name))
stopifnot(length(models) == 4L, !anyDuplicated(pred[c("order_id", "model_name")]),
          length(unique(pred$run_id)) == 1L, all(!is.na(pred$cluster_id)))
script_arg <- grep("^--file=", commandArgs(trailingOnly = FALSE), value = TRUE)[1]
script_path <- gsub("~\\+~", " ", sub("^--file=", "", script_arg))
source(file.path(dirname(normalizePath(script_path)), "model_comparison.R"))

pair_list <- combn(models, 2, simplify = FALSE)
delong_rows <- lapply(pair_list, function(pair) {
  a <- pred[pred$model_name == pair[1], ]; b <- pred[pred$model_name == pair[2], ]
  z <- merge(a[, c("order_id", "y_true", "risk_score")], b[, c("order_id", "y_true", "risk_score")],
             by = "order_id", suffixes = c("_a", "_b"))
  stopifnot(nrow(z) == nrow(a), all(z$y_true_a == z$y_true_b))
  result <- delong_roc_test_paired(z$y_true_a, z$risk_score_a, z$risk_score_b)
  data.frame(model_a = pair[1], model_b = pair[2], n_common = result$n_common,
             auc_a = result$auc_a, auc_b = result$auc_b, auc_diff = result$auc_diff,
             se_diff = result$se_diff, ci_low_95 = result$ci_low_95,
             ci_high_95 = result$ci_high_95, z_stat = result$z_stat,
             p_value = result$p_value, method = result$method)
})
delong <- do.call(rbind, delong_rows)
delong$p_value_holm <- p.adjust(delong$p_value, "holm")
delong$dataset_slice <- "test_retrospective"
write_table(delong, "delong_comparisons")

metric_values <- function(d) {
  y <- d$y_true; n <- length(y); positives <- sum(y == 1L)
  if (!n || positives == 0L || positives == n) return(rep(NA_real_, 4L))
  score <- d$risk_score
  ord <- order(-score, d$order_id, method = "radix")
  ys <- y[ord]
  ordered_scores <- score[ord]
  ends <- cumsum(rle(ordered_scores)$lengths)
  cumulative_positive <- cumsum(ys)[ends]
  cumulative_n <- ends
  positive_by_threshold <- diff(c(0, cumulative_positive))
  ap <- sum((positive_by_threshold / positives) * (cumulative_positive / cumulative_n))
  k <- max(1L, ceiling(n * 0.05))
  recall <- sum(ys[seq_len(k)]) / positives
  brier <- mean((d$calibrated_score - y)^2)
  pred_label <- d$calibrated_score >= d$threshold
  tp <- sum(pred_label & y == 1L); fp <- sum(pred_label & y == 0L); fn <- sum(!pred_label & y == 1L)
  f1 <- if (2 * tp + fp + fn) 2 * tp / (2 * tp + fp + fn) else 0
  c(AP = ap, Recall_at_5pct = recall, Brier = brier, F1_locked_threshold = f1)
}

model_rows <- lapply(models, function(model) {
  d <- pred[pred$model_name == model, ]
  auc <- compute_structural_components(d$y_true, d$risk_score)$auc
  mets <- metric_values(d); prevalence <- mean(d$y_true)
  data.frame(model_name = model, run_id = unique(d$run_id), n = nrow(d), n_positive = sum(d$y_true),
             prevalence = prevalence, roc_auc = auc, average_precision = mets["AP"],
             recall_at_5pct = mets["Recall_at_5pct"], brier = mets["Brier"],
             f1_at_locked_threshold = mets["F1_locked_threshold"],
             split = "test_retrospective", threshold = unique(d$threshold))
})
model_metrics <- do.call(rbind, model_rows)
write_table(model_metrics, "model_metrics")

set.seed(42)
wide <- pred[pred$model_name == models[1], c("order_id", "cluster_id", "y_true")]
for (m in models) {
  d <- pred[pred$model_name == m, c("order_id", "cluster_id", "y_true", "risk_score", "calibrated_score", "threshold")]
  names(d)[4:6] <- paste0(c("raw", "calibrated", "threshold"), "_", m)
  if (m == models[1]) {
    wide <- merge(wide, d, by = c("order_id", "cluster_id", "y_true"), all = FALSE, sort = FALSE)
  } else {
    wide <- merge(wide, d, by = c("order_id", "cluster_id", "y_true"), all = FALSE, sort = FALSE)
  }
}
stopifnot(nrow(wide) == length(unique(wide$order_id)), nrow(wide) == nrow(pred) / length(models))
cluster_ids <- unique(wide$cluster_id)
cluster_rows <- split(seq_len(nrow(wide)), wide$cluster_id)
bootstrap_reps <- 1000L
boot <- array(NA_real_, dim = c(bootstrap_reps, length(models), 4L),
              dimnames = list(NULL, models, c("AP", "Recall_at_5pct", "Brier", "F1_locked_threshold")))
for (b in seq_len(bootstrap_reps)) {
  sampled <- sample(cluster_ids, length(cluster_ids), replace = TRUE)
  row_index <- unlist(cluster_rows[sampled], use.names = FALSE)
  for (m in models) {
    md <- data.frame(order_id = wide$order_id[row_index], y_true = wide$y_true[row_index],
                     risk_score = wide[[paste0("raw_", m)]][row_index],
                     calibrated_score = wide[[paste0("calibrated_", m)]][row_index],
                     threshold = wide[[paste0("threshold_", m)]][row_index])
    boot[b, m, ] <- metric_values(md)
  }
}
ci_rows <- list(); delta_rows <- list()
for (m in models) for (metric in dimnames(boot)[[3]]) {
  vals <- boot[, m, metric]
  ci <- quantile(vals, c(.025, .5, .975), na.rm = TRUE, names = FALSE)
  row <- model_metrics[model_metrics$model_name == m, ]
  point <- switch(metric, AP = row$average_precision, Recall_at_5pct = row$recall_at_5pct,
                  Brier = row$brier, F1_locked_threshold = row$f1_at_locked_threshold)
  ci_rows[[length(ci_rows) + 1L]] <- data.frame(model_name = m, metric = metric,
    point_estimate = as.numeric(point), bootstrap_reps = bootstrap_reps,
    ci95_lower = ci[1], bootstrap_median = ci[2], ci95_upper = ci[3], n_clusters = length(cluster_ids))
}
for (pair in pair_list) for (metric in dimnames(boot)[[3]]) {
  diff <- boot[, pair[2], metric] - boot[, pair[1], metric]
  ci <- quantile(diff, c(.025, .975), na.rm = TRUE, names = FALSE)
  delta_rows[[length(delta_rows) + 1L]] <- data.frame(model_a = pair[1], model_b = pair[2], metric = metric,
    paired_delta_b_minus_a = mean(diff, na.rm = TRUE), ci95_lower = ci[1], ci95_upper = ci[2],
    bootstrap_reps = bootstrap_reps, n_clusters = length(cluster_ids))
}
write_table(do.call(rbind, ci_rows), "model_metric_cluster_ci")
write_table(do.call(rbind, delta_rows), "paired_metric_differences")

# Concise report-safe plot: only the primary test cohort and explicit retrospective label.
png(file.path(out, "model_ap_retrospective.png"), width = 1200, height = 700, res = 130)
par(mar = c(8, 5, 4, 1))
barplot(model_metrics$average_precision, names.arg = model_metrics$model_name, las = 2,
        col = "#137C77", ylim = c(0, max(model_metrics$average_precision) * 1.2),
        main = "Average precision on partially exposed retrospective test",
        ylab = "Average precision (low review)")
dev.off()
message("Current-lineage Chapter 4 R analyses complete.")
