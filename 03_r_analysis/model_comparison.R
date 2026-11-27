# Statistical comparison of ML models via paired DeLong (1988) ROC-AUC tests.
#
# Uses `pROC::roc.test(..., method = "delong")` when CRAN `pROC` is available,
# and falls back to an exact base-R DeLong (1988) / Sun & Xu (2014) midrank
# structural-component covariance implementation when `pROC` is not installed.
#
# Outputs:
#   - 03_r_analysis/tables/r_model_comparison_delong.csv
#   - 03_r_analysis/tables/r_model_comparison_delong.json

args_all <- commandArgs(trailingOnly = FALSE)
file_arg <- grep("^--file=", args_all, value = TRUE)
script_dir <- if (length(file_arg) > 0L) {
  raw_script_path <- gsub("~\\+~", " ", sub("^--file=", "", file_arg[1]))
  dirname(normalizePath(raw_script_path))
} else {
  normalizePath("03_r_analysis", mustWork = FALSE)
}
source(file.path(script_dir, "common.R"))

parse_comparison_args <- function() {
  args <- commandArgs(trailingOnly = TRUE)
  project_dir <- normalizePath(file.path(script_dir, ".."), mustWork = FALSE)
  opts <- list(
    predictions_csv = Sys.getenv("OLIST_PREDICTIONS_CSV", unset = ""),
    predictions_parquet = file.path(project_dir, "04_ml", "output", "predictions.parquet"),
    out_dir = Sys.getenv("OLIST_R_OUT_DIR", unset = script_dir),
    python_bin = "",
    script_dir = script_dir,
    project_dir = project_dir
  )
  i <- 1L
  while (i <= length(args)) {
    key <- args[i]
    if (key %in% c("--predictions-csv", "--predictions-parquet", "--out-dir", "--python-bin") && i < length(args)) {
      val <- args[i + 1L]
      if (key == "--predictions-csv") opts$predictions_csv <- val
      if (key == "--predictions-parquet") opts$predictions_parquet <- val
      if (key == "--out-dir") opts$out_dir <- val
      if (key == "--python-bin") opts$python_bin <- val
      i <- i + 2L
    } else {
      i <- i + 1L
    }
  }
  opts
}

resolve_python_bin <- function(opts) {
  if (nzchar(opts$python_bin) && file.exists(opts$python_bin)) {
    return(opts$python_bin)
  }
  venv_py <- file.path(opts$project_dir, ".venv", "bin", "python")
  if (file.exists(venv_py)) {
    return(venv_py)
  }
  py3 <- Sys.which("python3")
  if (nzchar(py3)) {
    return(py3)
  }
  py <- Sys.which("python")
  if (nzchar(py)) {
    return(py)
  }
  ""
}

