# Dataset Documentation: PJM Hourly Electricity Consumption

## 1. Overview and Source
* **Dataset Name**: PJM Hourly Energy Consumption (PJME Regional Transmission Zone)
* **Original Source**: PJM Interconnection LLC / Kaggle Public Energy Dataset repository
* **Transmission Entity**: PJM is a regional transmission organization (RTO) coordinating the movement of wholesale electricity in all or parts of Delaware, Illinois, Indiana, Kentucky, Maryland, Michigan, New Jersey, North Carolina, Ohio, Pennsylvania, Tennessee, Virginia, West Virginia, and the District of Columbia.
* **Storage Location**: Raw dataset is stored strictly under `data/raw/PJME_hourly.csv` and remains completely unaltered. Processed and feature-engineered datasets are placed in `data/processed/`.

## 2. Dataset Characteristics
* **Time Granularity**: Hourly (1-hour discrete intervals).
* **Target Variable**: Hourly electricity power demand. Original values are measured in Megawatts (MW); for local microgrid / substation simulation, demand is scaled to standard Kilowatts (kW) with configurable baselines.
* **Format**: Comma-Separated Values (CSV).
* **Primary Columns**:
  * `Datetime`: ISO-8601 formatted string (`YYYY-MM-DD HH:MM:SS`).
  * `PJME_MW`: Measured electrical demand at the given hour.

## 3. Data Cleaning and Preprocessing Pipeline
The data engineering pipeline in `ml/preprocessing.py` performs rigorous preprocessing:
1. **Datetime Parsing & Chronological Sorting**:
   * Parses timestamps into pandas `datetime64[ns]` objects.
   * Sorts all records chronologically from oldest to newest.
2. **Duplicate & Missing Value Handling**:
   * Inspects for duplicated timestamps (e.g. Daylight Savings transitions) and computes average across duplicates.
   * Detects missing hourly intervals via complete hourly datetime index reindexing.
   * Forward fills and linearly interpolates small gaps (< 3 hours); isolates larger anomalies.
3. **Outlier Detection & Physics-Based Filtering**:
   * Flags zero, negative, or physically impossible power demand spikes (> 3.5 standard deviations from median).
4. **Feature Engineering (No Future Data Leakage)**:
   * **Temporal Features**: `hour` (0-23), `dayofweek` (0-6), `month` (1-12), `quarter`, `dayofyear`, `is_weekend` (0 or 1).
   * **Cyclical Transforms**: Sine and Cosine encodings of `hour` (\(\sin(2\pi \cdot h / 24)\), \(\cos(2\pi \cdot h / 24)\)) to capture seamless transitions from hour 23 to 0.
   * **Lag Features**: \(t-1\) (previous hour), \(t-2\) (2 hours ago), \(t-24\) (same hour yesterday), \(t-168\) (same hour last week).
   * **Rolling Window Statistics**: 6-hour and 24-hour rolling mean and rolling standard deviation, calculated using strictly closed left windows (`closed='left'`) to prevent lookahead leakage.

## 4. Renewable Energy and Auxiliary Variables
* PJM hourly records represent gross regional electrical load.
* Solar PV generation is modeled using astronomical solar zenith angle, diurnal solar irradiance curves, and simulated local photovoltaic arrays, generating usable renewable output in kW.
* **Net Grid Demand** is computed as:
  $$\text{Net Demand} = \max(0, \text{Gross Consumption} - \text{Usable Solar Generation})$$
* Any simulated or demonstration elements are transparently tagged in the database schema (`is_simulated = True`).
