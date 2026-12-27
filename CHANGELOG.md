# Changelog

## Unreleased

- MySQL dates and timestamps are read in the same order. Before, `03/04/2024` was March 4 in a date column and April 3 in a timestamp column.
- `13/04/2024` is recognized as a date with the day first. When one column in a file can only be day first, the others are read that way too. If no column settles it, the month comes first.
- Postgres recognizes timestamps such as `03/04/2024 10:00:00`.

## 2.6.2

- Loading a file into Postgres no longer fails when it has a blank date and letters this computer's own encoding doesn't have, such as Chinese.
- Needs postgresdave 2.1.0 and sqlitedave 2.2.0 or later. Earlier versions of those packages included logins or data files.

## 2.6.1

- Replaced a sample number in the tests. The package itself works the same.

## 2.6.0

### Security
- The package no longer includes saved connection files, sample data or a built-in default password. Earlier versions did.

### Fixed
- The type now fits every value in the column. Before, only the first row decided it, so a later decimal or word made the load fail.
- The whole file is checked, not just the first 100 rows.
- The last value in a file with no final line break is no longer cut short.
- Choosing a second file no longer returns the first file's design, and each database gets its own date formats.
- MySQL finds dates such as 2023-01-31. Timestamps are checked against every format, not just the first.
- Postgres timestamps after 12:59 use a 24 hour format.
- Decimals in MySQL are `double`. A `float` only keeps about 7 digits.
- Numbers with leading zeros, or too big for a bigint, are text.
- Blank dates load into Postgres as NULL.
- Digits in column names are kept. Blank and repeated names are made unique, and reserved words are quoted.
- Quoted values can contain delimiters, quotes and line breaks.
- Sample values, file names and tabs can't break the generated statement.
- BigQuery designs with no columns to cluster by are no longer cut short.
- `newconnections()` works when nothing is saved, and keeps connections saved under other names.
- `dbthinger(date)` works again.

### Changed
- Making a table design no longer needs a database connection.
- A missing or empty file raises an exception. It used to end your program.
- `add_date_format()` and `add_timestamp_format()` use formats with `%` for MySQL and BigQuery, and others for Postgres.
- Connections are asked for and saved by mysqldave, postgresdave and sqlitedave. Details saved by earlier versions still work.
- `py -m schemawizard_package.schemawizard` takes a file, a database and a table name.
- The package details now say GPL v3, matching the LICENSE file. They said MIT by mistake.
- Python 3.8 or later is required, with mysqldave 2.2.3, postgresdave 2.0.4 and sqlitedave 2.0.1 or later.

## 2.5.2

- A csv file with headings and no rows no longer fails.
