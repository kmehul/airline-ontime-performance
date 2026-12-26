# Airline On-Time Performance: Monthly Reporting for US Airlines, with an India Module

## What this project does

Airlines, airports and regulators review punctuality every month to decide where to act: which schedules are too tight, where delays spread through the day, who controls each delay, and which routes to fix first. This project produces that monthly review for US airlines from official flight records (about 21 million flights over 36 months, processed with Spark on Databricks), checks those records against a second official source, and turns each finding into a specific recommendation. A matching review covers India, built from the aviation regulator's published reports. The nonstop flights between India and the US, the only flights both regulators count, link the two. It runs as a production pipeline: each month it collects the newly published data, checks it, loads it into a PostgreSQL database, and updates a public website, a Tableau dashboard and an Excel scorecard.

## How it works

1. **Collect.** A scheduled GitHub Actions workflow checks each source for a newly published month or quarter, downloads the files, verifies them (file size, contents and the month they cover) and stores the originals unchanged in a Databricks storage volume.
2. **Process on Databricks.** Spark turns the raw files into tables in three layers: records as delivered (bronze); typed, cleaned and checked records (silver); and monthly summaries by airline, airport, route and departure hour (gold). DGCA's monthly PDF reports and quarterly Excel tables are read into tables in the same job. The 21 million individual flight records stay here.
3. **Store and model in PostgreSQL.** The monthly summaries, the US flight counts and the India tables are loaded into staging tables in a PostgreSQL database hosted on Neon, checked there, and only then moved into the star schema that the website and dashboard read. Airline names and group memberships keep their full history, and every load is recorded in a load log.
4. **Analyze.** SQL views in PostgreSQL answer the six questions below and produce the recommendations.
5. **Present.** A website built with Next.js and hosted on Vercel reads the database on its server, never from the visitor's browser, and keeps each page cached until the next monthly load. A Tableau Public dashboard refreshes from a Google Sheet that the pipeline updates, and the Excel scorecard can be downloaded from the website.

## The six questions

Each question ends in recommendations that name the change, where and when it applies, who owns it, the effect measured on past flights, and the measure the monthly report tracks to show whether it worked. Trends and seasonal patterns are reported every month as the baseline for all six.

1. **Schedules that are too tight.** On which airline routes do flights regularly take longer than scheduled? For each airline, route and month, how many extra scheduled minutes would bring the route up to the national on-time rate, and how many more flights would have arrived on time with them? Owner: airline schedule planning.
2. **Delays that spread through the day.** Which airlines and hub airports lose the most on-time performance to late-arriving aircraft, at what times of day, and from which inbound routes? Owner: airline network operations.
3. **Who controls each delay.** For each airport, how are delay minutes and cancellations split between the airline, the airport and air traffic control system, extreme weather and security, and in which hours is ground congestion worst? Owners: airline station managers and airport operators.
4. **Where to act first.** Which airline-airport pairs need attention first? A pair qualifies when its on-time rate sits below the national rate beyond chance or its year-over-year change is unusual, and qualifying pairs are ranked by the estimated number of passengers on late flights. Owners: airline operations leadership and the regulator.
5. **India.** Where should Indian airlines and the regulator focus? Which airlines and airports fall short on punctuality, cancellations and passenger complaints, which complaint types are rising, and what on-time level do the 10 busiest US airports reach under India's own definition? Owners: Indian airlines and DGCA.
6. **India-US routes.** On the nonstop routes between India and the US, which routes, months and directions fly nearly full, and which fly with many empty seats? How have the seats on offer, and each airline's share of the passengers, changed over the period? Owner: airline network planning.

## The data

