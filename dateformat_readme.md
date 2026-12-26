# Date formats

schemawizard looks for these pieces in a date or timestamp format. Use them with `add_date_format()` and `add_timestamp_format()`.

| Meaning | Postgres | MySQL and BigQuery table designs |
| --- | --- | --- |
| Year, 4 digits | `YYYY` | `%Y` |
| Year, 2 digits | `YY` | `%y` |
| Month number | `MM` | `%m` or `%c` |
| Month name, such as January | `Month` | `%M` |
| Short month name, such as Jan | `Mon` | `%b` |
| Day of the month | `DD` | `%d` or `%e` |
| Hour, 0 to 23 | `HH24` | `%H` or `%k` |
| Hour, 1 to 12 | `HH12` or `HH` | `%h`, `%I` or `%l` |
| Minute | `MI` | `%i` |
| Second | `SS` | `%s` or `%S` |
| Fraction of a second | `MS` or `US` | `%f` |
| AM or PM | `AM` or `PM` | `%p` |
| Whole time, 24 hour | | `%T` |
| Time zone, such as -04:00 | `TZH:TZM` | |
| Fixed text | `"T"` | the text itself |

Examples:

| Value | Postgres | MySQL |
| --- | --- | --- |
| 2018/10/15 | `YYYY/MM/DD` | `%Y/%m/%d` |
| Jan 31/23 | `Mon dd/YY` | `%b %d/%y` |
| 2023-02-23 13:30:00 | `YYYY-MM-DD HH24:MI:SS` | `%Y-%m-%d %H:%i:%s` |

The full lists are in the [Postgres](https://www.postgresql.org/docs/current/functions-formatting.html) and [MySQL](https://dev.mysql.com/doc/refman/8.4/en/date-and-time-functions.html#function_date-format) manuals.
