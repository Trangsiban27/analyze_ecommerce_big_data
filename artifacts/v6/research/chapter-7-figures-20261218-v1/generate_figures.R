#!/usr/bin/env Rscript

# Rebuilds selected Chapter 7 figures from checked-in result artifacts.
# Run from repository root with: Rscript artifacts/v6/research/chapter-7-figures-20261218-v1/generate_figures.R

out_dir <- "artifacts/v6/research/chapter-7-figures-20261218-v1"
e1_dir <- "artifacts/v6/research/e1-retrospective-h60-v1/results"
ch4_dir <- "artifacts/v6/research/ch4-r-analysis-current-lineage-v2"
e3_dir <- "artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
e10_dir <- "artifacts/v6/research/e10-scale-20261218-v1"
e12_dir <- "artifacts/v6/research/e12-j1-j4-current-20261218-v3"

palette <- c("#087f73", "#355c9a", "#c75b39", "#7756a8", "#bc8b1f")
models <- c("logistic", "random_forest", "spark_gbt", "xgboost")
model_labels <- c("Logistic", "Random Forest", "Spark GBT", "XGBoost")

open_png <- function(name, width=10, height=6) {
  grDevices::png(file.path(out_dir, name), width=width*144, height=height*144,
                 res=144, type="quartz", pointsize=11, bg="white")
}

# PR curve: use the current-lineage R export, whose four AP values were
# compared with the canonical E1 test_metrics.csv before generating this file.
pred <- read.csv(gzfile(file.path(ch4_dir, "test_predictions.csv.gz")), stringsAsFactors=FALSE)
pred <- subset(pred, split == "test" & target == "Y_main" & variant == "A_core")
pred <- pred[pred$model_name %in% models, ]
canonical <- read.csv(file.path(e1_dir, "test_metrics.csv"), stringsAsFactors=FALSE)
canonical <- subset(canonical, scenario == "primary" & model %in% models)
computed_ap <- setNames(numeric(length(models)), models)
for (m in models) {
  d <- pred[pred$model_name == m, ]
  ord <- order(d$calibrated_score, decreasing=TRUE)
  y <- d$y_true[ord]
  score <- d$calibrated_score[ord]
  ends <- c(which(diff(score) != 0), length(score))
  tp <- cumsum(y)[ends]
  fp <- ends - tp
  recall <- tp / sum(y)
  precision <- tp / (tp + fp)
  computed_ap[m] <- sum(c(recall[1], diff(recall)) * precision)
  ref <- canonical$ap_calibrated[match(m, canonical$model)]
  if (nrow(d) != 13558 || sum(y) != 1377 || abs(computed_ap[m] - ref) > 1e-10) {
    stop(sprintf("E1 source mismatch for %s: n=%s positives=%s AP=%0.12f reference=%0.12f",
                 m, nrow(d), sum(y), computed_ap[m], ref))
  }
}
open_png("fig7_1_precision_recall.png")
plot(NA, xlim=c(0,1), ylim=c(0,1), xlab="Recall — lớp 1–2 sao", ylab="Precision",
     main="Precision–Recall · A_core · H=60 · retrospective\n13,558 labeled orders; test partially_exposed")
abline(h=1377/13558, lty=2, col="gray45")
for (i in seq_along(models)) {
  d <- pred[pred$model_name == models[i], ]
  ord <- order(d$calibrated_score, decreasing=TRUE)
  y <- d$y_true[ord]
  score <- d$calibrated_score[ord]
  ends <- c(which(diff(score) != 0), length(score))
  tp <- cumsum(y)[ends]
  fp <- ends - tp
  recall <- tp / sum(y)
  precision <- tp / (tp + fp)
  lines(c(0, recall), c(1, precision), type="s", col=palette[i], lwd=2)
}
legend("topright", legend=sprintf("%s (AP %.4f)", model_labels, computed_ap[models]),
       col=palette[seq_along(models)], lwd=2, bty="n", cex=.9)
dev.off()

