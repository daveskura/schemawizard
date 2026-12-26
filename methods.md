# Methods

All the examples start with:

```python
from schemawizard_package.schemawizard import schemawiz
```

## Choosing the file

### schemawiz(csvfilename='')
Optionally give the csv file when you create the object.

```python
myschema = schemawiz('tesla.csv')
```

### loadcsvfile(csvfilename)
Choose the csv file, or switch to another one. Raises an exception if the file is missing or empty.

### force_delimiter
The delimiter is chosen for you. To set it yourself, do it before `loadcsvfile()`.

```python
myschema = schemawiz()
myschema.force_delimiter = ','
myschema.loadcsvfile('tesla.csv')
```

### lastcall_delimiter()
Returns the delimiter in use.

## Getting a CREATE TABLE statement

None of these connect to a database. If you leave out the table name, one is made from the date and time. The name used is in `lastcall_tablename`.

### guess_postgres_ddl(usetablename='')
The statement starts with `DROP TABLE IF EXISTS`, so running it replaces a table with the same name.

### guess_mysql_ddl(usetablename='')

### guess_sqlite_ddl(usetablename='')

### guess_BigQuery_ddl(useproject='', usedataset='', usetablename='')
The table is partitioned by the first date column, if there is one.

### guess_BigQueryExternal_ddl(useproject='', usedataset='', usetablename='')
For a table that reads csv files in Google Cloud Storage. Replace `gs://bucket/` in the result with your own location.

```python
myschema = schemawiz('tesla.csv')
print(myschema.guess_postgres_ddl('my_new_csv_table'))
print(myschema.guess_BigQuery_ddl('mygcpproject-007', 'mydataset', 'my_table'))
```

## Creating and loading tables

These connect with your saved details, or ask for them. MySQL can also use a `.env` file, as described in [mysqldave](https://github.com/daveskura/mysqldave). Each one returns the table name, or `''` if nothing was loaded.

### createload_postgres_from_csv(csvfilename, sztablename='', ddlfilename='')
### createload_mysql_from_csv(csvfilename, sztablename='', ddlfilename='')
### createload_sqlite_from_csv(csvfilename, sztablename='', ddlfilename='')
Create a table and load the file. They stop if the table already exists. Give `ddlfilename` to also save the CREATE TABLE statement in a file.

### justload_postgres_from_csv(csvfilename, tablename, withtruncate=False)
### justload_mysql_from_csv(csvfilename, tablename, withtruncate=False)
### justload_sqlite_from_csv(csvfilename, tablename, withtruncate=False)
Load the file into a table that already exists. `withtruncate=True` replaces the rows that are there.

### newpostgresconnection(), newmysqlconnection(), newsqliteconnection(), newconnections()
Forget the saved default connection, so the next load asks for new details. Connections that mysqldave or postgresdave saved under other names are kept.

## Data types

- A type has to fit every value in the column. Blank, `none` and `null` values fit any type.
- Numbers with leading zeros, such as `00123`, stay as text. So do whole numbers too big for a bigint.
- A column whose name ends in `_text` is always text.
- sqlite has no date type, so dates are text there.

### add_date_format(dt_fmt), add_timestamp_format(tmsp_fmt)
Add a format to look for. A format with `%` is for MySQL and BigQuery, and any other is for Postgres. See [date formats](https://github.com/daveskura/schemawizard/blob/main/dateformat_readme.md).

```python
myschema = schemawiz('sales.csv')
myschema.add_date_format('DD.MM.YYYY')
myschema.add_date_format('%d.%m.%Y')
```

## Column names

Spaces become underscores, and other characters that are not letters, digits or underscores are dropped. A blank name becomes `column3` (its position), a repeated name gets `_2`, and a name that starts with a digit gets `_` in front. Reserved words such as `order` are put in quotes.