load_predictions_table <- function(opts) {
  read_pred_csv <- function(path) {
    message("[model_comparison.R] Reading predictions CSV: ", path)
    df <- read.csv(
      path,
      stringsAsFactors = FALSE,
      na.strings = c("", "NA", "null", "NaN"),
      colClasses = c(order_id = "character")
    )
    df
  }

  if (nzchar(opts$predictions_csv)) {
    if (!file.exists(opts$predictions_csv)) {
      stop("Predictions CSV not found: ", opts$predictions_csv)
    }
    return(read_pred_csv(opts$predictions_csv))
  }

  default_r_csv <- file.path(opts$project_dir, "04_ml", "output", "predictions_for_r.csv")
  pq_path <- opts$predictions_parquet
  if (file.exists(default_r_csv)) {
    use_cached_csv <- !file.exists(pq_path) ||
      (file.info(default_r_csv)$mtime >= file.info(pq_path)$mtime)
    if (use_cached_csv) {
      return(read_pred_csv(default_r_csv))
    }
  }

  if (!file.exists(pq_path)) {
    stop("Neither --predictions-csv nor predictions.parquet found: ", pq_path)
  }

  if (requireNamespace("arrow", quietly = TRUE)) {
    message("[model_comparison.R] Reading Parquet via arrow: ", pq_path)
    return(as.data.frame(arrow::read_parquet(pq_path)))
  }

  py_bin <- resolve_python_bin(opts)
  if (!nzchar(py_bin)) {
    stop("R package `arrow` is missing and no Python interpreter was found to export ", pq_path)
  }

  tmp_csv <- tempfile(pattern = "olist_preds_", fileext = ".csv")
  on.exit(if (file.exists(tmp_csv)) unlink(tmp_csv), add = TRUE)
  py_code <- paste(
    "import sys, pandas as pd;",
    "cols = ['order_id','run_id','model_name','split','target','scenario','variant','y_true','risk_score'];",
    "df = pd.read_parquet(sys.argv[1]);",
    "keep = [c for c in cols if c in df.columns];",
    "df[keep].to_csv(sys.argv[2], index=False)",
    sep = " "
  )
  message("[model_comparison.R] Exporting Parquet via Python fallback: ", pq_path)
  status <- system2(
    py_bin,
    args = c("-c", shQuote(py_code), shQuote(pq_path), shQuote(tmp_csv)),
    stdout = TRUE,
    stderr = TRUE
  )
  exit_code <- attr(status, "status")
  if (!is.null(exit_code) && exit_code != 0L) {
    stop("Python Parquet->CSV export failed: ", paste(status, collapse = "\n"))
  }
  if (!file.exists(tmp_csv)) {
    stop("Python Parquet->CSV export did not create temporary CSV: ", tmp_csv)
  }
  read_pred_csv(tmp_csv)
}

compute_structural_components <- function(y, score) {
  pos <- score[y == 1L]
  neg <- score[y == 0L]
  m <- length(pos)
  n <- length(neg)
  if (m < 2L || n < 2L) {
    stop("DeLong test requires at least 2 positive and 2 negative observations.")
  }
  tz <- rank(c(pos, neg), ties.method = "average")
  tx <- rank(pos, ties.method = "average")
  ty <- rank(neg, ties.method = "average")
  v10 <- (tz[seq_len(m)] - tx) / n
  v01 <- 1.0 - (tz[(m + 1L):(m + n)] - ty) / m
  list(auc = mean(v10), v10 = v10, v01 = v01, m = m, n = n)
}

delong_roc_test_paired <- function(y, score_a, score_b) {
  ok <- !is.na(y) & !is.na(score_a) & !is.na(score_b)
  y <- as.integer(y[ok])
  score_a <- as.numeric(score_a[ok])
  score_b <- as.numeric(score_b[ok])

  if (requireNamespace("pROC", quietly = TRUE)) {
    roc_a <- pROC::roc(y, score_a, quiet = TRUE, direction = "<")
    roc_b <- pROC::roc(y, score_b, quiet = TRUE, direction = "<")
    # Compare roc_b - roc_a
    ht <- pROC::roc.test(roc_b, roc_a, method = "delong", paired = TRUE)
    auc_a <- as.numeric(pROC::auc(roc_a))
    auc_b <- as.numeric(pROC::auc(roc_b))
    diff <- auc_b - auc_a
    z_stat <- unname(as.numeric(ht$statistic))
    se_diff <- if (abs(z_stat) > 1e-12) abs(diff / z_stat) else 0.0
    ci <- if (!is.null(ht$conf.int)) as.numeric(ht$conf.int) else c(diff - qnorm(0.975) * se_diff, diff + qnorm(0.975) * se_diff)
    p_val <- as.numeric(ht$p.value)
    return(list(
      n_common = length(y),
      auc_a = auc_a,
      auc_b = auc_b,
      auc_diff = diff,
      se_diff = se_diff,
      ci_low_95 = ci[1L],
      ci_high_95 = ci[2L],
      z_stat = z_stat,
      p_value = p_val,
      method = "pROC_delong"
    ))
  }

  # Exact base-R DeLong (1988) structural-component covariance implementation
  ca <- compute_structural_components(y, score_a)
  cb <- compute_structural_components(y, score_b)
  s10 <- stats::cov(cbind(ca$v10, cb$v10))
  s01 <- stats::cov(cbind(ca$v01, cb$v01))
  s <- s10 / ca$m + s01 / ca$n
  var_diff <- s[1L, 1L] + s[2L, 2L] - 2.0 * s[1L, 2L]
  se_diff <- sqrt(max(0.0, var_diff))
  diff <- cb$auc - ca$auc
  if (se_diff <= 1e-15) {
    z_stat <- 0.0
    p_val <- 1.0
  } else {
    z_stat <- diff / se_diff
    p_val <- 2.0 * stats::pnorm(-abs(z_stat))
  }
  z_crit <- stats::qnorm(0.975)
  list(
    n_common = length(y),
    auc_a = ca$auc,
    auc_b = cb$auc,
    auc_diff = diff,
    se_diff = se_diff,
    ci_low_95 = diff - z_crit * se_diff,
    ci_high_95 = diff + z_crit * se_diff,
    z_stat = z_stat,
    p_value = p_val,
    method = "delong_1988_base_r"
  )
}