# Top-K operating-point chart from the canonical E1 result table.
topk <- read.csv(file.path(e1_dir, "top_k.csv"), stringsAsFactors=FALSE)
topk <- subset(topk, scenario == "primary" & model %in% c("logistic", "random_forest", "spark_gbt", "xgboost"))
fractions <- c(.01, .05, .10, .20)
open_png("fig7_2_top_k.png")
plot(NA, xlim=c(.01,.20), ylim=c(0,.5), xaxt="n", xlab="Share of labeled test cohort reviewed",
     ylab="Precision / recall", main="Top-K operating points · retrospective H=60\nDenominator: 13,558 labeled orders")
axis(1, at=fractions, labels=paste0(fractions*100, "%"))
for (i in seq_along(models)) {
  d <- topk[topk$model == models[i], ]
  d <- d[order(d$top_fraction), ]
  lines(d$top_fraction, d$precision_at_k, type="b", pch=16, col=palette[i], lwd=2)
  lines(d$top_fraction, d$recall_at_k, type="b", pch=1, col=palette[i], lty=2)
}
legend("topleft", legend=c(model_labels, "solid = precision", "dashed = recall"),
       col=c(palette[seq_along(models)], "gray30", "gray30"),
       lty=c(rep(1, length(models)), 1, 2), pch=c(rep(16, length(models)), NA, NA), bty="n", cex=.8)
dev.off()

# Reliability chart from precomputed canonical E1 calibration bins.
rel <- read.csv(file.path(e1_dir, "reliability.csv"), stringsAsFactors=FALSE)
rel <- subset(rel, scenario == "primary" & score_kind == "calibrated" & model %in% models &
                is.finite(mean_score) & is.finite(observed_positive_rate) & n_orders > 0)
open_png("fig7_3_reliability.png")
plot(NA, xlim=c(0,.45), ylim=c(0,.45), xlab="Mean predicted probability",
     ylab="Observed low-rating rate", main="Calibration reliability · H=60 · retrospective\nEmpty bins omitted; test partially_exposed")
abline(0,1,lty=2,col="gray45")
for (i in seq_along(models)) {
  d <- rel[rel$model == models[i], ]
  d <- d[order(d$bin_lower), ]
  lines(d$mean_score, d$observed_positive_rate, type="b", pch=16, col=palette[i], lwd=2)
}
legend("topleft", legend=model_labels, col=palette[seq_along(models)], lwd=2, pch=16, bty="n", cex=.85)
dev.off()

# Test confusion matrices at thresholds selected using the recorded calibration split.
metrics <- subset(read.csv(file.path(e1_dir, "test_metrics.csv"), stringsAsFactors=FALSE), scenario == "primary")
open_png("fig7_4_confusion_matrices.png", width=12, height=7)
par(mfrow=c(2,3), mar=c(3.2,3.2,3.2,1), oma=c(2,0,1,0))
for (i in seq_len(nrow(metrics))) {
  r <- metrics[i, ]
  mat <- matrix(c(r$true_positive, r$false_negative, r$false_positive, r$true_negative), nrow=2, byrow=TRUE)
  plot(NA, xlim=c(0,2), ylim=c(0,2), xaxt="n", yaxt="n", xlab="Predicted", ylab="Actual",
       main=sprintf("%s\nthreshold %.3f", gsub("_", " ", r$model), r$threshold))
  axis(1, at=c(.5,1.5), labels=c("Low", "Not low"), cex.axis=.8)
  axis(2, at=c(1.5,.5), labels=c("Low", "Not low"), las=1, cex.axis=.8)
  vmax <- max(mat)
  for (row in 1:2) for (col in 1:2) {
    value <- mat[row,col]
    shade <- grDevices::gray(0.97 - .55 * (value / vmax))
    y0 <- if (row == 1) 1 else 0
    rect(col-1,y0,col,y0+1, col=shade, border="white", lwd=2)
    text(col-.5,y0+.5,labels=format(value,big.mark=","),cex=.95)
  }
}
mtext("Thresholds follow the recorded calibration procedure; cells show test counts", outer=TRUE, side=1, line=.5, cex=.85)
dev.off()

