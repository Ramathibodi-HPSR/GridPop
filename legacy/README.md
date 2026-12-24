# Legacy

The first version of GridPop, June to September 2025: a layer of Universal Coverage Scheme members only. The scripts in `pipeline/` replaced it in November 2026. Nothing in this repository uses these files, and the notebooks no longer run, because several of their inputs are gone.

| File | What it is |
|---|---|
| `gridded.ipynb` | Built the 100 m covariates and fitted the first model |
| `gridded_adjWorldPop.ipynb` | A variant that rescaled WorldPop 2020 |
| `dasymetric.py`, `process.py`, `requirements.txt` | Functions the notebooks used, and their packages |
| `covariates_2025-06.md` | Covariate sources of the notebooks |
| `pypopRF-1277a23-cli-version.patch` | A local fix to WorldPop's pypopRF, tried at the time |
