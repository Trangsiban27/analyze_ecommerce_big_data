# Descriptive statistics and exploratory figures for Olist delivered orders.

args_all <- commandArgs(trailingOnly = FALSE)
file_arg <- grep("^--file=", args_all, value = TRUE)
script_dir <- if (length(file_arg) > 0L) dirname(normalizePath(sub("^--file=", "", file_arg[1]))) else "03_r_analysis"
source(file.path(script_dir, "common.R"))

opts <- parse_cli_args()
df <- load_order_features(opts)
dirs <- ensure_output_dirs(opts$out_dir)

message("[descriptive.R] Loaded ", nrow(df), " rows x ", ncol(df), " columns")

# 1. Numeric summary
numeric_vars <- intersect(
  c(
    "total_price", "total_freight", "freight_ratio", "order_total_value",
    "item_count", "seller_count", "max_distance_km", "est_days",
    "delivery_days", "delay_days", "max_installments", "review_score"
  ),
  names(df)
)

num_rows <- lapply(numeric_vars, function(v) {
  x <- df[[v]]
  n_total <- length(x)
  n_miss <- sum(is.na(x))
  xv <- x[!is.na(x)]
  qs <- quantile(xv, probs = c(0.01, 0.25, 0.50, 0.75, 0.99), names = FALSE)
  data.frame(
    variable = v,
    n_non_null = length(xv),
    n_missing = n_miss,
    missing_pct = round(100.0 * n_miss / n_total, 4),
    mean = mean(xv),
    sd = sd(xv),
    min = min(xv),
    p01 = qs[1],
    q25 = qs[2],
    median = qs[3],
    q75 = qs[4],
    p99 = qs[5],
    max = max(xv),
    iqr = qs[4] - qs[2],
    stringsAsFactors = FALSE
  )
})
numeric_summary <- do.call(rbind, num_rows)
write_tidy_output(numeric_summary, "descriptive_numeric_summary", opts$out_dir)

# 2. Review score distribution
rev_df <- df[!is.na(df$review_score), ]
rev_tab <- as.data.frame(table(review_score = rev_df$review_score), stringsAsFactors = FALSE)
rev_tab$review_score <- as.integer(as.character(rev_tab$review_score))
rev_tab$count <- as.integer(rev_tab$Freq)
rev_tab$Freq <- NULL
rev_tab$share_pct <- round(100.0 * rev_tab$count / nrow(rev_df), 4)
rev_tab <- rev_tab[order(rev_tab$review_score), ]
write_tidy_output(rev_tab, "descriptive_review_distribution", opts$out_dir)

# 3. Group summary helper
summarize_group <- function(sub_df, group_col) {
  vals <- as.character(sub_df[[group_col]])
  keep <- !is.na(vals)
  sub_df <- sub_df[keep, , drop = FALSE]
  vals <- vals[keep]
  groups <- split(seq_len(nrow(sub_df)), vals)
  rows <- lapply(names(groups), function(g) {
    idx <- groups[[g]]
    d <- sub_df[idx, , drop = FALSE]
    rev <- d$review_score[!is.na(d$review_score)]
    m1 <- d$low_score_m1[!is.na(d$low_score_m1)]
    m0 <- d$low_score_m0[!is.na(d$low_score_m0)]
    deliv <- d$delivery_days[!is.na(d$delivery_days)]
    delay <- d$delay_days[!is.na(d$delay_days)]
    late <- d$is_late[!is.na(d$is_late)]
    dist <- d$max_distance_km[!is.na(d$max_distance_km)]
    data.frame(
      group = g,
      order_count = nrow(d),
      share_pct = round(100.0 * nrow(d) / nrow(sub_df), 4),
      reviewed_count = length(rev),
      mean_review_score = if (length(rev) > 0L) mean(rev) else NA_real_,
      median_review_score = if (length(rev) > 0L) median(rev) else NA_real_,
      low_score_m1_rate_pct = if (length(m1) > 0L) 100.0 * mean(m1) else NA_real_,
      low_score_m0_rate_pct = if (length(m0) > 0L) 100.0 * mean(m0) else NA_real_,
      late_rate_pct = if (length(late) > 0L) 100.0 * mean(late) else NA_real_,
      mean_delivery_days = if (length(deliv) > 0L) mean(deliv) else NA_real_,
      median_delay_days = if (length(delay) > 0L) median(delay) else NA_real_,
      mean_distance_km = if (length(dist) > 0L) mean(dist) else NA_real_,
      mean_total_price = mean(d$total_price, na.rm = TRUE),
      mean_total_freight = mean(d$total_freight, na.rm = TRUE),
      stringsAsFactors = FALSE
    )
  })
  out <- do.call(rbind, rows)
  names(out)[1] <- group_col
  out
}