select_run_predictions <- function(df, model_name, scenario, variant, target = "M0", split_mode = "stratified") {
  mask <- tolower(as.character(df$model_name)) == tolower(model_name) &
    toupper(as.character(df$scenario)) == toupper(scenario) &
    tolower(as.character(df$variant)) == tolower(variant) &
    toupper(as.character(df$target)) == toupper(target)
  sub <- df[which(mask), , drop = FALSE]
  if (nrow(sub) == 0L) {
    return(NULL)
  }

  if ("split" %in% names(sub) && any(tolower(as.character(sub$split)) == "test")) {
    sub <- sub[tolower(as.character(sub$split)) == "test", , drop = FALSE]
  }
  if ("split_mode" %in% names(sub)) {
    sm_mask <- tolower(as.character(sub$split_mode)) == tolower(split_mode)
    if (any(sm_mask)) sub <- sub[sm_mask, , drop = FALSE]
  } else if ("run_id" %in% names(sub)) {
    token <- paste0("_", tolower(split_mode), "_")
    has_token <- grepl(token, tolower(as.character(sub$run_id)), fixed = TRUE)
    if (any(has_token)) {
      sub <- sub[has_token, , drop = FALSE]
    } else if (tolower(split_mode) == "stratified") {
      non_temp <- !grepl("_temporal_", tolower(as.character(sub$run_id)), fixed = TRUE)
      if (any(non_temp)) sub <- sub[non_temp, , drop = FALSE]
    }
  }

  if (nrow(sub) == 0L) {
    return(NULL)
  }
  rids <- sort(unique(as.character(sub$run_id)))
  s42 <- rids[grepl("_s42($|_)", rids)]
  chosen_rid <- if (length(s42) > 0L) s42[1L] else rids[1L]
  sub <- sub[as.character(sub$run_id) == chosen_rid, , drop = FALSE]
  sub$order_id <- as.character(sub$order_id)
  sub$y_true <- as.integer(sub$y_true)
  sub$risk_score <- as.numeric(sub$risk_score)
  sub <- sub[!duplicated(sub$order_id), c("order_id", "run_id", "y_true", "risk_score"), drop = FALSE]
  sub
}

