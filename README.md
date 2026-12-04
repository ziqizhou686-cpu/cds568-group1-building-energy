# CDS568 Group 1 | Building Energy Review

Open the interactive dashboard at https://cds568-group1-energy.streamlit.app/. Facilities managers can choose which buildings and dates to inspect and export the readings and selection criteria. The report and slides are available in the project materials panel.

The course submission is `CDS568_Group1_Submission.zip`. Its Python application, test modules and pinned dependencies correspond to [application-code commit 71e219683c6a579ef8028bbe69327e3212f05dc7](https://github.com/ziqizhou686-cpu/cds568-group1-building-energy/tree/71e219683c6a579ef8028bbe69327e3212f05dc7). The BDG2 source revision is listed under “Rebuild and check”. The report, slides and editable Word copy are in `materials/` in the ZIP.

## Run the included dashboard

Extract the complete submission ZIP. Open a terminal in the folder containing app.py and use Python 3.12. The following PowerShell commands create a fresh local environment and start the app. On macOS or Linux, use python3.12 to create the environment and .venv/bin/python for the following commands.

If the Windows launcher does not list Python 3.12, use the full path to an installed Python 3.12 executable in the first command, e.g. `& "C:\path\to\Python312\python.exe" -m venv .venv`.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe runtime_data.py
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

Follow the local URL printed in the terminal. The metadata, daily Parquet and its manifest are included. After installing the dependencies, the ZIP can run offline. The ZIP also contains the upstream cleaned hourly electricity and metadata CSVs, source licence, Word and PDF report, slides, analysis_results (full-cohort tables), exports (CSV files saved through the dashboard), and evidence (audit results, scripts and source pointers). The public repository omits the large hourly input and the offline evidence collection.

## Rebuild and check

Run the following commands from the same directory with the virtual environment's Python. The download command verifies the SHA-256 of each existing input or restores an absent file from **9b97ccbe90096aff42ed4fd6493bf7ae692d7118**. It leaves the original acquisition record intact. The original first-download date is unknown.

~~~text
python download_data.py
python prepare_data.py
python runtime_data.py
python generate_findings.py
python -m unittest discover
~~~

The two inputs are data/electricity.csv and data/metadata.csv. The daily output and its manifest are in data/processed. The findings program writes analysis_results. The default full-period results are 1,047,761 eligible building-days across 1,571 buildings, 24,031 flagged days and 12,279 review periods. For the audit commands and case exports included with the offline submission, see evidence/README.md in the ZIP.

## Repeat the report cases

Use all sites and uses, 1 January 2016 through 31 December 2017, at least 18/24 hours and a high-score cutoff of 3.5. In Portfolio, select the first row of the **review periods** table, Rat_education_Elsie, 31 May through 28 June 2016. Building detail includes 14 days of context on either side. Return to Portfolio and download review periods to retrieve every period in the portfolio scope. For Figure 4, select site Rat and primary use Public services. Compare Total reading with Mean per eligible day per m² and download each ranking. The chart shows the top 12 and each CSV contains all 92 buildings.

## Data, methods and software

Miller et al. (2020), Building Data Genome Project 2, https://doi.org/10.1038/s41597-020-00712-x. The supplied source notice is in data/LICENSE_BDG2.txt. DATA_PROVENANCE.md and UNIT_VERIFICATION.md document the processed data, source checksums and kWh units. The modified z-score basis is described by NIST at https://www.itl.nist.gov/div898/handbook/eda/section3/eda35h.htm. The project uses an upper-tail threshold and a separate **Large-increase cue** when a reading exceeds ten times a positive historical median. Statuses, counts and periods guide follow-up. In prepared data and analysis_results, stable_baseline_shift and stable_baseline_days are legacy machine names for the cue and its count. The interface and its review-period downloads use the new label. The report cites the team implementation, tools and Codex assistance.
