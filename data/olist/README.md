# Olist Brazilian E-Commerce Public Dataset

Linvanta acquired version 2 of the **Brazilian E-Commerce Public Dataset by Olist** from Kaggle on November 12, 2026. Olist describes it as anonymized historical Brazilian marketplace orders from 2016 to 2018. The download used Kaggle's official public dataset service. [Olist on Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)

## Source files and audit

The nine original CSVs are stored byte-for-byte under `raw/`, which Git ignores. Keep this directory local. [Manifest](manifest.json) records row counts, bytes, SHA-256 checksums, column types, and audit results. [Data quality report](reports/data_quality_report.md) documents the key, join, and date checks.

## License and attribution

Kaggle lists the dataset under **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International**. If sharing the dataset or an adaptation, credit Olist, link to the original dataset and license, retain applicable notices, and indicate any changes. Licensed use is noncommercial, and shared adaptations must use the same or a compatible license. [Kaggle license listing](https://www.kaggle.com/olistbr/brazilian-ecommerce/home/) · [CC BY-NC-SA 4.0 terms](https://creativecommons.org/licenses/by-nc-sa/4.0/)

Suggested attribution for these files:

> Brazilian E-Commerce Public Dataset by Olist, version 2, published on Kaggle, licensed under CC BY-NC-SA 4.0. Original CSVs preserved without changes.

## Reacquisition

Open the original Kaggle listing, choose version 2 and download the full ZIP. If Kaggle asks for authentication, sign in to Kaggle in the browser and retry the download. Extract the nine CSVs into `raw/` and compare each file with the manifest checksum. The Kaggle CLI and account credentials were unnecessary for this acquisition.