run_model_comparisons <- function(opts) {
  df <- load_predictions_table(opts)
  req_cols <- c("order_id", "run_id", "model_name", "target", "scenario", "variant", "y_true", "risk_score")
  missing_cols <- setdiff(req_cols, names(df))
  if (length(missing_cols) > 0L) {
    stop("Predictions table missing required columns: ", paste(missing_cols, collapse = ", "))
  }

  pairs <- list(
    list(id = "scenA_rf_vs_xgb", context = "Scenario A Clean", a = list(m = "rf", s = "A", v = "clean"), b = list(m = "xgb", s = "A", v = "clean")),
    list(id = "scenA_b1_vs_xgb", context = "Scenario A Clean", a = list(m = "b1", s = "A", v = "clean"), b = list(m = "xgb", s = "A", v = "clean")),
    list(id = "scenA_b1_vs_rf", context = "Scenario A Clean", a = list(m = "b1", s = "A", v = "clean"), b = list(m = "rf", s = "A", v = "clean")),
    list(id = "scenA_b3_vs_xgb", context = "Scenario A Clean", a = list(m = "b3", s = "A", v = "clean"), b = list(m = "xgb", s = "A", v = "clean")),
    list(id = "scenA_mlp_vs_xgb", context = "Scenario A Clean", a = list(m = "mlp", s = "A", v = "clean"), b = list(m = "xgb", s = "A", v = "clean")),
    list(id = "scenA_vs_scenB_xgb", context = "Scenario A vs B", a = list(m = "xgb", s = "A", v = "clean"), b = list(m = "xgb", s = "B", v = "clean")),
    list(id = "e2_clean_vs_raw_xgb", context = "E2 Clean vs Raw", a = list(m = "xgb", s = "A", v = "clean"), b = list(m = "xgb", s = "A", v = "raw"))
  )

  rows <- list()
  for (p in pairs) {
    da <- select_run_predictions(df, p$a$m, p$a$s, p$a$v, target = "M0", split_mode = "stratified")
    db <- select_run_predictions(df, p$b$m, p$b$s, p$b$v, target = "M0", split_mode = "stratified")
    if (is.null(da) || is.null(db)) {
      message("[model_comparison.R] Skipping missing pair: ", p$id)
      next
    }
    merged <- merge(
      da[, c("order_id", "y_true", "risk_score", "run_id")],
      db[, c("order_id", "y_true", "risk_score", "run_id")],
      by = "order_id",
      suffixes = c("_a", "_b")
    )
    if (nrow(merged) < 4L) {
      message("[model_comparison.R] Skipping pair with <4 common rows: ", p$id)
      next
    }
    if (any(merged$y_true_a != merged$y_true_b, na.rm = TRUE)) {
      stop("Label mismatch on common order_ids for pair ", p$id)
    }

    res <- delong_roc_test_paired(merged$y_true_a, merged$risk_score_a, merged$risk_score_b)
    rows[[length(rows) + 1L]] <- data.frame(
      comparison_id = p$id,
      context = p$context,
      model_a = paste0(p$a$m, "_", p$a$s, "_", p$a$v),
      run_id_a = as.character(merged$run_id_a[1L]),
      model_b = paste0(p$b$m, "_", p$b$s, "_", p$b$v),
      run_id_b = as.character(merged$run_id_b[1L]),
      n_common = as.integer(res$n_common),
      auc_a = round(res$auc_a, 6),
      auc_b = round(res$auc_b, 6),
      auc_diff = round(res$auc_diff, 6),
      se_diff = round(res$se_diff, 6),
      ci_low_95 = round(res$ci_low_95, 6),
      ci_high_95 = round(res$ci_high_95, 6),
      z_stat = round(res$z_stat, 6),
      p_value = res$p_value,
      method = res$method,
      stringsAsFactors = FALSE
    )
  }

  if (length(rows) == 0L) {
    stop("No model comparison pairs could be evaluated from the supplied predictions.")
  }

  out_df <- do.call(rbind, rows)
  out_df$p_value_holm <- stats::p.adjust(out_df$p_value, method = "holm")
  out_df$significant_005 <- out_df$p_value < 0.05
  out_df$significant_holm_005 <- out_df$p_value_holm < 0.05

  write_tidy_output(out_df, "r_model_comparison_delong", opts$out_dir)
  out_df
}

if (sys.nframe() == 0L) {
  opts <- parse_comparison_args()
  res_df <- run_model_comparisons(opts)
  print(res_df[, c("comparison_id", "n_common", "auc_a", "auc_b", "auc_diff", "z_stat", "p_value", "p_value_holm", "method")])
}
