#!/usr/bin/env Rscript

# Rebuilds selected Chapter 7 figures from checked-in result artifacts.
# Run from repository root with: Rscript artifacts/v6/research/chapter-7-figures-20261218-v1/generate_figures.R

out_dir <- "artifacts/v6/research/chapter-7-figures-20261218-v1"
e1_dir <- "artifacts/v6/research/e1-retrospective-h60-v1/results"
ch4_dir <- "artifacts/v6/research/ch4-r-analysis-current-lineage-v2"
e3_dir <- "artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
e10_dir <- "artifacts/v6/research/e10-scale-20261218-v1"
e12_dir <- "artifacts/v6/research/e12-j1-j4-current-20261218-v3"
e14_dir <- "artifacts/v6/research/e14-retrospective-h60-v1"
e15_dir <- "artifacts/v6/research/e15-horizon-audit-h60-v1"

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

# E14 paired sensitivity contrasts with the recorded 1,000-draw cluster-bootstrap CI.
e14 <- read.csv(file.path(e14_dir, "paired_cluster_bootstrap.csv"), stringsAsFactors=FALSE)
contrasts <- c("a_extended_minus_a_core", "a_core_plus_eta_minus_a_core", "a_extended_plus_eta_minus_a_extended")
contrast_labels <- c("A_ext - A_core", "A_core+ETA - A_core", "A_ext+ETA - A_ext")
e14_ap <- e14[e14$model_or_contrast %in% contrasts & e14$metric == "ap_calibrated", ]
e14_r5 <- e14[e14$model_or_contrast %in% contrasts & e14$metric == "recall_at_5pct", ]
e14_ap <- e14_ap[match(contrasts,e14_ap$model_or_contrast), ]
e14_r5 <- e14_r5[match(contrasts,e14_r5$model_or_contrast), ]
open_png("fig7_9_e14_paired_sensitivity.png", width=12, height=6)
par(mfrow=c(1,2), mar=c(5,8,4,1), oma=c(3,0,1,0))
plot(NA, xlim=c(-.02,.02), ylim=c(.5,3.5), yaxt="n", xlab="Paired delta average precision",
     ylab="", main="E14 paired contrasts\n95% cluster-bootstrap CI")
axis(2, at=3:1, labels=contrast_labels, las=1, cex.axis=.8)
abline(v=0,lty=2,col="gray40")
segments(e14_ap$ci95_lower,3:1,e14_ap$ci95_upper,3:1,lwd=2,col="#355c9a")
points(e14_ap$estimate,3:1,pch=19,col="#087f73",cex=1.2)
plot(NA, xlim=c(-.03,.03), ylim=c(.5,3.5), yaxt="n", xlab="Paired delta Recall@5%",
     ylab="", main="Same paired contrasts\n95% cluster-bootstrap CI")
axis(2, at=3:1, labels=contrast_labels, las=1, cex.axis=.8)
abline(v=0,lty=2,col="gray40")
segments(e14_r5$ci95_lower,3:1,e14_r5$ci95_upper,3:1,lwd=2,col="#355c9a")
points(e14_r5$estimate,3:1,pch=19,col="#087f73",cex=1.2)
mtext("H=60 retrospective; test partially_exposed; intervals are paired by customer/review clusters", outer=TRUE, side=1, line=.4, cex=.78, col="gray35")
dev.off()

# E15 horizon sensitivity: same H=60 XGBoost scores applied to changing cohorts.
h <- read.csv(file.path(e15_dir, "test_horizons.csv"), stringsAsFactors=FALSE)
open_png("fig7_10_e15_horizon_sensitivity.png", width=11, height=5.5)
par(mfrow=c(1,2), mar=c(4.5,4.5,4,1), oma=c(3,0,1,0))
matplot(h$horizon_days, cbind(h$n_matured,h$n_labeled), type="b", pch=c(16,17), lty=1,
        lwd=2, col=c("#355c9a","#087f73"), xaxt="n", xlab="Horizon (days)",
        ylab="Orders", main="Cohort size")