by_delivery <- summarize_group(df, "delivery_status")
write_tidy_output(by_delivery, "descriptive_by_delivery_status", opts$out_dir)

by_state_match <- summarize_group(df, "state_match")
write_tidy_output(by_state_match, "descriptive_by_state_match", opts$out_dir)

by_dist <- summarize_group(df, "distance_band")
by_dist$distance_band <- factor(by_dist$distance_band, levels = levels(df$distance_band))
by_dist <- by_dist[order(by_dist$distance_band), ]
by_dist$distance_band <- as.character(by_dist$distance_band)
write_tidy_output(by_dist, "descriptive_by_distance_band", opts$out_dir)

by_delay_band <- summarize_group(df, "delay_band")
by_delay_band$delay_band <- factor(by_delay_band$delay_band, levels = levels(df$delay_band))
by_delay_band <- by_delay_band[order(by_delay_band$delay_band), ]
by_delay_band$delay_band <- as.character(by_delay_band$delay_band)
write_tidy_output(by_delay_band, "descriptive_by_delay_band", opts$out_dir)

by_payment <- summarize_group(df, "main_payment_method")
by_payment <- by_payment[order(-by_payment$order_count), ]
write_tidy_output(by_payment, "descriptive_by_payment", opts$out_dir)

by_state <- summarize_group(df, "customer_state")
by_state <- by_state[order(-by_state$order_count), ]
write_tidy_output(head(by_state, 15L), "descriptive_by_state_top15", opts$out_dir)

by_cat <- summarize_group(df[!is.na(df$most_expensive_item_category), ], "most_expensive_item_category")
by_cat <- by_cat[by_cat$order_count >= 100L, ]
by_cat <- by_cat[order(-by_cat$low_score_m1_rate_pct, -by_cat$order_count), ]
write_tidy_output(head(by_cat, 15L), "descriptive_by_category_top15_low_rate", opts$out_dir)

# Overall metadata JSON
overview_meta <- list(
  total_orders = nrow(df),
  reviewed_orders = nrow(rev_df),
  missing_review_orders = nrow(df) - nrow(rev_df),
  low_score_m1_rate_pct = round(100.0 * mean(df$low_score_m1, na.rm = TRUE), 4),
  low_score_m0_rate_pct = round(100.0 * mean(df$low_score_m0, na.rm = TRUE), 4),
  late_rate_pct = round(100.0 * mean(df$is_late, na.rm = TRUE), 4),
  same_state_rate_pct = round(100.0 * mean(df$same_state_flag, na.rm = TRUE), 4)
)
write_json_output(overview_meta, "descriptive_overview", opts$out_dir)

# 4. PNG Figures (ggplot2 if available, base R fallback)
has_ggplot2 <- requireNamespace("ggplot2", quietly = TRUE)

# Figure 1: Review Score Distribution
fig1_path <- file.path(dirs$figures, "fig_review_score_distribution.png")
if (has_ggplot2) {
  p1 <- ggplot2::ggplot(rev_tab, ggplot2::aes(x = factor(review_score), y = count)) +
    ggplot2::geom_col(fill = "#2563eb", width = 0.65) +
    ggplot2::geom_text(
      ggplot2::aes(label = sprintf("%.1f%%", share_pct)),
      vjust = -0.4, size = 3.6
    ) +
    ggplot2::labs(
      title = "Distribution of Olist Order Review Scores",
      x = "Review Score (1 = Lowest, 5 = Highest)",
      y = "Number of Delivered Orders"
    ) +
    ggplot2::theme_minimal(base_size = 12)
  ggplot2::ggsave(fig1_path, p1, width = 8.5, height = 5.2, dpi = 140)
} else {
  png(fig1_path, width = 1000, height = 620, res = 130)
  par(mar = c(5, 5, 4, 2))
  bp <- barplot(
    rev_tab$count,
    names.arg = rev_tab$review_score,
    col = c("#dc2626", "#f97316", "#eab308", "#22c55e", "#2563eb"),
    ylim = c(0, max(rev_tab$count) * 1.15),
    main = "Distribution of Olist Order Review Scores",
    xlab = "Review Score (1 = Lowest, 5 = Highest)",
    ylab = "Number of Delivered Orders"
  )
  text(bp, rev_tab$count, labels = sprintf("%.1f%%", rev_tab$share_pct), pos = 3, cex = 0.9)
  grid(nx = NA, ny = NULL, lty = "dotted")
  dev.off()
}

