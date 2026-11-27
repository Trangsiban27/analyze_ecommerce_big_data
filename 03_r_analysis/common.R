# Shared utilities for 03_r_analysis/*.R scripts:
# - CLI parsing (--input, --out-dir, --source, --collection)
# - Automatic data loading (Parquet via arrow, CSV fallback, or MongoDB via mongolite)
# - Tidy CSV + JSON writers
# - Exact statistical helpers with optional CRAN package acceleration and base-R fallbacks

suppressPackageStartupMessages({
  library(jsonlite)
  library(MASS)
})

get_script_dir <- function() {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  if (length(file_arg) > 0L) {
    return(dirname(normalizePath(sub("^--file=", "", file_arg[1]))))
  }
  normalizePath(file.path(getwd(), "03_r_analysis"), mustWork = FALSE)
}

parse_cli_args <- function() {
  args <- commandArgs(trailingOnly = TRUE)
  script_dir <- get_script_dir()
  project_dir <- normalizePath(file.path(script_dir, ".."), mustWork = FALSE)
  opts <- list(
    input = Sys.getenv("OLIST_R_INPUT", unset = ""),
    out_dir = Sys.getenv("OLIST_R_OUT_DIR", unset = script_dir),
    source = "auto",
    collection = "order_features_clean_orders",
    script_dir = script_dir,
    project_dir = project_dir
  )
  i <- 1L
  while (i <= length(args)) {
    key <- args[i]
    if (key %in% c("--input", "--out-dir", "--source", "--collection") && i < length(args)) {
      val <- args[i + 1L]
      if (key == "--input") opts$input <- val
      if (key == "--out-dir") opts$out_dir <- val
      if (key == "--source") opts$source <- tolower(val)
      if (key == "--collection") opts$collection <- val
      i <- i + 2L
    } else {
      i <- i + 1L
    }
  }
  opts
}

load_order_features <- function(opts) {
  has_arrow <- requireNamespace("arrow", quietly = TRUE)
  has_mongo <- requireNamespace("mongolite", quietly = TRUE)
  spark_dir <- file.path(opts$project_dir, "02_spark", "output")
  clean_pq <- file.path(spark_dir, "order_features_clean_orders.parquet")
  raw_pq <- file.path(spark_dir, "order_features_orders.parquet")
  fallback_csv <- file.path(opts$script_dir, "data", "order_features_r.csv")

  read_csv_safe <- function(path) {
    message("[R IO] Reading CSV: ", path)
    read.csv(path, stringsAsFactors = FALSE, na.strings = c("", "NA", "null", "NaN"))
  }

  read_parquet_safe <- function(path) {
    if (!has_arrow) {
      stop(
        "R package `arrow` is not installed to read Parquet directly: ", path,
        ". Run `.venv/bin/python 03_r_analysis/export_for_r.py --input ", path,
        "` first and pass `--input 03_r_analysis/data/order_features_r.csv`."
      )
    }
    message("[R IO] Reading Parquet via arrow: ", path)
    as.data.frame(arrow::read_parquet(path))
  }

  df <- NULL
  if (nzchar(opts$input)) {
    if (grepl("\\.csv$", opts$input, ignore.case = TRUE)) {
      df <- read_csv_safe(opts$input)
    } else if (grepl("\\.parquet$", opts$input, ignore.case = TRUE) || dir.exists(opts$input)) {
      df <- read_parquet_safe(opts$input)
    } else {
      stop("Unsupported --input path: ", opts$input)
    }
  } else if (opts$source == "mongo") {
    if (!has_mongo) stop("R package `mongolite` is not installed.")
    uri <- Sys.getenv("MONGO_URI", unset = "mongodb://127.0.0.1:27017")
    db <- Sys.getenv("MONGO_DATABASE", unset = "olist")
    message("[R IO] Reading MongoDB ", db, ".", opts$collection)
    con <- mongolite::mongo(collection = opts$collection, db = db, url = uri)
    df <- con$find("{}")
  } else if (opts$source == "csv") {
    if (!file.exists(fallback_csv)) {
      stop("Fallback CSV not found: ", fallback_csv, ". Run 03_r_analysis/export_for_r.py first.")
    }
    df <- read_csv_safe(fallback_csv)
  } else if (opts$source == "parquet") {
    pq <- if (file.exists(clean_pq) || dir.exists(clean_pq)) clean_pq else raw_pq
    df <- read_parquet_safe(pq)
  } else {
    # auto: prefer clean Parquet if arrow works, else CSV fallback, else raw Parquet
    if (has_arrow && (file.exists(clean_pq) || dir.exists(clean_pq))) {
      df <- read_parquet_safe(clean_pq)
    } else if (file.exists(fallback_csv)) {
      df <- read_csv_safe(fallback_csv)
    } else if (has_arrow && (file.exists(raw_pq) || dir.exists(raw_pq))) {
      df <- read_parquet_safe(raw_pq)
    } else {
      stop(
        "No readable dataset found. Install R `arrow` or run ",
        "`.venv/bin/python 03_r_analysis/export_for_r.py` to create ", fallback_csv
      )
    }
  }

  prepare_order_features(df)
}