| Source | What it contains | Coverage used | Link |
|---|---|---|---|
| US flight records (Bureau of Transportation Statistics, On-Time Performance) | One row per scheduled domestic flight by the largest US airlines: scheduled and actual times, taxi times, the aircraft's tail number, delay minutes, delay causes, cancellations and diversions | The latest 36 months, refreshed monthly (November 2023 to October 2026 at the first full download, on 26 December 2026); about 0.6 million flights a month (608,389 flights by 12 airlines in August 2026) | [BTS TranStats](https://www.transtats.bts.gov/DatabaseInfo.asp?QO_VQ=EFD) |
| US flight counts (Bureau of Transportation Statistics, T-100 Domestic Segment) | Flights flown, seats and passengers by airline, route, aircraft type and month, reported separately by the airlines | The same window, running about a month behind the flight records (through September 2026 at the first full download) | [BTS TranStats](https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=FIM&QO_fu146_anzr=Nv4%20Pn44vr45) |
| India's monthly airline reports (Directorate General of Civil Aviation, DGCA) | Monthly PDF reports with on-time rates by airline and airport, cancellations and their reasons, passenger complaints, delay reasons, passengers carried and load factors | The latest 36 months, one report per month (November 2023 to October 2026 at the first full download) | [DGCA reports](https://www.dgca.gov.in/digigov-portal/?page=4264/4206/sericename) |
| US international flight counts (Bureau of Transportation Statistics, T-100 International Segment) | Flights flown, seats and passengers on nonstop flights between US and foreign airports, by airline, route, aircraft type and month, reported by US and foreign airlines | India-US routes in the same window; the US airlines' figures arrive about three months after the month ends and Air India's about eight months after (through September 2026 and April 2026 at the first full download) | [BTS TranStats](https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=FJE&QO_fu146_anzr=Nv4%20Pn44vr45) |
| India's quarterly international traffic tables (DGCA) | Excel tables of passengers and freight to and from India by airline, by country and by city pair | The same window, one set per quarter (the fourth quarter of 2023 to the third quarter of 2026 at the first full download) | [DGCA quarterly tables](https://www.dgca.gov.in/digigov-portal/?page=4268/4207/servicename) |

The US sources are US government data in the public domain. DGCA's [copyright policy](https://dgca.gov.in/digigov-portal/jsp/dgca/footerLink/WebsitePolicy.jsp) allows reuse free of charge when the material is reproduced accurately and credited. The numbers in DGCA's monthly reports are stored as text inside the PDFs, so they are read out into tables without manual typing, and the quarterly international tables are published as Excel files.

**Things to know about the data**

- US delay causes are recorded only for flights that arrived 15 or more minutes late.
- DGCA rated airline punctuality at four big-city airports (Bengaluru, Delhi, Hyderabad, Mumbai) in 2023 and 2024, and at ten airports by 2026. Comparisons over time therefore use each airline's results at those four airports, which every report includes.
- Some DGCA measures, such as flights delayed over two hours, appear only in the newer reports, so their history is shorter.
- Airline names in DGCA reports change across the period because of the Air India group mergers in late 2024 (AirAsia India appears as Air Asia, then AIX Connect, then inside Air India Group), and the same airline is sometimes spelled two ways. A lookup table maps every printed name to one airline.
- DGCA does not publish flight counts, so its rates cannot be combined across airlines or airports.
- The sources publish at different speeds: DGCA's monthly reports about 4 weeks after a month ends, its quarterly international tables about 7 to 10 weeks after a quarter ends, the US flight records about 7 to 8 weeks, the US flight counts about 3 months, and Air India's US figures about 8 months. Anything that combines sources uses only the periods all of them cover.
- DGCA's website lists two quarterly tables that its storage does not have: the airline table for January to March 2025 and the city-pair table for January to March 2026. Until DGCA adds them, the India-US comparison for those two quarters goes without its airline part (2025) and its city-pair part (2026); each run checks for the files again.
- The US international figures cover nonstop flights only, and DGCA's country and city-pair figures count passengers by where the flight goes, so travelers who change planes in another country are not part of the India-US figures in either source.
- Foreign airlines, including Air India, report flights flown, seats and passengers but not scheduled flights or flight times, so cancellations and flight times on the India-US routes are available for the US airlines only.

## Definitions

