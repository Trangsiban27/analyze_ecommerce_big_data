# Explanatory statistical models comparing Scenario A (pre-delivery) vs Scenario B (post-delivery):
# 1) Binary Logistic Regression (glm binomial) on low_score_m1 (1-2 vs 3-5) and low_score_m0 (1-2 vs 4-5)
#    with Odds Ratios, 95% Wald CIs, VIF/GVIF, ROC AUC, McFadden & Nagelkerke pseudo-R2
# 2) Ordinal Logistic Regression (MASS::polr) on 5-level ordered review_score
#    with proportional Odds Ratios, 95% Wald CIs, AIC, BIC, McFadden/Nagelkerke pseudo-R2, and LRT

args_all <- commandArgs(trailingOnly = FALSE)
file_arg <- grep("^--file=", args_all, value = TRUE)
script_dir <- if (length(file_arg) > 0L) dirname(normalizePath(sub("^--file=", "", file_arg[1]))) else "03_r_analysis"
source(file.path(script_dir, "common.R"))

opts <- parse_cli_args()
df <- load_order_features(opts)
dirs <- ensure_output_dirs(opts$out_dir)

# Build complete-case modeling dataset shared across Scenario A and B so AIC/LRT comparisons are strictly valid
df$category_grouped <- group_rare_char(df$most_expensive_item_category, min_count = 100L, other_label = "other")
df$state_grouped <- group_rare_char(df$customer_state, min_count = 100L, other_label = "other")
df$payment_grouped <- group_rare_char(df$main_payment_method, min_count = 100L, other_label = "other")

df$log1p_total_price <- log1p(pmax(0, df$total_price))
df$log1p_total_freight <- log1p(pmax(0, df$total_freight))
df$log1p_max_distance_km <- log1p(pmax(0, df$max_distance_km))

model_vars <- c(
  "review_score", "low_score_m1", "low_score_m0",
  "item_count", "seller_count", "log1p_total_price", "log1p_total_freight",
  "freight_ratio", "log1p_max_distance_km", "est_days", "same_state_flag",
  "max_installments", "is_late", "delay_days",
  "state_grouped", "category_grouped", "payment_grouped"
)
# Keep common complete cases across Scenario A and B (excluding low_score_m0 which is NA for 3-star)
req_complete <- setdiff(model_vars, "low_score_m0")
cc_mask <- complete.cases(df[, req_complete, drop = FALSE])
mdf <- df[cc_mask, , drop = FALSE]
message("[explanatory_models.R] Complete-case sample N = ", nrow(mdf), " (from ", nrow(df), " orders)")

set_ref <- function(vec, preferred) {
  f <- droplevels(factor(vec))
  if (preferred %in% levels(f)) {
    relevel(f, ref = preferred)
  } else {
    top_lvl <- names(sort(table(f), decreasing = TRUE))[1L]
    relevel(f, ref = top_lvl)
  }
}

mdf$state_grouped <- set_ref(mdf$state_grouped, "SP")
mdf$payment_grouped <- set_ref(mdf$payment_grouped, "credit_card")
mdf$category_grouped <- set_ref(mdf$category_grouped, "bed_bath_table")
mdf$review_ordered <- ordered(as.integer(mdf$review_score), levels = c(1L, 2L, 3L, 4L, 5L))

rhs_A <- paste(
  "item_count + seller_count + log1p_total_price + log1p_total_freight +",
  "freight_ratio + log1p_max_distance_km + est_days + same_state_flag +",
  "max_installments + payment_grouped + state_grouped + category_grouped"
)
# Scenario B adds unexpected lateness (is_late) + delay magnitude (delay_days).
# Note: delivery_days is omitted alongside est_days + delay_days to avoid exact linear collinearity (delivery_days ~= est_days + delay_days).
rhs_B <- paste(rhs_A, "+ is_late + delay_days")

extract_glm_or <- function(fit, scenario_label, target_label) {
  sm <- summary(fit)$coefficients
  est <- sm[, "Estimate"]
  se <- sm[, "Std. Error"]
  z <- sm[, "z value"]
  p <- sm[, "Pr(>|z|)"]
  ci_lo <- est - 1.96 * se
  ci_hi <- est + 1.96 * se
  data.frame(
    model_family = "logistic_glm",
    target = target_label,
    scenario = scenario_label,
    term = rownames(sm),
    estimate = unname(est),
    std_error = unname(se),
    z_value = unname(z),
    p_value = unname(p),
    odds_ratio = unname(exp(est)),
    or_ci_low_95 = unname(exp(ci_lo)),
    or_ci_high_95 = unname(exp(ci_hi)),
    significant_005 = unname(p < 0.05),
    stringsAsFactors = FALSE
  )
}

