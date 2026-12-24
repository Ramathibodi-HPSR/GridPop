# Covariate Metadata

All covariates were extracted from open source dataset and re-crs to EPSG:32647 and resampled to 100m resolution.

| Covariate | Source | Description | Original Resolution | Year/Version |
|-----------|--------|-------------|---------------------|--------------|
| Built-up (NRES + RES) | [GHSL Built-up Surface](https://human-settlement.emergency.copernicus.eu/ghs_buS2023.php) | Total built-up area intensity | 30 arcsec (WGS84) | 2025
| Built-up Non Residential (NRES) | [GHSL Built-up Surface](https://human-settlement.emergency.copernicus.eu/ghs_buS2023.php) | Built-up Surface subset which focuses on non-residential built-up areas, such as commercial, industrial, and public infrastructure. | 30 arcsec (WGS84) | 2025
| Built-up Residential (RES) | Computing from Built-up - NRES | Built-up Surface subset which focuses onresidential built-up areas. | 30 arcsec (WGS84) | -
| Built-up Height (ANBH) | [GHSL Built-up Height](https://human-settlement.emergency.copernicus.eu/ghs_buH2023.php) | Average height of built-up in each grid | 30 arcsec (WGS84) | 2018
| Nightlight | [VRIIS](https://eogdata.mines.edu/nighttime_light/monthly/v10/) | Average radiance values (in nW/cm²/sr) for each grid, representing the amount of nighttime light observed (using .avg_rade9h file) | 15 arcsec (EPSG:4326) | Dec 2024
