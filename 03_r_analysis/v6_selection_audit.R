# E8 retrospective selection audit and explanatory models. Uses base R.
args <- commandArgs(trailingOnly = TRUE)
stopifnot(length(args) == 5L)
x <- read.csv(gzfile(args[1]), na.strings = "", colClasses = c(order_id = "character"))
flags <- c("matured", "eligible_b", "review_in_h", "review_after_h", "late_review_observed")
x[flags] <- lapply(x[flags], function(flag) as.logical(toupper(flag)))
out <- args[2]
seed <- as.integer(args[5])
set.seed(seed)

groups <- c("S_A", "MISSING_REVIEW_IN_H", "NOT_DELIVERED_IN_H", "DELIVERY_TIME_UNKNOWN")
dispositions <- c(groups, "RIGHT_CENSORED")
stopifnot(!anyDuplicated(x[c("scenario", "order_id")]), all(x$selection_group %in% dispositions),
          all(x$matured == (x$selection_group != "RIGHT_CENSORED")),
          all(!is.na(x$label_main) == (x$selection_group == "S_A")),
          all(!x$eligible_b | x$selection_group == "S_A"),
          all(!x$review_in_h | !x$review_after_h), all(!is.na(x$xgb_calibrated) == x$matured))
x$multi_seller <- as.integer(x$seller_count > 1)
variables <- c("total_price", "total_freight", "item_count", "est_days", "multi_seller", "customer_state")
dates <- format(Sys.time(), "%Y-%m-%d", tz = "Asia/Ho_Chi_Minh")

write_table <- function(name, frames) {
  write.csv(do.call(rbind, frames), file.path(out, paste0(name, ".csv")), row.names = FALSE, na = "")
}

with_provenance <- function(table, d, slice = "test") {
  data.frame(scenario = d$scenario[1], dataset_slice = slice, H_days = d$horizon_days[1],
             split_version = args[3], label_policy_version = args[4], observation_end = d$t_eval[1],
             created_on = dates, table, check.names = FALSE)
}

describe <- function(v) {
  observed <- v[!is.na(v)]
  q <- quantile(observed, c(.05, .25, .5, .75, .95), names = FALSE)
  c(n_observed = length(observed), n_missing = sum(is.na(v)), mean = mean(observed),
    p05 = q[1], p25 = q[2], median = q[3], p75 = q[4], p95 = q[5])
}

smd <- function(a, b) {
  a <- a[!is.na(a)]
  b <- b[!is.na(b)]
  if (min(length(a), length(b)) < 2L) return(NA_real_)
  scale <- sqrt((var(a) + var(b)) / 2)
  if (scale == 0) return(NA_real_)
  (mean(b) - mean(a)) / scale
}

compare_features <- function(d, group, states) {
  a <- d[d$selection_group == "S_A", ]
  b <- d[d$selection_group == group, ]
  comparison <- function(feature, level, first, second) {
    data.frame(reference = "S_A", comparison = group, feature = feature, level = level,
               n_reference = length(first), n_comparison = length(second),
               n_missing_reference = sum(is.na(first)), n_missing_comparison = sum(is.na(second)),
               missing_rate_reference = mean(is.na(first)), missing_rate_comparison = mean(is.na(second)),
               mean_reference = mean(first, na.rm = TRUE), mean_comparison = mean(second, na.rm = TRUE),
               smd_comparison_minus_reference = smd(first, second))
  }
  numeric <- lapply(setdiff(variables, "customer_state"), function(feature) {
    comparison(feature, NA_character_, a[[feature]], b[[feature]])
  })
  by_state <- lapply(states, function(state) {
    comparison("customer_state", state, as.integer(a$customer_state == state), as.integer(b$customer_state == state))
  })
  do.call(rbind, c(numeric, by_state))
}