compute_pseudo_r2 <- function(ll_model, ll_null, n_obs) {
  mcfadden <- if (requireNamespace("DescTools", quietly = TRUE)) NULL else (1.0 - ll_model / ll_null)
  if (is.null(mcfadden)) mcfadden <- 1.0 - ll_model / ll_null
  cox_snell <- 1.0 - exp((2.0 / n_obs) * (ll_null - ll_model))
  nagelkerke <- cox_snell / (1.0 - exp((2.0 / n_obs) * ll_null))
  list(mcfadden = mcfadden, nagelkerke = nagelkerke)
}

# ---------------------------------------------------------------------------
# 1. Binary Logistic Regression (M1: 1-2 vs 3-5)
# ---------------------------------------------------------------------------
f_m1_null <- as.formula("low_score_m1 ~ 1")
f_m1_A <- as.formula(paste("low_score_m1 ~", rhs_A))
f_m1_B <- as.formula(paste("low_score_m1 ~", rhs_B))

glm_m1_null <- glm(f_m1_null, data = mdf, family = binomial())
glm_m1_A <- glm(f_m1_A, data = mdf, family = binomial())
glm_m1_B <- glm(f_m1_B, data = mdf, family = binomial())

or_m1_A <- extract_glm_or(glm_m1_A, "A", "low_score_m1")
or_m1_B <- extract_glm_or(glm_m1_B, "B", "low_score_m1")
write_tidy_output(or_m1_A, "explanatory_logit_m1_scenario_a_or", opts$out_dir)
write_tidy_output(or_m1_B, "explanatory_logit_m1_scenario_b_or", opts$out_dir)

vif_A <- compute_gvif_table(glm_m1_A)
vif_A$scenario <- "A"
vif_B <- compute_gvif_table(glm_m1_B)
vif_B$scenario <- "B"
vif_all <- rbind(vif_A, vif_B)
write_tidy_output(vif_all, "explanatory_logit_vif", opts$out_dir)

# ---------------------------------------------------------------------------
# 2. Binary Logistic Regression (M0 sensitivity: 1-2 vs 4-5, excluding 3-star)
# ---------------------------------------------------------------------------
mdf_m0 <- mdf[!is.na(mdf$low_score_m0), , drop = FALSE]
mdf_m0$state_grouped <- droplevels(mdf_m0$state_grouped)
mdf_m0$payment_grouped <- droplevels(mdf_m0$payment_grouped)
mdf_m0$category_grouped <- droplevels(mdf_m0$category_grouped)

glm_m0_null <- glm(low_score_m0 ~ 1, data = mdf_m0, family = binomial())
glm_m0_A <- glm(as.formula(paste("low_score_m0 ~", rhs_A)), data = mdf_m0, family = binomial())
glm_m0_B <- glm(as.formula(paste("low_score_m0 ~", rhs_B)), data = mdf_m0, family = binomial())

# ---------------------------------------------------------------------------
# 3. Ordinal Logistic Regression (MASS::polr on 5-level review_score)
# ---------------------------------------------------------------------------
f_polr_A <- as.formula(paste("review_ordered ~", rhs_A))
f_polr_B <- as.formula(paste("review_ordered ~", rhs_B))

polr_null <- MASS::polr(review_ordered ~ 1, data = mdf, Hess = TRUE, method = "logistic")
polr_A <- MASS::polr(f_polr_A, data = mdf, Hess = TRUE, method = "logistic", control = list(maxit = 300))
polr_B <- MASS::polr(f_polr_B, data = mdf, Hess = TRUE, method = "logistic", control = list(maxit = 300))