# Figure 2: Delay Band vs Low Score Rate & Mean Review
fig2_path <- file.path(dirs$figures, "fig_delivery_delay_vs_review.png")
if (has_ggplot2) {
  p2 <- ggplot2::ggplot(
    by_delay_band,
    ggplot2::aes(x = factor(delay_band, levels = levels(df$delay_band)), y = low_score_m1_rate_pct)
  ) +
    ggplot2::geom_col(fill = "#dc2626", width = 0.6) +
    ggplot2::geom_text(
      ggplot2::aes(label = sprintf("%.1f%%", low_score_m1_rate_pct)),
      vjust = -0.4, size = 3.6
    ) +
    ggplot2::labs(
      title = "Low Review Score Rate (1-2 Stars) by Delivery Delay Band",
      x = "Delivery Delay vs Estimated Date",
      y = "Low Review Rate (%)"
    ) +
    ggplot2::theme_minimal(base_size = 12)
  ggplot2::ggsave(fig2_path, p2, width = 8.8, height = 5.2, dpi = 140)
} else {
  png(fig2_path, width = 1020, height = 620, res = 130)
  par(mar = c(5, 5, 4, 2))
  bp <- barplot(
    by_delay_band$low_score_m1_rate_pct,
    names.arg = by_delay_band$delay_band,
    col = c("#16a34a", "#f59e0b", "#ea580c", "#dc2626"),
    ylim = c(0, max(by_delay_band$low_score_m1_rate_pct, na.rm = TRUE) * 1.18),
    main = "Low Review Score Rate (1-2 Stars) by Delivery Delay Band",
    xlab = "Delivery Delay Band",
    ylab = "Low Review Rate (%)"
  )
  text(
    bp,
    by_delay_band$low_score_m1_rate_pct,
    labels = sprintf("%.1f%%\n(n=%s)", by_delay_band$low_score_m1_rate_pct, format(by_delay_band$reviewed_count, big.mark = ",")),
    pos = 3, cex = 0.82
  )
  grid(nx = NA, ny = NULL, lty = "dotted")
  dev.off()
}

# Figure 3: Distance Band vs Late Rate & Mean Review Score
fig3_path <- file.path(dirs$figures, "fig_distance_band_review_late.png")
if (has_ggplot2) {
  p3 <- ggplot2::ggplot(
    by_dist,
    ggplot2::aes(x = factor(distance_band, levels = levels(df$distance_band)), y = late_rate_pct)
  ) +
    ggplot2::geom_col(fill = "#0284c7", width = 0.6) +
    ggplot2::geom_text(
      ggplot2::aes(label = sprintf("%.1f%%", late_rate_pct)),
      vjust = -0.4, size = 3.5
    ) +
    ggplot2::labs(
      title = "Late Delivery Rate Across Seller-to-Buyer Distance Bands",
      x = "Max Haversine Distance Band",
      y = "Late Delivery Rate (%)"
    ) +
    ggplot2::theme_minimal(base_size = 12)
  ggplot2::ggsave(fig3_path, p3, width = 8.8, height = 5.2, dpi = 140)
} else {
  png(fig3_path, width = 1020, height = 620, res = 130)
  par(mar = c(5, 5, 4, 2))
  bp <- barplot(
    by_dist$late_rate_pct,
    names.arg = by_dist$distance_band,
    col = "#0284c7",
    ylim = c(0, max(by_dist$late_rate_pct, na.rm = TRUE) * 1.2),
    main = "Late Delivery Rate Across Seller-to-Buyer Distance Bands",
    xlab = "Max Haversine Distance Band",
    ylab = "Late Delivery Rate (%)"
  )
  text(
    bp,
    by_dist$late_rate_pct,
    labels = sprintf("%.1f%%\n(avg %.2f★)", by_dist$late_rate_pct, by_dist$mean_review_score),
    pos = 3, cex = 0.8
  )
  grid(nx = NA, ny = NULL, lty = "dotted")
  dev.off()
}

message("[descriptive.R] Completed successfully.")