audit_scenario <- function(d) {
  mature <- d[d$matured, ]
  late <- mature[mature$review_after_h, ]
  n_a <- sum(mature$selection_group == "S_A")
  after_h <- sum(mature$delivery_evidence == "OBSERVED_AFTER_H")
  after_cutoff <- sum(mature$delivery_evidence == "ARCHIVED_AFTER_CUTOFF")
  profile <- data.frame(
    n_all = nrow(d), n_matured = nrow(mature), n_right_censored = sum(!d$matured),
    n_delivered_in_h = sum(mature$delivery_evidence == "OBSERVED_IN_H"),
    n_delivered_after_h_observed = after_h, n_archived_delivery_after_cutoff = after_cutoff,
    n_not_delivered_in_h_with_evidence = after_h + after_cutoff,
    n_delivery_time_unknown = sum(mature$selection_group == "DELIVERY_TIME_UNKNOWN"),
    n_delivered_without_review_in_h = sum(mature$selection_group == "MISSING_REVIEW_IN_H"),
    n_review_in_h_any_delivery = sum(mature$review_in_h), n_review_after_h_any_delivery = nrow(late),
    n_review_after_h_among_delivered_in_h = sum(mature$late_review_observed),
    n_low_review_after_h = sum(late$review_score <= 2L), late_review_low_rate = mean(late$review_score <= 2L),
    n_S_A = n_a, n_S_B = sum(mature$eligible_b), n_low_S_A = sum(mature$label_main == 1L, na.rm = TRUE),
    coverage_of_matured = n_a / nrow(mature), coverage_of_all = n_a / nrow(d),
    delivered_after_h_observed_rate = after_h / nrow(mature),
    delivered_after_h_with_archive_rate = (after_h + after_cutoff) / nrow(mature))
  stopifnot(profile$n_delivered_in_h + profile$n_not_delivered_in_h_with_evidence + profile$n_delivery_time_unknown == nrow(mature),
            n_a + profile$n_delivered_without_review_in_h == profile$n_delivered_in_h)
  groups_table <- do.call(rbind, lapply(dispositions, function(group) {
    g <- d[d$selection_group == group, ]
    n_labeled <- sum(!is.na(g$label_main))
    score_summary <- describe(g$xgb_calibrated)
    names(score_summary) <- paste0("score_", names(score_summary))
    data.frame(selection_group = group, n_all = nrow(d), n_matured = nrow(mature), n_orders = nrow(g),
               share_of_all = nrow(g) / nrow(d), share_of_matured = if (group != "RIGHT_CENSORED") nrow(g) / nrow(mature) else NA_real_,
               n_labeled = n_labeled, n_low = if (n_labeled) sum(g$label_main == 1L, na.rm = TRUE) else NA_integer_,
               n_final_status_cancelled = sum(g$status_in_archive == "canceled", na.rm = TRUE),
               t(score_summary))
  }))
  numeric <- setdiff(variables, "customer_state")
  features <- do.call(rbind, lapply(groups, function(group) {
    g <- mature[mature$selection_group == group, ]
    do.call(rbind, lapply(numeric, function(feature) {
      data.frame(selection_group = group, feature = feature, n_orders = nrow(g), t(describe(g[[feature]])),
                 missing_rate = mean(is.na(g[[feature]])))
    }))
  }))
  states <- sort(unique(na.omit(mature$customer_state)))
  differences <- do.call(rbind, lapply(groups[-1], function(group) compare_features(mature, group, states)))
  reviews <- data.frame(stars = 1:5, n_all = nrow(d), n_matured = nrow(mature), n_S_A = n_a,
                        n_orders = tabulate(mature$review_score[mature$selection_group == "S_A"], nbins = 5L))
  prevalence <- do.call(rbind, lapply(c("customer_state", "purchase_month", "multi_seller"), function(feature) {
    values <- as.character(mature[[feature]])
    values[is.na(values)] <- "Unknown"
    strata <- split(mature, values)
    do.call(rbind, Map(function(group, level) {
      labeled <- group[group$selection_group == "S_A", ]
      n <- nrow(labeled)
      n_low <- sum(labeled$label_main)
      rate <- mean(labeled$label_main)
      ci <- c(NA_real_, NA_real_)
      g <- length(unique(labeled$cluster_id))
      if (n_low > 0L && n_low < n && g > 1L) {
        scores <- rowsum(labeled$label_main - rate, labeled$cluster_id)
        se <- sqrt(sum(scores ^ 2) * g / (g - 1L)) / n
        margin <- qt(.975, df = g - 1L) * se
        ci <- c(max(0, rate - margin), min(1, rate + margin))
      }
      data.frame(feature = feature, level = level, n_all = nrow(d), n_matured_group = nrow(group),
                 n_labeled_group = n, n_low_group = if (n) n_low else NA_integer_,
                 n_clusters = g, low_rate = rate, ci95_lower = ci[1], ci95_upper = ci[2])
    }, strata, names(strata)))
  }))
  lapply(list(profile = profile, groups = groups_table, features = features, smd = differences, reviews = reviews,
              prevalence = prevalence),
         with_provenance, d = d)
}

fit_association <- function(d, formula, model, population, n_population) {
  fit <- glm(formula, data = d, family = binomial(), na.action = na.fail)
  design <- model.matrix(fit)
  n <- nrow(design)
  p <- ncol(design)
  clusters <- length(unique(d$cluster_id))
  stopifnot(fit$converged, !fit$boundary, fit$rank == p, n > p, clusters > 1L)
  bread <- solve(crossprod(design, design * fit$weights))
  scores <- rowsum(design * residuals(fit, type = "response"), d$cluster_id)
  correction <- (clusters / (clusters - 1)) * ((n - 1) / (n - p))
  se <- sqrt(diag(correction * bread %*% crossprod(scores) %*% bread))
  beta <- coef(fit)
  critical <- qt(.975, df = clusters - 1L)
  vif <- c(NA_real_, diag(solve(cor(design[, -1, drop = FALSE]))))
  data.frame(model = model, population = population, n_population = n_population,
             n_complete = n, n_low = sum(d$label_main), n_clusters = clusters,
             term = names(beta), odds_ratio = exp(beta), ci95_lower = exp(beta - critical * se),
             ci95_upper = exp(beta + critical * se), coefficient_vif = vif,
             rank = fit$rank, converged = fit$converged, row.names = NULL)
}