axis(1,at=h$horizon_days)
legend("topright",legend=c("Matured","Labeled S_A"),col=c("#355c9a","#087f73"),pch=c(16,17),lty=1,bty="n",cex=.85)
plot(h$horizon_days,h$xgb_ap,type="b",pch=16,lwd=2,col="#7756a8",xaxt="n",
     xlab="Horizon (days)",ylab="Average precision",ylim=c(.15,.20),
     main="Same H=60 model scores\nDifferent test cohorts")
axis(1,at=h$horizon_days)
mtext("Sensitivity only; AP differences do not compare independently fit models", outer=TRUE, side=1, line=.4, cex=.78, col="gray35")
dev.off()

# E1 test-cohort flow with disjoint counts from the canonical cohort_coverage row.
cohort <- read.csv(file.path(e1_dir,"cohort_coverage.csv"),stringsAsFactors=FALSE)
cohort <- subset(cohort,scenario=="primary")
c0 <- cohort[1,]
open_png("fig7_11_e1_test_cohort_flow.png", width=12, height=7)
par(mar=c(4,1,4,1), oma=c(2,0,0,0))
plot(NA,xlim=c(0,8.2),ylim=c(0,5),xaxt="n",yaxt="n",xlab="",ylab="",bty="n",
     main="E1 H=60 test-cohort flow · retrospective\nCandidate → maturity → label → outcome")
box <- function(x,y,w,h,label,fill) {
  rect(x,y,x+w,y+h,col=fill,border="#cfd5dc",lwd=1.5)
  text(x+w/2,y+h/2,label,cex=.78)
}
arrow <- function(x1,y1,x2,y2) arrows(x1,y1,x2,y2,length=.10,angle=22,lwd=1.5,col="#697586")
box(.25,2.15,1.35,1.0,sprintf("Purchase candidates\n%s",format(c0$n_candidate,big.mark=",")),"#eef3f6")
box(2.05,3.15,1.45,.9,sprintf("Matured at H\n%s",format(c0$n_matured,big.mark=",")),"#dceeea")
box(2.05,.95,1.45,.9,sprintf("Right-censored\n%s",format(c0$RIGHT_CENSORED,big.mark=",")),"#f2eee4")
box(4.15,3.15,1.55,.9,sprintf("Labeled S_A\n%s",format(c0$n_labeled,big.mark=",")),"#dceeea")
box(4.15,.85,1.55,1.1,sprintf("Matured, not S_A\n%s\n214 + 11 + 85",c0$n_matured-c0$n_labeled),"#f2eee4")
box(6.35,3.65,1.45,.75,sprintf("Low 1–2 stars\n%s",format(c0$n_positive,big.mark=",")),"#f5e2de")
box(6.35,2.45,1.45,.75,sprintf("Other ratings\n%s",format(c0$n_negative,big.mark=",")),"#e8edf4")
segments(1.6,2.65,1.82,2.65,col="#697586",lwd=1.5)
segments(1.82,1.4,1.82,3.6,col="#697586",lwd=1.5)
arrow(1.82,3.6,2.05,3.6); arrow(1.82,1.4,2.05,1.4)
segments(3.5,3.6,3.9,3.6,col="#697586",lwd=1.5)
segments(3.9,1.4,3.9,3.6,col="#697586",lwd=1.5)
arrow(3.9,3.6,4.15,3.6); arrow(3.9,1.4,4.15,1.4)
segments(5.7,3.6,5.98,3.6,col="#697586",lwd=1.5)
segments(5.98,2.825,5.98,4.025,col="#697586",lwd=1.5)
arrow(5.98,4.025,6.35,4.025); arrow(5.98,2.825,6.35,2.825)
mtext("Matured non-S_A = delivery unobserved 214 + delivered after H 11 + no valid review in H 85; counts reconcile.",outer=TRUE,side=1,line=.5,cex=.78,col="gray35")
dev.off()