prepare_order_features <- function(df) {
  num_cols <- c(
    "item_count", "seller_count", "total_price", "total_freight",
    "max_distance_km", "same_state_flag", "est_days", "delivery_days",
    "delay_days", "is_late", "order_month", "order_day_of_week",
    "review_score", "low_score_m0", "low_score_m1", "max_installments"
  )
  for (col in intersect(num_cols, names(df))) {
    df[[col]] <- suppressWarnings(as.numeric(df[[col]]))
  }

  char_cols <- c("order_id", "customer_state", "most_expensive_item_category", "main_payment_method")
  for (col in intersect(char_cols, names(df))) {
    v <- as.character(df[[col]])
    v[is.na(v) | trimws(v) == "" | tolower(trimws(v)) %in% c("na", "nan", "null")] <- NA_character_
    df[[col]] <- trimws(v)
  }

  df$freight_ratio <- ifelse(!is.na(df$total_price) & df$total_price > 0, df$total_freight / df$total_price, NA_real_)
  df$order_total_value <- ifelse(!is.na(df$total_price) & !is.na(df$total_freight), df$total_price + df$total_freight, NA_real_)
  df$delivery_status <- ifelse(is.na(df$is_late), NA_character_, ifelse(df$is_late == 1, "late", "on_time"))
  df$state_match <- ifelse(is.na(df$same_state_flag), NA_character_, ifelse(df$same_state_flag == 1, "same_state", "cross_state"))
  df$is_multi_item <- ifelse(is.na(df$item_count), NA_character_, ifelse(df$item_count > 1, "multi_item", "single_item"))
  df$is_multi_seller <- ifelse(is.na(df$seller_count), NA_character_, ifelse(df$seller_count > 1, "multi_seller", "single_seller"))

  df$distance_band <- cut(
    df$max_distance_km,
    breaks = c(-Inf, 100, 500, 1000, 2000, Inf),
    labels = c("00-100 km", "100-500 km", "500-1000 km", "1000-2000 km", "2000+ km"),
    right = FALSE,
    ordered_result = TRUE
  )

  df$delay_band <- factor(
    ifelse(
      is.na(df$delay_days), NA_character_,
      ifelse(df$delay_days <= 0, "early_or_on_time",
             ifelse(df$delay_days <= 3, "late_1_3d",
                    ifelse(df$delay_days <= 7, "late_4_7d", "late_8p_d")))
    ),
    levels = c("early_or_on_time", "late_1_3d", "late_4_7d", "late_8p_d"),
    ordered = TRUE
  )

  df
}

ensure_output_dirs <- function(out_dir) {
  tables_dir <- file.path(out_dir, "tables")
  figures_dir <- file.path(out_dir, "figures")
  dir.create(tables_dir, recursive = TRUE, showWarnings = FALSE)
  dir.create(figures_dir, recursive = TRUE, showWarnings = FALSE)
  list(tables = tables_dir, figures = figures_dir)
}

