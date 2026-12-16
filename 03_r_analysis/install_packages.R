# Install required CRAN packages into the R user library.
# Heavy native packages (`arrow`, `mongolite`) are installed separately and non-fatally
# because R scripts automatically fall back to CSV exported by `export_for_r.py`.

repos <- "https://cloud.r-project.org"
user_lib <- Sys.getenv("R_LIBS_USER")
if (nzchar(user_lib)) {
  dir.create(user_lib, recursive = TRUE, showWarnings = FALSE)
  .libPaths(c(user_lib, .libPaths()))
}

core_pkgs <- c("jsonlite", "digest", "filelock", "dplyr", "rstatix", "pROC", "car", "DescTools", "ggplot2")
optional_io_pkgs <- c("arrow", "mongolite")

install_if_missing <- function(pkgs, fatal = TRUE) {
  installed <- rownames(installed.packages())
  missing <- setdiff(pkgs, installed)
  if (length(missing) == 0L) {
    message("Already installed: ", paste(pkgs, collapse = ", "))
    return(invisible(TRUE))
  }
  for (pkg in missing) {
    message("Installing CRAN package: ", pkg)
    ok <- tryCatch({
      install.packages(pkg, repos = repos, lib = .libPaths()[1], quiet = FALSE)
      requireNamespace(pkg, quietly = TRUE)
    }, error = function(e) {
      message("Failed installing ", pkg, ": ", conditionMessage(e))
      FALSE
    })
    if (!ok && fatal) {
      stop("Required CRAN package failed to install: ", pkg)
    }
  }
  invisible(TRUE)
}

install_if_missing(core_pkgs, fatal = TRUE)
install_if_missing(optional_io_pkgs, fatal = FALSE)
cat("Installed package check complete.\n")
