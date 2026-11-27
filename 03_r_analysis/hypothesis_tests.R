# Non-parametric & categorical hypothesis tests:
# - Spearman rank correlations
# - Mann-Whitney U + tie-adjusted rank-biserial/r effect size
# - Kruskal-Wallis + epsilon-squared + Dunn's post-hoc test (Holm adjusted)
# - Pearson Chi-square + Cramer's V

args_all <- commandArgs(trailingOnly = FALSE)
file_arg <- grep("^--file=", args_all, value = TRUE)
script_dir <- if (length(file_arg) > 0L) dirname(normalizePath(sub("^--file=", "", file_arg[1]))) else "03_r_analysis"
source(file.path(script_dir, "common.R"))

opts <- parse_cli_args()
df <- load_order_features(opts)
dirs <- ensure_output_dirs(opts$out_dir)

message("[hypothesis_tests.R] Running tests on ", nrow(df), " orders")

# ---------------------------------------------------------------------------
# 1. Spearman Rank Correlations
# ---------------------------------------------------------------------------
spearman_pairs <- list(
  c("delay_days", "review_score"),
  c("delivery_days", "review_score"),
  c("est_days", "review_score"),
  c("max_distance_km", "review_score"),
  c("max_distance_km", "delivery_days"),
  c("total_freight", "review_score"),
  c("freight_ratio", "review_score"),
  c("total_price", "review_score"),
  c("item_count", "review_score"),
  c("seller_count", "review_score"),
  c("max_installments", "review_score")
)

spearman_rows <- lapply(spearman_pairs, function(pair) {
  vx <- pair[1]
  vy <- pair[2]
  ok <- !is.na(df[[vx]]) & !is.na(df[[vy]])
  x <- df[[vx]][ok]
  y <- df[[vy]][ok]
  ct <- suppressWarnings(cor.test(x, y, method = "spearman", exact = FALSE))
  data.frame(
    var_x = vx,
    var_y = vy,
    n = length(x),
    rho = unname(as.numeric(ct$estimate)),
    statistic_S = unname(as.numeric(ct$statistic)),
    p_value = as.numeric(ct$p.value),
    stringsAsFactors = FALSE
  )
})
spearman_df <- do.call(rbind, spearman_rows)
spearman_df$p_adj_holm <- p.adjust(spearman_df$p_value, method = "holm")
spearman_df$significant_005 <- spearman_df$p_adj_holm < 0.05
write_tidy_output(spearman_df, "hypothesis_spearman_correlations", opts$out_dir)

# ---------------------------------------------------------------------------
# 2. Mann-Whitney U + r = |Z| / sqrt(N)
# ---------------------------------------------------------------------------
run_mann_whitney <- function(sub_df, outcome_col, group_col) {
  ok <- !is.na(sub_df[[outcome_col]]) & !is.na(sub_df[[group_col]])
  x <- as.numeric(sub_df[[outcome_col]][ok])
  g <- as.character(sub_df[[group_col]][ok])
  lvls <- sort(unique(g))
  if (length(lvls) != 2L) stop("Mann-Whitney requires exactly 2 levels for ", group_col)

  g1 <- lvls[1]
  g2 <- lvls[2]
  x1 <- x[g == g1]
  x2 <- x[g == g2]

  wt <- suppressWarnings(wilcox.test(x1, x2, exact = FALSE, correct = TRUE))

  if (requireNamespace("rstatix", quietly = TRUE)) {
    tmp <- data.frame(val = x, grp = factor(g, levels = c(g1, g2)))
    eff <- rstatix::wilcox_effsize(tmp, val ~ grp)
    r_val <- as.numeric(eff$effsize[1])
  } else {
    r_val <- NA_real_
  }

  # Exact tie-adjusted asymptotic Z using double precision (prevents 32-bit int overflow)
  N <- as.numeric(length(x))
  n1 <- as.numeric(length(x1))
  n2 <- as.numeric(length(x2))
  ranks <- rank(x, ties.method = "average")
  U1 <- sum(ranks[g == g1]) - n1 * (n1 + 1.0) / 2.0
  mu_u <- n1 * n2 / 2.0
  tie_counts <- as.numeric(table(x))
  tie_term <- sum(tie_counts^3 - tie_counts)
  sigma_u <- sqrt((n1 * n2 / 12.0) * ((N + 1.0) - tie_term / (N * (N - 1.0))))
  z_val <- if (sigma_u > 0) (U1 - mu_u) / sigma_u else 0.0
  if (is.na(r_val)) {
    r_val <- abs(z_val) / sqrt(N)
  }
  mag <- if (r_val < 0.1) "negligible" else if (r_val < 0.3) "small" else if (r_val < 0.5) "medium" else "large"

  data.frame(
    outcome = outcome_col,
    group_var = group_col,
    group_1 = g1,
    n_1 = length(x1),
    median_1 = median(x1),
    mean_1 = mean(x1),
    group_2 = g2,
    n_2 = length(x2),
    median_2 = median(x2),
    mean_2 = mean(x2),
    U_stat = unname(as.numeric(wt$statistic)),
    z_stat = z_val,
    r_effect_size = r_val,
    effect_magnitude = mag,
    p_value = as.numeric(wt$p.value),
    stringsAsFactors = FALSE
  )
}

