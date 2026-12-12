Dutch TTF
Source: https://ng.investing.com/commodities/dutch-ttf-gas-c1-futures-historical-data
Date downloaded: November 20, 2026
Details: daily futures, front-month contract TFAc1, from 1 December 2017 to 31 December 2025, analysis only uses Price
Currency: EUR

Carbon Prices
Source: https://www.eex.com/en/market-data/market-data-hub/environmentals/eex-eua-primary-auction-spot-download
Date downloaded: November 20, 2026
Publishing date: 7 January 2026
Currency: EUR
Details: Analysis only uses successful auctions and carries forward last auction prices during gaps between auctions, only T3PA contract is used, same day auctions are averaged into one daily price

MIBGAS
Source: https://www.mibgas.es/pt/file-access
Date downloaded: November 27, 2026
Currency: EUR
Details: Iberian gas cap active between 15 June 2022 to 31 Dec 2023 with gas price = min(lagged MIBGAS, monthly reference price)

Fingrid
Source: https://data.fingrid.fi
Date downloaded: November 27, 2026
Details: Value at the first hour of January, local time

GB day-ahead price (N2EX, Nord Pool), 2020 to 20 Sep 2021
Source: original paper dataset, data/market_impact_renewables.csv (column "Day-Ahead Nordpool Price"; the paper's data came from EnAppSys)
Currency: GBP
Details: half-hourly rows in UK local time; the auction is hourly, so only full-hour rows are used. The repeated autumn clock-change hour appears only once and cannot be assigned, so it is dropped. Used up to 20 Sep 2021 22:00 UTC, where the NESO file starts. Matches the NESO file exactly in all 22,624 overlapping hours (Sep 2021 to Apr 2024).

GB day-ahead price (N2EX, Nord Pool), from 20 Sep 2021
Source: https://www.neso.energy/data-portal/day-ahead-power-exchange-prices-nordpool
Date downloaded: November 30, 2026
Currency: GBP
Details: hourly, times in UTC, coverage 20 Sep 2021 22:00 UTC to 30 Nov 2026. NESO keeps a rolling 5 years only, so earlier months will drop out of future downloads. GB data publication on the ENTSO-E Transparency Platform stopped on 15 June 2021 (post-Brexit), so ENTSO-E cannot be used. The original paper used the APX (EPEX) day-ahead price as its main price; N2EX is used here because it is the only freely available series.

ECB euro reference exchange rate (GBP)
Source: https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.GBP.EUR.SP00.A
Date downloaded: November 30, 2026
Unit: GBP per 1 EUR
Details: daily on ECB business days, carried forward over weekends and holidays. GBP values are converted to EUR by dividing by the rate of the delivery day (local date).

UK NBP gas
Source: https://uk.investing.com (UK NBP Natural Gas Quarterly Futures, historical data)
Date downloaded: November 30, 2026
Currency: GBP (pence/therm), converted to EUR/MWh
Details: daily, front-quarter contract, 2 December 2019 to 31 December 2025, analysis only uses Price. Investing.com offers no monthly NBP series, so the quarterly contract is used (the other zones use front-month TTF). Conversion: 1 therm = 29.3071 kWh, then the ECB rate of the trading day.

UK ETS auctions
Source: ICE Report Center, report 278 "UK Emissions Auctions" (https://www.ice.com/report/278), PDF export
Date downloaded: November 30, 2026
Currency: GBP/t, converted to EUR/t with the ECB rate of the auction day
Details: 116 auctions, 19 May 2021 to 10 December 2025, every two weeks (four-week Christmas breaks). Auction clearing prices are carried forward between auctions. One auction (6 October 2021) sold only 4,149,000 of 5,187,500 allowances but still set a valid clearing price, so it is kept. Before 19 May 2021, GB uses the EU ETS auction prices.

GB wind and solar day-ahead forecast (Elexon, BMRS dataset DGWS)
Source: https://data.elexon.co.uk/bmrs/api/v1/forecast/generation/wind-and-solar/day-ahead (processType "day ahead", downloaded with data_pipeline/download_elexon_dgws.py)
Date downloaded: 30 November 2026
Unit: MW
Details: half-hourly, UTC, columns Solar, Wind Onshore, Wind Offshore; published at about 16:45 UTC on the day before delivery (after the day-ahead auction, as for ENTSO-E forecasts in the other zones). Saved in data/raw/entsoe/GB/ in the ENTSO-E file layout so the same cleaning code applies; the folder name does not mean the data are from ENTSO-E. Requests limited to 7 days; overlapping rows removed, latest publication kept. Solar matches NESO's embedded solar forecast closely (median ratio 0.96 to 0.99 in test weeks of June 2024 and January 2025). 2020 to 14 June 2021: the same series is also available from ENTSO-E (GB publication stopped on 15 June 2021). Both copies match exactly in all 23,902 half hours where both exist, so ENTSO-E is used where available and Elexon fills the rest (data_pipeline/merge_gb_wind_solar.py; raw copies kept as entsoe_ and elexon_ files). Elexon's stored history misses whole days that ENTSO-E has (32 days in 2020 to June 2021). Days missing from both sources and left missing: 30 April 2021; 7 days in June to December 2021; 53 days in 2022; 3 days in 2023 (16 January, 9 April, 14 September); 21 February 2024; 9 February 2025. Elexon has no forecast of any process type for these days. Wind Onshore includes embedded wind (always at or above NESO's embedded wind forecast, about 2.2 times it on average).

GB day-ahead load forecast, 1 January 2020 to 31 March 2021 (ENTSO-E)
Source: ENTSO-E Transparency Platform, day-ahead total load forecast for GB (via entsoe-py, same as other zones)
Date downloaded: 30 November 2026
Unit: MW
Details: GB publication on ENTSO-E stopped on 15 June 2021. Used until 31 March 2021; from 1 April 2021 the NESO-based series below is used. In the overlap (1 April to 14 June 2021) the two series differ by -0.04% on average in daily means (standard deviation 0.8%, correlation 0.994).

GB national demand day-ahead forecast (NESO, from 1 April 2021)
Source: https://www.neso.energy/data-portal/day-ahead-half-hourly-demand-forecast-performance (file 1b-incentive.csv)
Date downloaded: 30 November 2026
Unit: MW
Details: half-hourly national demand forecast as published via BMRS, from 1 April 2021; published about 08:45 to 09:45 UTC on the day before delivery. National demand excludes embedded generation, so embedded wind and solar forecasts are added back to get total load. The "Datetime" column is not usable (labelled UTC but follows clock changes, with repeated values in October), so times are built from Date and Settlement_Period. Days whose settlement period numbering is broken (31 October 2021 and 30 October 2022) are dropped.

GB embedded wind and solar forecasts (NESO)
Source: https://www.neso.energy/data-portal/embedded-wind-and-solar-forecasts (Embedded Solar and Wind Forecast Archive 2020 to 2025)
Date downloaded: 30 November 2026
Unit: MW
Details: every published forecast run (hourly runs, 0 to 14 days ahead) for distribution-connected wind and solar, which NESO cannot meter. data_pipeline/extract_neso_embedded.py keeps, for each half hour, the latest run at or before 09:00 UTC on the day before delivery, so it is known at about the same time as the national demand forecast. Output: data/raw/neso/embedded_forecast.csv. The resulting total load (national demand + embedded wind + embedded solar) was compared with Elexon's total load day-ahead forecast (DATL), which only exists from 2024: no consistent difference in sign (test weeks June 2024 and January 2025), with daily differences from -10.7% to +4.9%.

GB installed wind and solar capacity (DESNZ)
Source: https://www.gov.uk/government/statistics/regional-renewable-statistics (Regional Statistics 2003-2025: Installed Capacity)
Date downloaded: 30 November 2026
Unit: MW
Details: capacity at 31 December by country; GB = England + Wales + Scotland (Northern Ireland excluded; about 110 MW of capacity not attributed to any country is also excluded). Offshore wind is allocated to the country where the cable comes ashore. The value at the end of year Y is used as the January value of year Y+1, then interpolated monthly as for the other zones. The 2022 sheet labels its last rows "Other" and "Total" instead of "Other Sites" and "UK Total"; the code only uses the country rows. GB solar rises unusually fast between the end of 2022 and the end of 2023 (14.3 to 17.1 GW); this edition revised 2020 to 2024, so part of the jump may be data revisions.

ECB euro reference exchange rate (USD)
Source: https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.USD.EUR.SP00.A
Date downloaded: 30 November 2026
Unit: USD per 1 EUR
Details: daily on ECB business days, carried forward over weekends and holidays. Used to convert the API2 coal price from USD to EUR with the rate of the trading day (same method as the GBP rate).

Coal price (API2 Rotterdam)
Source: https://uk.investing.com/commodities/rotterdam-coal-futures (historical data)
Date downloaded: 30 November 2026
Currency: USD/t, converted to EUR/t
Details: daily, front-month contract ATWMc1, 2 December 2019 to 31 December 2025, analysis only uses Price. No gaps longer than a weekend; many days show zero volume, so those prices are settlement values. Lagged by two days like gas and carbon. Used as an extra control for DE_LU and PL only.

GB battery storage capacity (DUKES 5.16)
Source: https://www.gov.uk/government/statistics/electricity-chapter-5-digest-of-united-kingdom-energy-statistics-dukes (Energy storage overview, DUKES 5.16)
Date downloaded: 30 November 2026
Publishing date: 30 July 2026
Unit: MW (power capacity)
Details: table 5.16.C, row "Battery storage - grid scale", annual values to 2025 (2025: 7,512 MW). Excludes behind-the-meter batteries (domestic and commercial). UK total including Northern Ireland, as DUKES has no Northern Ireland split (unlike GB wind and solar capacity). Assumed to be end-of-year values: the value for year Y is used as the January value of Y+1 and interpolated monthly, the same timing as wind and solar capacity. Revisions period 2017 to 2024.

FR battery storage capacity (RTE)
Source: https://analysesetdonnees.rte-france.com/system/files/graphDownloads/RTE_PAD_battery_capacity.csv
Date downloaded: 30 November 2026
Unit: MW (injection capacity)
Details: one value per year, 2019 to 2025 (2025: 1,612 MW); semicolon-separated with decimal commas. Assumed to be end-of-year values and used like the GB series (value for year Y = January of Y+1, interpolated monthly). 2020 is lower than 2019 (28 vs 42 MW) as published.

DE_LU battery storage capacity (Battery Charts, RWTH Aachen)
Source: https://battery-charts.rwth-aachen.de (large-scale storage, cumulative storage power, CSV download bessCumulativePowerChart.csv)
Date downloaded: 30 November 2026
Unit: GW, converted to MW
Details: column "Large-scale Storage" (systems of 1,000 kWh and above), month-end values based on the Federal Network Agency's Market Data Register (MaStR). The value at the end of month m is used for month m+1. Recent months may still be revised upward because of late registrations. The energy series (GWh) from the same site is not used, so that DE_LU measures power like GB and FR. Licensed CC BY 4.0.

Hydro reservoir filling (ENTSO-E)
Source: ENTSO-E Transparency Platform, aggregated filling rate of water reservoirs and hydro storage plants (via entsoe-py, data_pipeline/download_extras.py)
Date downloaded: 30 November 2026
Unit: MWh
Details: one value per week and bidding zone, 2019 to 2025, for ES, FR, FI, NO_1 to NO_5 and SE_1 to SE_4 (published per bidding zone, not per country). ES and FR use their own value; FI and DK_1 use the Nordic total (FI + NO_1-NO_5 + SE_1-SE_4). Weeks start on Monday 00:00 Central European time (FR stamps summer weeks at 22:00 UTC, the others always at 23:00 UTC), so weeks are matched by their Monday date. Missing weeks are filled with the last available week: FR weeks of 9 and 16 May 2022, all SE zones week of 28 December 2020. Every hour gets the value of the previous week (one week lag).

Nuclear outages (ENTSO-E)
Source: ENTSO-E Transparency Platform, unavailability of generation units (via entsoe-py, data_pipeline/download_extras.py)
Date downloaded: 30 November 2026 (ES 2022 downloaded again after a timeout)
Unit: MW
Details: all outage messages for DE_LU, FR, ES and FI, 2020 to 2025; outage queries cannot be filtered by production type, so only rows with plant type "Nuclear" are saved. Messages marked "Cancelled" are dropped and the highest revision of each message is kept. Unit capacity is the nominal power stated in the messages; for FR the units add up to IAEA's totals (63,130 MW in January 2020, 61,370 MW after Fessenheim). Each unit counts once per minute with its largest unavailable MW. Known gap: Loviisa (FI) outages are mostly not published on ENTSO-E (8 messages in six years), and Loviisa is reported per generator (248 MW of about 507 MW per reactor), so FI available capacity is about 500 MW below actual generation in most months (a constant offset).

GB nuclear outages (Elexon REMIT)
Source: https://data.elexon.co.uk/bmrs/api/v1/remit/list/by-event and /remit/{messageId} (data_pipeline/download_elexon_remit.py)
Date downloaded: 30 November 2026
Unit: MW
Details: REMIT messages of type UnavailabilitiesOfElectricityFacilities with fuel type Nuclear, latest revision only, events overlapping 31 December 2019 to 1 January 2026; requests limited to 7 days, so queried week by week. Used for the whole period instead of ENTSO-E (GB publication on ENTSO-E stopped on 15 June 2021). 2,690 messages; only "Active" messages are used (454). Including the 2,236 "Dismissed" messages puts available capacity below actual GB nuclear generation (NESO) in most months, so they describe outages that did not happen as announced. With Active messages only, available capacity is on average about 950 MW above generation (correlation 0.84). Outage profiles give available capacity per half hour; messages without a profile use the event period and its available capacity. Units T_WBURB-41/43 (West Burton B, a gas plant) carry fuel type Nuclear and are dropped; asset DNGB22 without the T_ prefix duplicates T_DNGB22 (all Dismissed).

Nuclear reactor openings and closures, 2020 to 2025
Source: World Nuclear Association reactor database, based on IAEA PRIS (https://world-nuclear.org/nuclear-reactor-database/summary/Germany, https://www.world-nuclear.org/country/default.aspx/France, https://www.world-nuclear.org/country/default.aspx/United%20Kingdom); Olkiluoto-3 from IAEA PRIS (https://pris.iaea.org/PRIS/CountryStatistics/CountryDetails.aspx?current=FI)
Date downloaded: 30 November 2026
Details: file data/external/source/nuclear/reactor_changes.csv, one row per reactor that opened or closed (17 rows), with the unit name as used in the outage data. A new reactor counts from its first grid connection (Olkiluoto-3: 12 March 2022; Flamanville 3: 21 December 2024), a closing reactor up to and including its permanent shutdown date. Outage messages outside these dates are ignored (GB closures are published as outages until 2050, Fessenheim until 2099). ES had no openings or closures. GB unit codes were matched to reactors by the start dates of their closure outages (T_HUNB-7 = Hunterston B 1, T_HINB-8 = Hinkley Point B 2). IAEA PRIS pages for the other countries redirect to a new site that could not be read, hence the WNA pages.

Neighbour load, wind and solar forecasts (ENTSO-E)
Source: ENTSO-E Transparency Platform, day-ahead total load forecast and day-ahead wind and solar forecast (via entsoe-py, data_pipeline/download_neighbours.py)
Date downloaded: 30 November 2026
Unit: MW
Details: for all directly connected neighbours that are not study zones (AT, BE, CH, CZ, DK_2, EE, IT_NORD, LT, NL, NO_2, NO_4, PT, SE_1, SE_3, SE_4, SK), 2020 to 2025 in UTC windows with a one-day margin; NL and SE_3 were already downloaded on 27 November 2026. Study zones use their own files; GB as a neighbour uses the GB series above. IE_SEM is not included (no load forecast after 2021). Links count from their opening date (BE-DE ALEGrO 18 November 2020, NordLink 9 December 2020, GB-NO_2 1 October 2021, Viking 29 December 2023). Wind or solar a neighbour does not publish counts as 0 (e.g. CZ wind), as does the time before a series starts (EE solar from 2021, SE_3 solar from late 2021). Gap rule: [to be completed once the download is checked].

Public holidays
Source: Python package holidays (https://pypi.org/project/holidays/), version as in uv.lock
Details: national public holidays per zone (DE, FR, DK, PL, ES, FI); GB uses the union of England, Wales, Scotland and Northern Ireland. An hour is a holiday if its local date is one.