# Deterministically selected validation-order grouped TreeSHAP illustration.
local_shap <- read.csv(file.path(out_dir,"single_order_shap_grouped.csv"),stringsAsFactors=FALSE)
local_shap <- local_shap[order(local_shap$shap_raw_margin),]
local_margin <- local_shap$reconstructed_raw_margin[1]
local_base <- local_shap$base_value_raw_margin[1]
local_probability <- local_shap$model_probability[1]
open_png("fig7_13_single_order_development_shap.png", width=11, height=7)
par(mar=c(5,10,4,2),oma=c(2,0,1,0))
barplot(local_shap$shap_raw_margin,names.arg=local_shap$group,horiz=TRUE,las=1,
        col=ifelse(local_shap$shap_raw_margin >= 0,"#087f73","#bd5b46"),border=NA,
        xlim=range(c(-1,1,local_shap$shap_raw_margin)),
        xlab="Grouped TreeSHAP contribution to raw margin (log-odds)",
        main=sprintf("Single-order SHAP illustration · val_tune · H=60\nOrder 919c9191… · model probability %.4f",local_probability))
abline(v=0,lty=2,col="gray40")
mtext(sprintf("Base value %.4f + grouped contributions = raw margin %.4f; development example only, not causal or test evidence.",
              local_base,local_margin),outer=TRUE,side=1,line=.2,cex=.76,col="gray35")
dev.off()

# T18 membership overlap; this is not evidence that a person viewed the metrics.
exposure <- read.csv(file.path(out_dir,"test_exposure_overlap_summary.csv"),stringsAsFactors=FALSE)
exposure <- exposure[order(exposure$overlap_percent),]
open_png("fig7_14_test_membership_overlap.png",width=11,height=5.5)
par(mar=c(5,8,4,2),oma=c(3,0,1,0))
plot(NA,xlim=c(0,100),ylim=c(.5,2.5),yaxt="n",xlab="Share of 25,844 candidate test orders (%)",ylab="",
     main="T18 · recorded overlap with legacy test memberships\nCumulative membership evidence, not human metric exposure")
axis(2,at=2:1,labels=c("Recorded","+ rebuilt"),las=1)
for (i in seq_len(nrow(exposure))) {
  y <- 3-i
  p <- exposure$overlap_percent[i]
  rect(0,y-.28,p,y+.28,col="#087f73",border=NA)
  rect(p,y-.28,100,y+.28,col="#e7ebef",border=NA)
  text(p/2,y,sprintf("%s · %.2f%%",format(exposure$overlap_orders[i],big.mark=","),p),col="white",cex=.9,font=2)
  text(p+(100-p)/2,y,sprintf("%s outside overlap",format(exposure$not_in_overlap[i],big.mark=",")),col="#364152",cex=.9)
}
mtext("Human metric-view history and decision influence are unknown; membership overlap only establishes ID reuse.",
      outer=TRUE,side=1,line=.3,cex=.78,col="gray35")
dev.off()

# Cluster-robust retrospective OR/CI for selected R_A and R_B terms on the same S_B cohort.
glm <- read.csv(file.path(ch4_dir,"e8_r/glm_associations.csv"),stringsAsFactors=FALSE)
terms <- c("multi_seller","item_count","log2_price_plus_one","log2_freight_plus_one","delivery_weeks")
forest <- subset(glm,dataset_slice=="test_S_B" & model %in% c("R_A","R_B") & term %in% terms)
forest <- forest[order(match(forest$term,terms),forest$model),]
forest$label <- c("Multi-seller", "Multi-seller", "Items (+1)", "Items (+1)",
                  "log2(price+1)", "log2(price+1)", "log2(freight+1)", "log2(freight+1)",
                  "Delivery weeks")
forest$y <- rev(seq_len(nrow(forest)))
open_png("fig7_15_r_associations_forest.png",width=11,height=7)
par(mar=c(5,8,4,2),oma=c(3,0,1,0))
plot(NA,xlim=log(c(.8,7)),ylim=c(.4,nrow(forest)+.6),yaxt="n",xaxt="n",
     xlab="Odds ratio (log scale); points and cluster-robust 95% CI",ylab="",
     main="Selected R_A/R_B associations · shared S_B cohort\nRetrospective descriptive models; not causal effects")
