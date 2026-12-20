# Recompute the existing descriptive E8 R_A association using Spark feature values.
# This is a retrospective lineage bridge, not a new predictive validation run.
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2L) stop("usage: v6_spark_feature_e8_bridge.R <spark_input.csv> <glm_output.csv>")

d <- read.csv(args[1], colClasses = c(cluster_key = "character", customer_state = "character"))
required <- c("label_main", "cluster_key", "total_price", "total_freight", "item_count",
              "seller_count", "customer_state", "purchase_month")
stopifnot(all(required %in% names(d)), nrow(d) == 13558L,
          !anyNA(d[required]), all(d$label_main %in% 0:1),
          length(unique(d$cluster_key)) == 13418L)

d$label_main <- as.integer(d$label_main)
d$multi_seller <- as.integer(d$seller_count > 1)
d$log2_price_plus_one <- log2(1 + d$total_price)
d$log2_freight_plus_one <- log2(1 + d$total_freight)
d$state_group <- relevel(factor(ifelse(d$customer_state %in% c("SP", "RJ", "MG", "PR", "RS"),
                                      d$customer_state, "Other")), "SP")
d$purchase_month <- factor(d$purchase_month)
formula_a <- label_main ~ log2_price_plus_one + log2_freight_plus_one + item_count +
  multi_seller + state_group + purchase_month
fit <- glm(formula_a, data = d, family = binomial(), na.action = na.fail)
design <- model.matrix(fit)
n <- nrow(design)
p <- ncol(design)
clusters <- length(unique(d$cluster_key))
stopifnot(fit$converged, !fit$boundary, fit$rank == p, n > p, clusters > 1L)
bread <- solve(crossprod(design, design * fit$weights))
scores <- rowsum(design * residuals(fit, type = "response"), d$cluster_key)
correction <- (clusters / (clusters - 1)) * ((n - 1) / (n - p))
se <- sqrt(diag(correction * bread %*% crossprod(scores) %*% bread))
beta <- coef(fit)
critical <- qt(.975, df = clusters - 1L)
vif <- c(NA_real_, diag(solve(cor(design[, -1, drop = FALSE]))) )

result <- data.frame(
  scenario = "primary", dataset_slice = "test_S_A", H_days = 60L,
  split_version = "v6-current-lineage-H60", label_policy_version = "FIRST_VALID_REVIEW_ANSWER",
  observation_end = "2018-09-02 23:59:59", model = "R_A", population = "S_A",
  n_population = nrow(d), n_complete = n, n_low = sum(d$label_main), n_clusters = clusters,
  term = names(beta), odds_ratio = exp(beta), ci95_lower = exp(beta - critical * se),
  ci95_upper = exp(beta + critical * se), coefficient_vif = vif,
  rank = fit$rank, converged = fit$converged, row.names = NULL, check.names = FALSE
)
write.csv(result, args[2], row.names = FALSE, na = "")