extract_polr_or <- function(fit, scenario_label) {
  sm <- summary(fit)$coefficients
  beta_names <- names(coef(fit))
  sub_sm <- sm[beta_names, , drop = FALSE]
  est <- sub_sm[, "Value"]
  se <- sub_sm[, "Std. Error"]
  tval <- sub_sm[, "t value"]
  pval <- 2.0 * pnorm(-abs(tval))
  ci_lo <- est - 1.96 * se
  ci_hi <- est + 1.96 * se
  data.frame(
    model_family = "ordinal_polr",
    target = "review_score_5level",
    scenario = scenario_label,
    term = beta_names,
    estimate = unname(est),
    std_error = unname(se),
    t_value = unname(tval),
    p_value = unname(pval),
    odds_ratio = unname(exp(est)),
    or_ci_low_95 = unname(exp(ci_lo)),
    or_ci_high_95 = unname(exp(ci_hi)),
    significant_005 = unname(pval < 0.05),
    stringsAsFactors = FALSE
  )
}

polr_or_A <- extract_polr_or(polr_A, "A")
polr_or_B <- extract_polr_or(polr_B, "B")
write_tidy_output(polr_or_A, "explanatory_polr_scenario_a_or", opts$out_dir)
write_tidy_output(polr_or_B, "explanatory_polr_scenario_b_or", opts$out_dir)

# ---------------------------------------------------------------------------
# 4. Scenario A vs Scenario B Model Comparison Table
# ---------------------------------------------------------------------------
summarize_comparison <- function(family, target, scenario, fit, fit_null, fit_A = NULL, y_vec = NULL) {
  ll <- as.numeric(logLik(fit))
  ll_null <- as.numeric(logLik(fit_null))
  n_obs <- nobs(fit)
  df_mod <- attr(logLik(fit), "df")
  r2 <- compute_pseudo_r2(ll, ll_null, n_obs)
  auc_val <- if (!is.null(y_vec)) compute_roc_auc(y_vec, fitted(fit)) else NA_real_

  delta_aic <- NA_real_
  lrt_chi2 <- NA_real_
  lrt_df <- NA_integer_
  lrt_p <- NA_real_
  if (!is.null(fit_A)) {
    ll_A <- as.numeric(logLik(fit_A))
    df_A <- attr(logLik(fit_A), "df")
    delta_aic <- AIC(fit) - AIC(fit_A)
    lrt_chi2 <- max(0.0, 2.0 * (ll - ll_A))
    lrt_df <- as.integer(df_mod - df_A)
    lrt_p <- if (lrt_df > 0L) pchisq(lrt_chi2, df = lrt_df, lower.tail = FALSE) else NA_real_
  }

  data.frame(
    model_family = family,
    target = target,
    scenario = scenario,
    n_obs = as.integer(n_obs),
    df_model = as.integer(df_mod),
    log_lik = ll,
    aic = AIC(fit),
    bic = BIC(fit),
    mcfadden_r2 = r2$mcfadden,
    nagelkerke_r2 = r2$nagelkerke,
    roc_auc = auc_val,
    delta_aic_vs_A = delta_aic,
    lrt_chi2_vs_A = lrt_chi2,
    lrt_df_vs_A = lrt_df,
    lrt_p_value_vs_A = lrt_p,
    converged = if (family == "logistic_glm") isTRUE(fit$converged) else (fit$convergence == 0L),
    stringsAsFactors = FALSE
  )
}

comp_df <- rbind(
  summarize_comparison("logistic_glm", "low_score_m1", "A", glm_m1_A, glm_m1_null, NULL, mdf$low_score_m1),
  summarize_comparison("logistic_glm", "low_score_m1", "B", glm_m1_B, glm_m1_null, glm_m1_A, mdf$low_score_m1),
  summarize_comparison("logistic_glm", "low_score_m0", "A", glm_m0_A, glm_m0_null, NULL, mdf_m0$low_score_m0),
  summarize_comparison("logistic_glm", "low_score_m0", "B", glm_m0_B, glm_m0_null, glm_m0_A, mdf_m0$low_score_m0),
  summarize_comparison("ordinal_polr", "review_score_5level", "A", polr_A, polr_null, NULL, NULL),
  summarize_comparison("ordinal_polr", "review_score_5level", "B", polr_B, polr_null, polr_A, NULL)
)
write_tidy_output(comp_df, "explanatory_model_comparison", opts$out_dir)

# ---------------------------------------------------------------------------
# 5. Figures
# ---------------------------------------------------------------------------
has_ggplot2 <- requireNamespace("ggplot2", quietly = TRUE)

key_terms <- c(
  "is_late", "delay_days", "est_days", "same_state_flag",
  "seller_count", "item_count", "freight_ratio",
  "log1p_max_distance_km", "log1p_total_freight", "log1p_total_price",
  "max_installments"
)
plot_or <- or_m1_B[or_m1_B$term %in% key_terms, ]
plot_or <- plot_or[order(plot_or$odds_ratio), ]

