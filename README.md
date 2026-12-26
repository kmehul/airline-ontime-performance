# Airline On-Time Performance: Monthly Reporting for US Airlines, with an India Module

A monthly on-time performance review for US airlines that turns official flight records into specific recommendations: which schedules are too tight, where delays spread through the day, who controls each delay, and which routes to fix first. The flight records are cross-checked against a second official source, and a matching review covers India, built from the aviation regulator's (DGCA) published reports.

Status: data collection built and scheduled monthly; processing and reporting in progress.

- Project scope (questions, data, definitions and the choices that affect the results): [docs/Project_Scope.md](docs/Project_Scope.md)
- Data status (what has been collected, refreshed after each full monthly run): [docs/data_status.md](docs/data_status.md)

## Architecture

![System architecture: official US and India sources are ingested by GitHub Actions, processed on Databricks, modeled in PostgreSQL on Neon, and presented on a Next.js website, a Tableau Public dashboard and an Excel scorecard](image_assets/architecture.png)

Each month, a scheduled GitHub Actions workflow checks the five official sources (three US, two Indian) for newly published data, downloads and verifies the files, and stores the originals unchanged in Databricks. Spark turns them into bronze, silver and gold tables and runs the flight-level data checks along the way; the 21 million individual flight records stay there. The monthly summaries, the US flight counts and the India tables load into PostgreSQL hosted on Neon, first into staging tables for the remaining checks and then into a star schema where airline names and groups keep their history and every load is logged. Only when every check passes does the pipeline publish: the website (Next.js on Vercel) refreshes its cached pages from the database, and the Google Sheet behind the Tableau Public dashboard is updated.