write_tidy_output <- function(df, name, out_dir) {
  dirs <- ensure_output_dirs(out_dir)
  csv_path <- file.path(dirs$tables, paste0(name, ".csv"))
  json_path <- file.path(dirs$tables, paste0(name, ".json"))
  write.csv(df, csv_path, row.names = FALSE, na = "")
  jsonlite::write_json(df, json_path, pretty = TRUE, auto_unbox = TRUE, na = "null", digits = 8)
  message("[R OUT] Wrote ", csv_path, " & ", json_path, " (", nrow(df), " rows)")
}

write_json_output <- function(obj, name, out_dir) {
  dirs <- ensure_output_dirs(out_dir)
  json_path <- file.path(dirs$tables, paste0(name, ".json"))
  jsonlite::write_json(obj, json_path, pretty = TRUE, auto_unbox = TRUE, na = "null", digits = 8)
  message("[R OUT] Wrote ", json_path)
}

group_rare_char <- function(x, min_count = 100L, other_label = "other") {
  v <- as.character(x)
  v[is.na(v) | trimws(v) == ""] <- other_label
  tbl <- table(v)
  keep <- names(tbl[tbl >= min_count])
  ifelse(v %in% keep, v, other_label)
}

compute_roc_auc <- function(y, prob) {
  ok <- !is.na(y) & !is.na(prob)
  y <- as.integer(y[ok])
  prob <- as.numeric(prob[ok])
  if (requireNamespace("pROC", quietly = TRUE)) {
    return(as.numeric(pROC::auc(pROC::roc(y, prob, quiet = TRUE))))
  }
  n1 <- sum(y == 1L)
  n0 <- sum(y == 0L)
  if (n1 == 0L || n0 == 0L) return(NA_real_)
  r <- rank(prob, ties.method = "average")
  (sum(r[y == 1L]) - n1 * (n1 + 1) / 2) / (as.numeric(n1) * as.numeric(n0))
}

compute_gvif_table <- function(fit) {
  if (requireNamespace("car", quietly = TRUE)) {
    v <- car::vif(fit)
    if (is.matrix(v)) {
      return(data.frame(
        term = rownames(v),
        gvif = as.numeric(v[, "GVIF"]),
        df = as.integer(v[, "Df"]),
        gvif_adj = as.numeric(v[, "GVIF^(1/(2*Df))"]),
        stringsAsFactors = FALSE
      ))
    }
    return(data.frame(
      term = names(v),
      gvif = as.numeric(v),
      df = rep(1L, length(v)),
      gvif_adj = sqrt(as.numeric(v)),
      stringsAsFactors = FALSE
    ))
  }
  # Exact Fox & Monette (1992) GVIF fallback using correlation of non-intercept model coefficients
  mm <- model.matrix(fit)
  assign_idx <- attr(mm, "assign")
  term_labels <- attr(terms(fit), "term.labels")
  v_cov <- vcov(fit)[-1L, -1L, drop = FALSE]
  assign_no_int <- assign_idx[-1L]
  R <- cov2cor(v_cov)
  det_log <- function(m) as.numeric(determinant(m, logarithm = TRUE)$modulus)
  log_det_R <- det_log(R)
  rows <- vector("list", length(term_labels))
  for (j in seq_along(term_labels)) {
    idx <- which(assign_no_int == j)
    df_j <- length(idx)
    if (df_j == 0L) next
    if (df_j == ncol(R)) {
      gvif_j <- 1.0
    } else {
      log_num <- det_log(R[idx, idx, drop = FALSE]) + det_log(R[-idx, -idx, drop = FALSE])
      gvif_j <- exp(log_num - log_det_R)
    }
    rows[[j]] <- data.frame(
      term = term_labels[j],
      gvif = gvif_j,
      df = as.integer(df_j),
      gvif_adj = gvif_j^(1 / (2 * df_j)),
      stringsAsFactors = FALSE
    )
  }
  do.call(rbind, Filter(Negate(is.null), rows))
}
