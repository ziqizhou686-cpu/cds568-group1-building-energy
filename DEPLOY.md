# CDS568 Group 1: Python + Streamlit website

This folder contains only the building electricity group project.

Public app: https://cds568-group1-energy.streamlit.app/

## Local run

Use Python 3.12, install requirements.txt, then run:

python -m streamlit run app.py

## Public hosting

Deploy this directory as a GitHub repository to Streamlit Community Cloud. Entry point: app.py; Python version: 3.12. The 8.9 MB prepared Parquet and metadata must be included in Git. No hourly CSV download is required. The Dockerfile also supports a standard container host.

The public app requires a running cloud service. A localhost address is local to the current computer and is not a public URL.

Team: ZHOU Ziqi (E and leader), YU Zhenrui (A), LUO Tianrui (B), ZHUANG Jiajun (C), LIANG Tao (D).

Data: BDG2, Miller et al. (2020), https://doi.org/10.1038/s41597-020-00712-x. Source licence preserved in data/LICENSE_BDG2.txt. See DATA_PROVENANCE.md and UNIT_VERIFICATION.md.

Deployment packaging and project-materials panel assisted by OpenAI Codex in December 2026. Original analysis logic and data remain from the group project.

The cloud version stores repeated building/site/use/status labels as categories, groups only observed combinations, avoids redundant prepared-score caching, and releases full daily tables after rendering. Screening rules, numerical precision, source data and eligibility criteria are unchanged. The original 28 unit tests and four AppTest scenarios pass, with scenario outputs matching the pre-deployment baseline. These hosting changes were assisted by OpenAI Codex.