axis(1,at=log(c(.8,1,1.5,2,3,5,7)),labels=c("0.8","1","1.5","2","3","5","7"))
axis(2,at=forest$y,labels=paste0(forest$label," · ",forest$model),las=1,cex.axis=.82)
abline(v=log(1),lty=2,col="gray40")
for (i in seq_len(nrow(forest))) {
  col <- if (forest$model[i]=="R_A") "#087f73" else "#355c9a"
  segments(log(forest$ci95_lower[i]),forest$y[i],log(forest$ci95_upper[i]),forest$y[i],col=col,lwd=2)
  points(log(forest$odds_ratio[i]),forest$y[i],pch=19,col=col,cex=1.1)
}
mtext("n=13,246; 1,160 low reviews; customer/review-cluster robust uncertainty. S_B is selected, not all orders.",
      outer=TRUE,side=1,line=.3,cex=.78,col="gray35")
dev.off()

# Separate retrospective model lineage from the currently active Chapter 2 feature generation.
open_png("fig7_12_evaluation_and_active_data_lineage.png", width=14, height=8)
par(mar=c(1.5,1.5,3.5,1.5))
plot(NA, xlim=c(0,14), ylim=c(0,9), xaxt="n", yaxt="n", xlab="", ylab="", bty="n",
     main="Measured source lineage and evaluation boundary\nShared Olist source snapshot; distinct downstream generations")
lineage_box <- function(x,y,w,h,label,fill,border="#cfd5dc",cex=.82) {
  rect(x,y,x+w,y+h,col=fill,border=border,lwd=1.5)
  text(x+w/2,y+h/2,label,cex=cex)
}
lineage_arrow <- function(x1,y1,x2,y2,col="#697586",lty=1) {
  arrows(x1,y1,x2,y2,length=.12,angle=22,lwd=1.7,col=col,lty=lty)
}
lineage_box(3.2,7.25,7.6,1.05,
            "Approved Olist source snapshot\nsource_run=f35607e5… · data_version=1 · manifest=c23710de…\n9/9 CSV digests match the recorded evaluation inputs",
            "#eef3f6",cex=.9)
lineage_box(.35,4.35,6.25,1.75,
            "RETROSPECTIVE EVALUATION LINEAGE\nSource-bound E1/Ch4: G0 254e… · G1 3a77…\nCanonical E1 R1/E14/E15: G0 7470… · G1 22d6…\nH=60 · 13,558 labeled · 1,377 positives · test partially_exposed",
            "#dceeea",cex=.78)
lineage_box(7.4,4.35,6.25,1.75,
            "ACTIVE CHAPTER 2 DATA GENERATION\nRepair run 08901c8f… → feature run d1e9ab9c…\n96,478 clean-order feature rows\nParquet manifest 50d6052c… · crosswalk v10 PASS",
            "#e8edf4",cex=.82)
lineage_arrow(5.3,7.25,3.7,6.1)
lineage_arrow(8.7,7.25,10.3,6.1)
lineage_box(.75,1.65,5.45,1.55,
            "E1 R1 ↔ source-bound E1 comparison\n128,885 order/model/scenario rows matched\nMembership, labels and thresholds exact\nMax score delta: raw 2.22e−16; calibrated 5.00e−16",
            "#f5f7f8",cex=.82)
lineage_box(7.8,1.65,5.45,1.55,
            "Lineage boundary\nScore parity does not mean E1 was refit on\nactive feature_run d1e9ab9c…\nNo result is upgraded to independent validation",
            "#f8e9e7",border="#e0b8b2",cex=.85)
lineage_arrow(3.45,4.35,3.45,3.2)
lineage_arrow(10.5,4.35,10.5,3.2,col="#9b5d52",lty=2)
mtext("Protocol remains draft; test remains partially_exposed. E14/E15 manifests bind to canonical E1 R1 inputs.",
      side=1,line=.2,cex=.82,col="gray35")
dev.off()

cat(sprintf("Generated 15 figures. AP parity against E1: max absolute difference %.3g.\n",
            max(abs(computed_ap - canonical$ap_calibrated[match(models, canonical$model)]))))