mw_specs <- list(
  c("review_score", "delivery_status"),
  c("review_score", "state_match"),
  c("delivery_days", "state_match"),
  c("total_freight", "state_match"),
  c("review_score", "is_multi_item"),
  c("review_score", "is_multi_seller")
)
mw_df <- do.call(rbind, lapply(mw_specs, function(sp) run_mann_whitney(df, sp[1], sp[2])))
mw_df$p_adj_holm <- p.adjust(mw_df$p_value, method = "holm")
mw_df$significant_005 <- mw_df$p_adj_holm < 0.05
write_tidy_output(mw_df, "hypothesis_mann_whitney", opts$out_dir)

# ---------------------------------------------------------------------------
# 3. Kruskal-Wallis + epsilon^2 + Dunn's post-hoc (Holm adjusted)
# ---------------------------------------------------------------------------
run_kruskal_dunn <- function(sub_df, outcome_col, group_col) {
  ok <- !is.na(sub_df[[outcome_col]]) & !is.na(sub_df[[group_col]])
  x <- as.numeric(sub_df[[outcome_col]][ok])
  g_raw <- sub_df[[group_col]][ok]
  g <- droplevels(factor(g_raw))
  lvls <- levels(g)
  k <- length(lvls)
  N <- as.numeric(length(x))

  kt <- kruskal.test(x ~ g)
  H_stat <- unname(as.numeric(kt$statistic))
  df_k <- unname(as.integer(kt$parameter))
  eps2 <- max(0.0, (H_stat - (k - 1.0)) / (N - k))
  mag <- if (eps2 < 0.01) "negligible" else if (eps2 < 0.06) "small" else if (eps2 < 0.14) "medium" else "large"

  kw_row <- data.frame(
    outcome = outcome_col,
    group_var = group_col,
    n = length(x),
    k_groups = k,
    H_stat = H_stat,
    df = df_k,
    epsilon_squared = eps2,
    effect_magnitude = mag,
    p_value = as.numeric(kt$p.value),
    stringsAsFactors = FALSE
  )

  # Dunn post-hoc with exact tie correction and Holm adjustment
  if (requireNamespace("rstatix", quietly = TRUE)) {
    tmp <- data.frame(val = x, grp = g)
    dt <- as.data.frame(rstatix::dunn_test(tmp, val ~ grp, p.adjust.method = "holm"))
    dunn_df <- data.frame(
      outcome = outcome_col,
      group_var = group_col,
      group1 = as.character(dt$group1),
      group2 = as.character(dt$group2),
      n1 = as.integer(dt$n1),
      n2 = as.integer(dt$n2),
      z_statistic = as.numeric(dt$statistic),
      p_raw = as.numeric(dt$p),
      p_adj_holm = as.numeric(dt$p.adj),
      significant_005 = as.numeric(dt$p.adj) < 0.05,
      stringsAsFactors = FALSE
    )
  } else {
    ranks <- rank(x, ties.method = "average")
    tie_counts <- as.numeric(table(x))
    tie_adj <- sum(tie_counts^3 - tie_counts) / (12.0 * (N - 1.0))
    base_var <- (N * (N + 1.0) / 12.0) - tie_adj

    grp_n <- as.numeric(tapply(ranks, g, length))
    grp_mean_r <- as.numeric(tapply(ranks, g, mean))
    names(grp_n) <- names(grp_mean_r) <- lvls

    pairs <- combn(lvls, 2L, simplify = FALSE)
    d_rows <- lapply(pairs, function(p) {
      g1 <- p[1]
      g2 <- p[2]
      se <- sqrt(base_var * (1.0 / grp_n[g1] + 1.0 / grp_n[g2]))
      z <- if (se > 0) (grp_mean_r[g1] - grp_mean_r[g2]) / se else 0.0
      p_raw <- 2.0 * pnorm(-abs(z))
      data.frame(
        outcome = outcome_col,
        group_var = group_col,
        group1 = g1,
        group2 = g2,
        n1 = as.integer(grp_n[g1]),
        n2 = as.integer(grp_n[g2]),
        z_statistic = unname(z),
        p_raw = unname(p_raw),
        stringsAsFactors = FALSE
      )
    })
    dunn_df <- do.call(rbind, d_rows)
    dunn_df$p_adj_holm <- p.adjust(dunn_df$p_raw, method = "holm")
    dunn_df$significant_005 <- dunn_df$p_adj_holm < 0.05
  }

  list(kw = kw_row, dunn = dunn_df)
}

