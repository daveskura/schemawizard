# schemawizard

Reads a csv file and generates a table design for Postgres, MySQL, sqlite or BigQuery. It can also create the table and load the file.

### What it does

- **Finds the delimiter** (tab, comma, `|` or `;`) and the column names
- **Works out the data types** by reading the whole file: whole numbers, decimals, dates, timestamps and text
- **Writes the CREATE TABLE statement** for Postgres, MySQL, sqlite or BigQuery, with no database connection
- **Creates and loads the table** in Postgres, MySQL or sqlite

### Install

Python 3.8 or later is required.

```
pip install schemawizard-package
```

### Example

```python
from schemawizard_package.schemawizard import schemawiz

obj = schemawiz('customer.csv')
print(obj.guess_postgres_ddl('customer'))
print(obj.guess_mysql_ddl('customer'))

# create the table and load the file
obj.createload_mysql_from_csv('customer.csv', 'customer')
```

The Postgres statement starts with `DROP TABLE IF EXISTS`, so running it yourself replaces a table with the same name. The `createload_` methods stop if the table already exists.

### Command line

```
py -m schemawizard_package.schemawizard customer.csv mysql customer
```

The database can be `postgres`, `mysql`, `sqlite` or `bigquery`.

### Connecting

Only loading a table needs a connection. The first time, you are asked for the details and can choose to save them. They are saved in the folder you run from, in files named `.schemawiz_config1` (Postgres), `.schemawiz_config2` (MySQL) and `.schemawiz_config3` (sqlite). The passwords in them are scrambled, not encrypted, so don't share these files or add them to Git.

### More

- [Methods](https://github.com/daveskura/schemawizard/blob/main/methods.md): what each method does
- [Date formats](https://github.com/daveskura/schemawizard/blob/main/dateformat_readme.md): how Postgres and MySQL write date formats
- [Changelog](https://github.com/daveskura/schemawizard/blob/main/CHANGELOG.md): what changed in each version

### License

GNU General Public License v3. See [LICENSE](https://github.com/daveskura/schemawizard/blob/main/LICENSE).