spearman_ci <- function(d, feature, repetitions = 499L) {
  d <- d[complete.cases(d[c(feature, "review_score")]), ]
  value <- d[[feature]]
  stars <- d$review_score
  clusters <- split(seq_len(nrow(d)), d$cluster_id)
  boot <- replicate(repetitions, {
    indices <- unlist(sample(clusters, replace = TRUE), use.names = FALSE)
    cor(value[indices], stars[indices], method = "spearman")
  })
  limits <- quantile(boot, c(.025, .975), names = FALSE)
  data.frame(feature = feature, n_observed = nrow(d), n_clusters = length(clusters),
             spearman_rho = cor(value, stars, method = "spearman"),
             ci95_lower = limits[1], ci95_upper = limits[2], bootstrap_reps = repetitions)
}

audits <- lapply(split(x, x$scenario), audit_scenario)
for (name in names(audits[[1]])) {
  write_table(paste0("selection_", name), lapply(audits, `[[`, name))
}

primary <- x[x$scenario == "primary", ]
labeled <- primary[primary$selection_group == "S_A", ]
labeled$log2_price_plus_one <- log2(1 + labeled$total_price)
labeled$log2_freight_plus_one <- log2(1 + labeled$total_freight)
labeled$delivery_weeks <- labeled$delivery_days / 7
labeled$state_group <- relevel(factor(ifelse(labeled$customer_state %in% c("SP", "RJ", "MG", "PR", "RS"),
                                           labeled$customer_state, "Other")), "SP")
labeled$state_group[is.na(labeled$customer_state)] <- NA
labeled$purchase_month <- factor(labeled$purchase_month)
formula_a <- label_main ~ log2_price_plus_one + log2_freight_plus_one + item_count + multi_seller + state_group + purchase_month
formula_b <- update(formula_a, . ~ . + delivery_weeks)
complete_a <- labeled[complete.cases(labeled[all.vars(formula_a)]), ]
matched <- complete_a[complete_a$eligible_b & !is.na(complete_a$delivery_weeks), ]
models <- list(fit_association(complete_a, formula_a, "R_A", "S_A", nrow(labeled)),
               fit_association(matched, formula_a, "R_A", "S_B", sum(labeled$eligible_b)),
               fit_association(matched, formula_b, "R_B", "S_B", sum(labeled$eligible_b)))
model_slices <- c("test_S_A", "test_S_B", "test_S_B")
write_table("glm_associations", Map(with_provenance, models, slice = model_slices, MoreArgs = list(d = primary)))
tests <- list(spearman_ci(labeled, "total_price"), spearman_ci(labeled, "total_freight"),
              spearman_ci(labeled[labeled$eligible_b, ], "delivery_days"))
test_slices <- c("test_S_A", "test_S_A", "test_S_B")
write_table("spearman_associations", Map(with_provenance, tests, slice = test_slices, MoreArgs = list(d = primary)))

png(file.path(out, "selection_distributions.png"), width = 1440, height = 660, res = 135)
par(mfrow = c(1, 2), mar = c(7.2, 4.5, 4, 0.8), oma = c(2.6, 0, 0, 0))
counts <- table(factor(primary$selection_group, levels = dispositions))
colors <- c("#137C77", "#5D859F", "#E1A458", "#AE7C95", "#9BA3A9")
display_groups <- c("Labeled", "No review in H", "Delivery after H", "Unknown time", "Right-censored")
positions <- barplot(counts, names.arg = display_groups, col = colors, las = 2, cex.names = .78,
                     ylim = c(0, max(counts) * 1.12), main = "Orders by selection group", ylab = "Orders")
text(positions, counts, format(counts, big.mark = ","), pos = 3, cex = .75)
data <- primary[primary$matured, ]
scores <- split(data$xgb_calibrated, factor(data$selection_group, levels = groups))
boxplot(scores, names = display_groups[1:4], col = colors[1:4], las = 2, cex.axis = .75,
        main = "Frozen XGBoost score by group", ylab = "Calibrated score")
mtext(sprintf("test | H = %d days | observation proxy %s | retrospective", primary$horizon_days[1], primary$t_eval[1]),
      side = 1, outer = TRUE, line = 1.1, cex = .8)
mtext(sprintf("%s | %s | %s", args[3], args[4], dates), side = 1, outer = TRUE, line = .05, cex = .75)
invisible(dev.off())
capture.output(sessionInfo(), file = file.path(out, "sessionInfo.txt"))