# Development-only grouped SHAP reference, explicitly in raw-margin log-odds.
shap <- read.csv(file.path(e3_dir, "e3_development_grouped_shap_reference.csv"), stringsAsFactors=FALSE)
shap <- shap[order(shap$mean_abs_group_shap), ]
open_png("fig7_5_development_grouped_shap.png", width=10, height=6)
par(mar=c(5,11,4,1))
barplot(shap$mean_abs_group_shap, names.arg=shap$group, horiz=TRUE, las=1,
        col="#087f73", border=NA, xlab="Mean |group SHAP| (raw-margin log-odds)",
        main="Grouped SHAP reference · development only\nNot a test-set explanation")
dev.off()

# Retrospective feature-group ablation deltas.
abl <- read.csv(file.path(e3_dir, "e3_retrospective_group_metrics.csv"), stringsAsFactors=FALSE)
abl <- subset(abl, kind == "A_extended_group_ablation")
abl <- abl[order(abl$delta_ap_vs_reference), ]
open_png("fig7_6_e3_ablation.png", width=10, height=6)
par(mar=c(5,11,4,1))
bars <- barplot(abl$delta_ap_vs_reference, names.arg=abl$group, horiz=TRUE, las=1,
                col=ifelse(abl$delta_ap_vs_reference < 0, "#bd5b46", "#318078"), border=NA,
                xlab="Delta average precision vs A_extended reference", main="E3 grouped ablation · retrospective\nTest partially_exposed")
abline(v=0,lty=2,col="gray35")
dev.off()

# E10 descriptive single-host timing, median of recorded repetitions.
e10 <- read.csv(file.path(e10_dir, "runs.csv"), stringsAsFactors=FALSE)
engines <- c("spark", "pandas")
med <- sapply(engines, function(e) sapply(c(1,2,5,10), function(k) median(e10$elapsed_seconds_read_aggregate_write[e10$engine == e & e10$scale == k], na.rm=TRUE)))
open_png("fig7_7_e10_local_runtime.png")
matplot(c(1,2,5,10), med, type="b", pch=c(16,17), lty=1, lwd=2, col=c("#087f73","#c75b39"),
        xaxt="n", xlab="Scale multiplier (synthetic copies)", ylab="Median elapsed seconds",
        main="E10 runtime · local single-host descriptive benchmark\nMedian of three runs; synthetic copies")
axis(1, at=c(1,2,5,10), labels=c("×1","×2","×5","×10"))
legend("topleft", legend=c("Spark", "pandas"), col=c("#087f73","#c75b39"), pch=c(16,17), lty=1, bty="n")
dev.off()

# E12 timing by scale and worker count. One panel per worker count.
e12 <- read.csv(file.path(e12_dir, "scale_summary.csv"), stringsAsFactors=FALSE)
e12$scale <- as.numeric(e12$scale)
worker_values <- sort(unique(e12$workers))
engine_values <- sort(unique(e12$engine))
engine_cols <- setNames(palette[seq_along(engine_values)], engine_values)
open_png("fig7_8_e12_mapreduce_runtime.png", width=14, height=4.8)
par(mfrow=c(1,length(worker_values)+1), mar=c(4,4,3,1), oma=c(3,0,1,0))
for (w in worker_values) {
  d <- e12[e12$workers == w, ]
  plot(NA, xlim=c(1,5), ylim=range(c(0,d$mean_elapsed_ms)), xaxt="n", xlab="Scale multiplier", ylab="Mean elapsed ms",
       main=sprintf("%s worker(s)", w))
  axis(1, at=c(1,2,5), labels=c("×1","×2","×5"))
  for (i in seq_along(engine_values)) {
    q <- d[d$engine == engine_values[i], ]
    q <- q[order(q$scale), ]
    lines(q$scale, q$mean_elapsed_ms, type="b", pch=16, col=engine_cols[engine_values[i]], lwd=2)
  }
}
plot.new()
legend("center", legend=engine_values, col=engine_cols[engine_values], lty=1, pch=16,
       bty="n", title="Engine", cex=.9)
mtext("Timing is local; parity is confirmed at ×1 only", outer=TRUE, side=1, line=1, cex=.8, col="gray35")
dev.off()

cat(sprintf("Generated 8 figures. AP parity against E1: max absolute difference %.3g.\n",
            max(abs(computed_ap - canonical$ap_calibrated[match(models, canonical$model)]))))