df_kw <- df
df_kw$customer_state_grouped <- group_rare_char(df_kw$customer_state, min_count = 500L, other_label = "other")
# Keep top 8 states + other for readable post-hoc table
top_states <- names(sort(table(df_kw$customer_state), decreasing = TRUE))[seq_len(min(8L, length(unique(df_kw$customer_state))))]
df_kw$customer_state_top8 <- ifelse(df_kw$customer_state %in% top_states, df_kw$customer_state, "other")

kw_specs <- list(
  c("review_score", "distance_band"),
  c("delivery_days", "distance_band"),
  c("review_score", "delay_band"),
  c("review_score", "main_payment_method"),
  c("review_score", "customer_state_top8")
)

kw_res <- lapply(kw_specs, function(sp) run_kruskal_dunn(df_kw, sp[1], sp[2]))
kw_df <- do.call(rbind, lapply(kw_res, `[[`, "kw"))
kw_df$p_adj_holm <- p.adjust(kw_df$p_value, method = "holm")
kw_df$significant_005 <- kw_df$p_adj_holm < 0.05
write_tidy_output(kw_df, "hypothesis_kruskal_wallis", opts$out_dir)

dunn_all_df <- do.call(rbind, lapply(kw_res, `[[`, "dunn"))
write_tidy_output(dunn_all_df, "hypothesis_dunn_posthoc", opts$out_dir)