fig_or <- file.path(dirs$figures, "fig_logit_odds_ratios_scenario_b.png")
if (has_ggplot2) {
  plot_or$term <- factor(plot_or$term, levels = plot_or$term)
  p_or <- ggplot2::ggplot(plot_or, ggplot2::aes(x = term, y = odds_ratio)) +
    ggplot2::geom_hline(yintercept = 1.0, linetype = "dashed", color = "#64748b") +
    ggplot2::geom_errorbar(
      ggplot2::aes(ymin = or_ci_low_95, ymax = or_ci_high_95),
      width = 0.25, color = "#1e293b"
    ) +
    ggplot2::geom_point(size = 3, color = "#dc2626") +
    ggplot2::coord_flip() +
    ggplot2::scale_y_log10() +
    ggplot2::labs(
      title = "Logistic Regression Odds Ratios for Low Review Score (Scenario B, M1)",
      x = "Covariate",
      y = "Odds Ratio (95% CI, log scale)"
    ) +
    ggplot2::theme_minimal(base_size = 12)
  ggplot2::ggsave(fig_or, p_or, width = 8.8, height = 5.5, dpi = 140)
} else {
  png(fig_or, width = 1040, height = 650, res = 130)
  par(mar = c(5, 12, 4, 3))
  y_pos <- seq_len(nrow(plot_or))
  xlim <- range(c(plot_or$or_ci_low_95, plot_or$or_ci_high_95, 1.0))
  plot(
    plot_or$odds_ratio, y_pos,
    log = "x", xlim = xlim, ylim = c(0.5, nrow(plot_or) + 0.5),
    yaxt = "n", pch = 19, col = "#dc2626", cex = 1.2,
    main = "Logistic Regression Odds Ratios (Scenario B, low_score_m1)",
    xlab = "Odds Ratio (95% CI, log scale)", ylab = ""
  )
  axis(2, at = y_pos, labels = plot_or$term, las = 1)
  segments(plot_or$or_ci_low_95, y_pos, plot_or$or_ci_high_95, y_pos, col = "#1e293b", lwd = 1.8)
  abline(v = 1.0, lty = 2, col = "#64748b")
  grid(nx = NULL, ny = TRUE, lty = "dotted")
  dev.off()
}

fig_comp <- file.path(dirs$figures, "fig_scenario_a_vs_b_fit.png")
comp_sub <- comp_df[comp_df$target != "low_score_m0", ]
comp_sub$label <- paste(comp_sub$model_family, "Scen", comp_sub$scenario)
if (has_ggplot2) {
  p_cmp <- ggplot2::ggplot(comp_sub, ggplot2::aes(x = label, y = mcfadden_r2, fill = scenario)) +
    ggplot2::geom_col(width = 0.55) +
    ggplot2::geom_text(
      ggplot2::aes(label = sprintf("R2=%.4f\nAIC=%.0f", mcfadden_r2, aic)),
      vjust = -0.25, size = 3.2
    ) +
    ggplot2::labs(
      title = "Explanatory Power: Scenario A (Pre-Delivery) vs Scenario B (Post-Delivery)",
      x = "Model & Scenario",
      y = "McFadden Pseudo-R2"
    ) +
    ggplot2::theme_minimal(base_size = 12)
  ggplot2::ggsave(fig_comp, p_cmp, width = 8.5, height = 5.2, dpi = 140)
} else {
  png(fig_comp, width = 1000, height = 620, res = 130)
  par(mar = c(6, 5, 4, 2))
  bp <- barplot(
    comp_sub$mcfadden_r2,
    names.arg = comp_sub$label,
    col = ifelse(comp_sub$scenario == "A", "#2563eb", "#dc2626"),
    ylim = c(0, max(comp_sub$mcfadden_r2) * 1.25),
    main = "Explanatory Power: Scenario A vs Scenario B (McFadden Pseudo-R2)",
    ylab = "McFadden Pseudo-R2"
  )
  text(
    bp,
    comp_sub$mcfadden_r2,
    labels = sprintf("R2=%.4f\nAIC=%.0f", comp_sub$mcfadden_r2, comp_sub$aic),
    pos = 3, cex = 0.85
  )
  grid(nx = NA, ny = NULL, lty = "dotted")
  dev.off()
}

message("[explanatory_models.R] Completed successfully.")