- **On time (US):** arrived less than 15 minutes after the scheduled time, the official US definition. Cancelled and diverted flights count as not on time, as in BTS's own published figures.
- **On time (India):** departed no more than 15 minutes after the scheduled time, DGCA's definition. For the US-India comparison, US flights are also measured this way.
- **Cancellation rate:** cancelled flights divided by scheduled flights.
- **Scheduled flight time:** the gate-to-gate time the airline schedules for a flight. A route is scheduled too tightly when its flights regularly take longer than scheduled.
- **Delay spread:** a flight delayed because the same aircraft arrived late from its previous flight. The previous flight is found by the aircraft's tail number and its scheduled times that day.
- **Who controls a delay:** the delay causes recorded for US flights, grouped by owner: the airline (crews, maintenance, ground handling, cleaning, fueling, baggage), the airport and air traffic control system (non-extreme weather, airport operations, heavy traffic, air traffic control), extreme weather, and security. Delays from late-arriving aircraft are traced back under delay spread.
- **Ground congestion:** taxi-out time above the airport's usual minimum that month (its 20th-percentile taxi-out time).
- **Passengers on late flights (estimate):** late flights on a route multiplied by that airline's average passengers per flight on the route that month, from the second US source.
- **Seats filled (load factor):** passengers divided by seats on the flights flown, by airline, route, direction and month.
- **Changes over time:** month-over-month and year-over-year changes are both reported. Only the year-over-year change is used to flag unusual months, because month-over-month changes include normal seasonal swings.

## Choices that affect the results

Each choice is rerun with a second setting to show whether a finding depends on it.

| Choice | Setting used | Why | Rerun with |
|---|---|---|---|
| Lateness threshold | Less than 15 minutes late counts as on time | The official definition | 30 minutes |
| Calling an airline or airport "below average" | Only when its whole margin of error sits below the national rate (95% confidence, Wilson interval) | Keeps every airport in the analysis without letting small airports rank worst by chance | 99% confidence |
| Calling a change "unusual" | A year-over-year change larger than 2 standard deviations of that airline's or airport's usual year-over-year changes | Comparing with the same month last year removes seasonal swings; 2 and 3 standard deviations are the usual warning and action limits in quality control | 3 standard deviations |
| Flights included from the flight counts source | Scheduled passenger service only | Matches what the flight records cover | Adding charter flights |
| Time window | The latest 36 months, moving forward each month | Every calendar month appears three times, enough to tell a seasonal pattern from a one-off month | The latest 24 months only |
| Calling an India result "unusual" | Outside that airline's or airport's range over the previous 12 months | DGCA publishes no flight counts, so each series' own recent range is the yardstick; 12 months covers every season | The previous 6 months |
| US airports in the US-India comparison | The 10 busiest US airports each month | Mirrors DGCA's ten airports | All US airports |
| Target for schedule changes | The national on-time rate for that month | A target taken from the data itself, not set by hand | The on-time rate of the top quarter of routes |
| An airport's usual minimum taxi-out time | Its 20th-percentile taxi-out time that month | Close to the time a departure takes with no queue | The 10th percentile |
| Calling an India-US route "nearly full" | 90% or more of seats filled in the month | At this average many individual flights sell out, so some travelers cannot get a seat | 85% |
| Calling an India-US route "underused" | Less than 65% of seats filled in the month | About one seat in three flies empty | Less than 70% |

## Data checks

Every month, each check reports how many rows fail it, so a change in data quality is visible. The results are stored in the load log, and a failed check stops the run before anything is published.

- **US flight records (run with Spark on Databricks):** the late-arrival flag agrees with the delay minutes; delay causes add up to the total delay; cancellation reasons appear only on cancelled flights; no flight appears twice.
- **US sources against each other:** flights operated by each airline on each route each month match the flights flown in the second source, with diverted flights as the known difference.
- **US and India figures against each other:** each quarter, passengers between India and the US as DGCA reports them (by city pair, by country, and by airline for the US airlines) are compared with the US figures for the same flights. A quarter is compared once both sources include every airline, and every difference is listed.
- **India tables:** reason percentages add up to 100; market shares add up to 100; complaint rates recompute from complaint counts and passengers carried; every printed airline name maps to one airline.

Before the build, the core fields were confirmed in real downloaded files: the US data for August 2026 and the DGCA reports for October 2023, September 2024 and September 2026, and, for the India-US question, the US international flight counts for January to September 2026 and DGCA's quarterly international tables for 2026. Every field is checked again on each load, and a missing field stops the run. Some fields are blank by design, for example delay causes on flights that were not late.

## Running in production