# ---------------------------------------------------------------------------
# 4. Pearson Chi-Square + Cramer's V
# ---------------------------------------------------------------------------
run_chisquare <- function(sub_df, row_col, col_col) {
  ok <- !is.na(sub_df[[row_col]]) & !is.na(sub_df[[col_col]])
  r_vec <- as.character(sub_df[[row_col]][ok])
  c_vec <- as.character(sub_df[[col_col]][ok])
  tbl <- table(r_vec, c_vec)
  ct <- suppressWarnings(chisq.test(tbl, correct = FALSE))
  chi2 <- unname(as.numeric(ct$statistic))
  df_c <- unname(as.integer(ct$parameter))
  n_obs <- as.numeric(sum(tbl))
  min_dim <- min(nrow(tbl) - 1L, ncol(tbl) - 1L)
  if (requireNamespace("DescTools", quietly = TRUE)) {
    v <- as.numeric(DescTools::CramerV(tbl))
  } else {
    v <- if (min_dim > 0L) sqrt(chi2 / (n_obs * min_dim)) else 0.0
  }
  min_exp <- min(ct$expected)
  data.frame(
    var_row = row_col,
    var_col = col_col,
    n = as.integer(n_obs),
    n_levels_row = nrow(tbl),
    n_levels_col = ncol(tbl),
    chi2_stat = chi2,
    df = df_c,
    cramers_v = v,
    min_expected_count = min_exp,
    valid_chi2_assumption = min_exp >= 5.0,
    p_value = as.numeric(ct$p.value),
    stringsAsFactors = FALSE
  )
}

chi_specs <- list(
  c("low_score_m1", "delivery_status"),
  c("low_score_m1", "state_match"),
  c("low_score_m1", "distance_band"),
  c("low_score_m1", "delay_band"),
  c("low_score_m1", "main_payment_method"),
  c("low_score_m1", "customer_state_top8"),
  c("delivery_status", "state_match")
)
chi_df <- do.call(rbind, lapply(chi_specs, function(sp) run_chisquare(df_kw, sp[1], sp[2])))
chi_df$p_adj_holm <- p.adjust(chi_df$p_value, method = "holm")
chi_df$significant_005 <- chi_df$p_adj_holm < 0.05
write_tidy_output(chi_df, "hypothesis_chisquare", opts$out_dir)

# ---------------------------------------------------------------------------
# 5. Plots
# ---------------------------------------------------------------------------
has_ggplot2 <- requireNamespace("ggplot2", quietly = TRUE)
sp_rev <- spearman_df[spearman_df$var_y == "review_score", ]
sp_rev <- sp_rev[order(sp_rev$rho), ]

fig_sp <- file.path(dirs$figures, "fig_spearman_correlations.png")
if (has_ggplot2) {
  sp_rev$var_x <- factor(sp_rev$var_x, levels = sp_rev$var_x)
  p_sp <- ggplot2::ggplot(sp_rev, ggplot2::aes(x = var_x, y = rho, fill = rho > 0)) +
    ggplot2::geom_col(width = 0.6, show.legend = FALSE) +
    ggplot2::coord_flip() +
    ggplot2::scale_fill_manual(values = c("TRUE" = "#16a34a", "FALSE" = "#dc2626")) +
    ggplot2::labs(
      title = "Spearman Rank Correlation with Review Score",
      x = "Order Feature",
      y = "Spearman rho"
    ) +
    ggplot2::theme_minimal(base_size = 12)
  ggplot2::ggsave(fig_sp, p_sp, width = 8.5, height = 5.2, dpi = 140)
} else {
  png(fig_sp, width = 1000, height = 620, res = 130)
  par(mar = c(5, 11, 4, 3))
  cols <- ifelse(sp_rev$rho >= 0, "#16a34a", "#dc2626")
  bp <- barplot(
    sp_rev$rho,
    names.arg = sp_rev$var_x,
    horiz = TRUE,
    las = 1,
    col = cols,
    xlim = c(min(sp_rev$rho) * 1.22, max(0.05, max(sp_rev$rho) * 1.25)),
    main = "Spearman Rank Correlation with Review Score",
    xlab = "Spearman rho"
  )
  abline(v = 0, lty = 2, col = "#475569")
  text(
    sp_rev$rho,
    bp,
    labels = sprintf("%.3f", sp_rev$rho),
    pos = ifelse(sp_rev$rho >= 0, 4, 2),
    cex = 0.85
  )
  dev.off()
}

message("[hypothesis_tests.R] Completed successfully.")