- **Monthly schedule.** The pipeline runs on a schedule and can also be started by hand. It processes only months it has not loaded yet, so a rerun never duplicates data.
- **Checks before publishing.** Automatic tests run on every code change. Each month's data is loaded into staging tables and checked there; only when every check passes is it moved, in one step, into the tables the website and dashboard read. A failed check stops the run and sends an email alert, and the published numbers stay as they were.
- **History.** Monthly results are added, not overwritten. If a source corrects a past month, that month is reloaded and the load log records the change. Airline names and group memberships keep every version with start and end dates (a Type 2 slowly changing dimension), so each month shows the airlines as they were at the time. Airport details are corrected in place (Type 1).
- **Website updates without a rebuild.** After a successful load, the pipeline tells the website that the data has changed, and pages refresh from the database on the next visit. If the database cannot be reached, the last good pages stay up.
- **Security.** Passwords and keys are kept in GitHub's and Vercel's secret settings, never in the code, and the website connects with a read-only database user.
- **No manual downloads.** DGCA's monthly report file names follow no fixed pattern and the US flight counts come from a web form, so the downloader takes each report's address from DGCA's website and fills in the form the way a browser does.
- **Cost.** Every service runs on its free plan.

## Out of scope

- **Forecasting and predictive models.** The project reports and explains past performance; it does not predict future months.
- **Passenger-level analysis.** The sources describe flights, not passengers.
- **Costs, fares and revenue.** None of the sources contains them.
- **Other international flights, and punctuality on any international flight.** Apart from the India-US routes, the project covers domestic flights only. Neither regulator publishes punctuality for international flights, so the India-US routes are measured on seats and passengers.
- **Journeys with a change of planes abroad.** Both sources count flights, not whole journeys, so travelers connecting through another country are not part of the India-US figures.

## Deliverables

- **Architecture diagram:** the pipeline from sources to website, kept in the repository.
- **Pipeline (Python and GitHub Actions):** a monthly workflow that detects newly published months and quarters, downloads and verifies the files, runs the Databricks job, loads PostgreSQL, runs the checks, refreshes the website, the dashboard data and the scorecard, and records every load; plus automatic tests on every code change.
- **Databricks (PySpark and Spark SQL):** the bronze, silver and gold tables, the flight-level checks, the readers for DGCA's reports and tables, and the monthly summaries.
- **PostgreSQL on Neon:** table definitions (staging tables, star schema, airline history, load log), loading, the remaining checks, and one query per question.
- **Website (Next.js on Vercel):** the month's headline numbers and recommendations, a page for every airline and large airport, schedule gaps by route, delay spread by hub and hour, delay ownership by airport, the ranked action list, the India-US routes, data quality and the cross-checks, the India scorecard, the method, and the Excel scorecard download.
- **Dashboard (Tableau Public):** on-time trends and seasonal patterns, schedule gaps, delay spread, delay ownership, rankings with margins of error at 15 and 30 minutes, the ranked action list, the cross-checks, the India scorecard with the US comparison, and the India-US routes.
- **Excel:** a monthly scorecard workbook with live formulas and the ranked action list.
- **Documents:** README, data dictionary, monthly runbook, findings, recommendations and a reproduction guide.

## Tools and methods

- **Languages:** Python; SQL (PostgreSQL and Spark SQL, including window functions for month-over-month and year-over-year changes); TypeScript
- **Python libraries:** pandas, PySpark, requests (downloads the source files), Beautiful Soup (reads the TranStats download form and DGCA's web pages), the Databricks SDK for Python (stores the files in Databricks), pdfplumber (reads the DGCA PDF reports), openpyxl (reads DGCA's quarterly Excel tables), psycopg (connects to PostgreSQL), pytest (automatic tests)
- **Data processing:** Databricks Free Edition with Apache Spark and Delta Lake
- **Database:** PostgreSQL, hosted on Neon
- **Automation and version control:** GitHub Actions (the monthly run and the tests on every code change), Git and GitHub
- **Website:** Next.js with Tailwind CSS, shadcn/ui and Recharts, hosted on Vercel
- **Dashboard:** Tableau Public, fed from a Google Sheet that the pipeline updates, because Tableau Public refreshes automatically only from Google Sheets
- **Reporting:** Excel
- **Diagrams:** draw.io
- **Statistical methods:** Wilson score intervals for margins of error, standard-deviation limits for unusual year-over-year changes, and rank correlation between the 15-minute and 30-minute rankings
