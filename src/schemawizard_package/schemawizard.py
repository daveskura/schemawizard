"""
  Dave Skura, 2023

  Reads a csv and generates a table design for Postgres, MySQL, sqlite or BigQuery
"""
import csv
import datetime
import locale
import os
import re
import sys
import tempfile
from sqlitedave_package.sqlitedave import sqlite_db
from postgresdave_package.postgresdave import postgres_db
from mysqldave_package.mysqldave import mysql_db
from garbledave_package.garbledave import garbledave

USAGE = """usage:
py -m schemawizard_package.schemawizard csvfilename [postgres|mysql|sqlite|bigquery] [tablename]

Prints the CREATE TABLE statement for a csv file.  No database connection is needed.
"""

def main(args=None):
	args = sys.argv[1:] if args is None else args
	if len(args) == 0 or len(args) > 3 or args[0] in ('-h','--help'):
		print(USAGE)
		return 0 if len(args) <= 1 else 1

	target = args[1].lower() if len(args) > 1 else 'postgres'
	tablename = args[2] if len(args) > 2 else ''
	if target not in ('postgres','mysql','sqlite','bigquery'):
		print(USAGE)
		return 1

	try:
		obj = schemawiz(args[0])
		if target == 'postgres':
			print(obj.guess_postgres_ddl(tablename))
		elif target == 'mysql':
			print(obj.guess_mysql_ddl(tablename))
		elif target == 'sqlite':
			print(obj.guess_sqlite_ddl(tablename))
		else:
			print(obj.guess_BigQuery_ddl('','',tablename))
	except (OSError,ValueError) as e:
		print(e)
		return 1

	return 0

class database_type:
	Postgres = 1
	MySQL = 2
	sqlite = 3
	BigQuery = 4

# Column names that at least one of the databases only accepts in quotes.
RESERVED_WORDS = set("""
	accessible add all alter analyse analyze and any array as asc asensitive assert_rows_modified asymmetric at
	authorization before between bigint binary blob both by call cascade case cast change char character check
	collate collation column concurrently condition constraint contains continue convert create cross cube cume_dist
	current current_catalog current_date current_role current_schema current_time current_timestamp current_user
	cursor database databases day_hour day_microsecond day_minute day_second dec decimal declare default deferrable
	define delayed delete dense_rank desc describe deterministic distinct distinctrow div do double drop dual each
	else elseif empty enclosed end enum escape escaped except exclude exists exit explain extract false fetch
	first_value float float4 float8 following for force foreign freeze from full fulltext function generated get
	grant group grouping groups hash having high_priority hour_microsecond hour_minute hour_second if ignore ilike
	in index infile initially inner inout insensitive insert int int1 int2 int3 int4 int8 integer intersect interval
	into io_after_gtids io_before_gtids is isnull iterate join json_table key keys kill lag last_value lateral lead
	leading leave left like limit linear lines load localtime localtimestamp lock long longblob longtext lookup loop
	low_priority master_bind master_ssl_verify_server_cert match maxvalue mediumblob mediumint mediumtext merge
	middleint minute_microsecond minute_second mod modifies natural new no no_write_to_binlog not notnull nth_value
	ntile null nulls numeric of offset on only optimize optimizer_costs option optionally or order out outer outfile
	over overlaps partition percent_rank placing preceding precision primary procedure proto purge range rank read
	read_write reads real recursive references regexp release rename repeat replace require resignal respect restrict
	return returning revoke right rlike rollup row row_number rows schema schemas second_microsecond select sensitive
	separator session_user set show signal similar smallint some spatial specific sql sql_big_result
	sql_calc_found_rows sql_small_result sqlexception sqlstate sqlwarning ssl starting stored straight_join struct
	symmetric system system_user table tablesample terminated then tinyblob tinyint tinytext to trailing treat
	trigger true unbounded undo union unique unlock unnest unsigned update usage use user using utc_date utc_time
	utc_timestamp values varbinary varchar varcharacter variadic varying verbose virtual when where while window
	with within write xor year_month zerofill
""".split())

# Each piece of a date format, and the text it matches.  Longer names come first.
MONTH_NAMES = ['january','february','march','april','may','june','july','august','september','october','november','december']
MONTH_ABBREVS = [name[:3] for name in MONTH_NAMES]
POSTGRES_PIECES = [
	('YYYY','year4'),('YY','year2'),('MONTH','month_name'),('MON','month_abbrev'),('MM','month'),('DD','day'),
	('HH24','hour24'),('HH12','hour12'),('HH','hour12'),('MI','minute'),('SS','second'),('MS','fraction'),('US','fraction'),
	('AM','ampm'),('PM','ampm'),('TZH:TZM','timezone'),
]
MYSQL_PIECES = [
	('%T','hms'),('%r','hms12'),
	('%Y','year4'),('%y','year2'),('%M','month_name'),('%b','month_abbrev'),('%m','month'),('%c','month'),
	('%d','day'),('%e','day'),('%H','hour24'),('%k','hour24'),('%h','hour12'),('%I','hour12'),('%l','hour12'),
	('%i','minute'),('%S','second'),('%s','second'),('%f','fraction'),('%p','ampm'),
]
PIECE_PATTERNS = {
	'year4': r'(?P<year4>\d{4})', 'year2': r'(?P<year2>\d{2})',
	'month_name': '(?P<month_name>' + '|'.join(MONTH_NAMES) + ')',
	'month_abbrev': '(?P<month_abbrev>' + '|'.join(MONTH_ABBREVS) + ')',
	'month': r'(?P<month>\d{1,2})', 'day': r'(?P<day>\d{1,2})',
	'hour24': r'(?P<hour24>\d{1,2})', 'hour12': r'(?P<hour12>\d{1,2})',
	'minute': r'(?P<minute>\d{2})', 'second': r'(?P<second>\d{2})', 'fraction': r'(?P<fraction>\d{1,6})',
	'ampm': r'(?P<ampm>am|pm)', 'timezone': r'(?:Z|[+-]\d{2}(?::?\d{2})?)',
	'hms': r'(?P<hour24>\d{1,2}):(?P<minute>\d{2}):(?P<second>\d{2})',
	'hms12': r'(?P<hour12>\d{1,2}):(?P<minute>\d{2}):(?P<second>\d{2}) (?P<ampm>am|pm)',
}

def text_encoding(filename):
	"""Return utf-8 when the file is valid utf-8, otherwise this computer's own encoding."""
	try:
		with open(filename,'r',encoding='utf-8-sig') as f:
			while f.read(1024 * 1024):
				pass
		return 'utf-8-sig'
	except UnicodeDecodeError:
		return locale.getpreferredencoding(False)

def date_format_regex(date_format):
	"""Turn a Postgres (YYYY-MM-DD) or MySQL (%Y-%m-%d) format into a regular expression, or None."""
	is_mysql = '%' in date_format
	pieces = MYSQL_PIECES if is_mysql else POSTGRES_PIECES
	compare_to = date_format if is_mysql else date_format.upper()	# Postgres accepts dd or DD
	all_digits = date_format.replace('%','').isalpha()	# YYYYMMDD has nothing between the pieces, so each needs its full width
	pattern = ''
	i = 0
	while i < len(date_format):
		if not is_mysql and date_format[i] == '"' and date_format.find('"',i + 1) > -1:
			closing = date_format.find('"',i + 1)	# Postgres "quoted" text is matched as it is
			pattern += re.escape(date_format[i + 1:closing])
			i = closing + 1
			continue
		for name, piece in pieces:
			if compare_to.startswith(name,i):
				piece_pattern = PIECE_PATTERNS[piece]
				pattern += piece_pattern.replace('{1,2}','{2}') if all_digits else piece_pattern
				i += len(name)
				break
		else:
			pattern += re.escape(date_format[i])
			i += 1

	try:
		return re.compile(pattern,re.IGNORECASE | re.ASCII)
	except re.error:	# the same piece twice
		return None

class dbthinger:
	def __init__(self,date_to_check=''):
		self.sqlite_db = sqlite_db()
		self.mysql_db = mysql_db()
		self.postgres_db = postgres_db()
		self.postgres_date_formats = ['YYYY/MM/DD','YYYY-MM-DD','YYYY-Mon-DD','MM/DD/YYYY','Mon-DD-YYYY','Mon-DD-YY','Month DD,YY','Month DD,YYYY','DD-Mon-YYYY','YY-Mon-DD','YYYYMMDD','YYMMDD','YYYY-DD-MM','Mon dd/YY']
		self.postgres_timestamp_formats = ['YYYY-MM-DD HH24:MI:SS','YYYY/MM/DD HH24:MI:SS','YYYY-MM-DD HH24:MI:SS.US','YYYY-MM-DD HH24:MI:SSTZH:TZM','YYYY-MM-DD HH24:MI:SS.USTZH:TZM','YYYY-MM-DD"T"HH24:MI:SS','YYYY-MM-DD"T"HH24:MI:SSTZH:TZM','YYYY-MM-DD"T"HH24:MI:SS.USTZH:TZM']

		self.mysql_date_formats = ['%b %d/%y','%m/%d/%Y','%Y/%m/%d','%Y-%m-%d','%d-%b-%Y','%Y%m%d']
		self.mysql_timestamp_formats = ['%Y/%m/%d %H:%i:%s','%d/%m/%Y %T','%Y-%m-%d %H:%i:%s','%Y-%m-%d %H:%i:%s.%f','%Y-%m-%dT%H:%i:%s']

		self.format_regexes = {}
		self.date_to_check = date_to_check
		if date_to_check != '':
			self.chk_date(date_to_check)

	def get_db(self,thisDatabaseType):
		if thisDatabaseType == database_type.Postgres:
			return self.postgres_db
		elif thisDatabaseType == database_type.MySQL:
			return self.mysql_db
		else:
			return self.sqlite_db

	def ask_for_database_details(self,thisDatabaseType):
		"""Ask for new connection details, connect, and offer to save them."""
		db = self.get_db(thisDatabaseType)
		db.close()
		db.dbconn = None
		db.ask_for_database_details()
		details = db.db_conn_dets
		if thisDatabaseType == database_type.sqlite:
			settings = [details.DB_NAME]
		else:
			settings = [details.DB_USERNAME,details.DB_USERPWD,details.DB_HOST,details.DB_PORT,details.DB_NAME]
			if thisDatabaseType == database_type.Postgres:
				settings.append(details.DB_SCHEMA)

		db.useConnectionDetails(*settings)
		if input('Save connection details? (y/n) :').strip().upper()[:1] == 'Y':
			self.forget_connection(thisDatabaseType)
			db.saveConnectionDefaults(*settings)

	def read_old_settings(self,thisDatabaseType):
		"""Read a connection saved by schemawizard 2.5.2 or earlier, which had no connection name."""
		expected = {database_type.Postgres: 6, database_type.MySQL: 5}.get(thisDatabaseType)
		try:
			with open(self.config_filename(thisDatabaseType),'r') as f:
				settings = garbledave().ungarbleit(f.readline().rstrip('\r\n')).split(' - ')
		except (OSError,UnicodeDecodeError):
			return None

		return settings if len(settings) == expected else None

	def config_filename(self,thisDatabaseType):
		return '.schemawiz_config' + str(thisDatabaseType)

	def forget_connection(self,thisDatabaseType):
		"""Remove the saved default connection.  Connections saved under other names are kept."""
		configfilename = self.config_filename(thisDatabaseType)
		if not os.path.exists(configfilename):
			return

		named_fieldcount = {database_type.Postgres: 7, database_type.MySQL: 6}.get(thisDatabaseType)
		keep = []
		if named_fieldcount:
			with open(configfilename,'r',encoding=text_encoding(configfilename)) as f:
				for line in f.read().splitlines():
					settings = garbledave().ungarbleit(line).split(' - ')
					if len(settings) >= named_fieldcount and settings[0] != 'default':
						keep.append(line)

		if keep:
			with open(configfilename,'w',encoding='utf-8') as f:
				f.write('\n'.join(keep) + '\n')
		else:
			os.remove(configfilename)

	def connect_local_db(self,thisDatabaseType):
		"""Connect with the saved details, or ask for them when there are none."""
		db = self.get_db(thisDatabaseType)
		if db.dbconn:
			return

		if not db.db_conn_dets.settings_loaded_from_file:
			old_settings = self.read_old_settings(thisDatabaseType)
			if old_settings:
				db.useConnectionDetails(*old_settings)
				return

		db.connect()

	def chk_date(self,possible_date_str,thisdatabase_type=database_type.Postgres):
		print(' Checking date ' + possible_date_str)
		self.date_type = self.match_date_type(possible_date_str,thisdatabase_type)

		if self.date_type == -1:
			print('Not a date. date_type = ' + str(self.date_type))
		else:
			print('Is a date, and matches date_type ' + str(self.date_type) + ', ' + self.date_formats(thisdatabase_type)[self.date_type])

		return self.date_type

	def date_formats(self,thisdatabase_type):
		return self.postgres_date_formats if thisdatabase_type == database_type.Postgres else self.mysql_date_formats

	def timestamp_formats(self,thisdatabase_type):
		return self.postgres_timestamp_formats if thisdatabase_type == database_type.Postgres else self.mysql_timestamp_formats

	def is_an_int(self,prm):
		return re.fullmatch(r'[+-]?[0-9]+',str(prm).strip()) is not None

	def is_a_float(self,prm):
		return re.fullmatch(r'[+-]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?',str(prm).strip()) is not None

	def fits_format(self,text,date_format):
		"""True when the text is a real date (or date and time) written in this format."""
		if date_format not in self.format_regexes:
			self.format_regexes[date_format] = date_format_regex(date_format)
		regex = self.format_regexes[date_format]
		found = regex.fullmatch(text) if regex else None
		if not found:
			return False

		parts = found.groupdict()
		if parts.get('year4'):
			year = int(parts['year4'])
		elif parts.get('year2'):
			year = int(parts['year2'])
			year += 2000 if year < 70 else 1900
		else:
			return False

		if parts.get('month_name'):
			month = MONTH_NAMES.index(parts['month_name'].lower()) + 1
		elif parts.get('month_abbrev'):
			month = MONTH_ABBREVS.index(parts['month_abbrev'].lower()) + 1
		else:
			month = int(parts.get('month') or 0)

		if parts.get('hour12') and not 1 <= int(parts['hour12']) <= 12:
			return False

		try:
			datetime.datetime(year,month,int(parts.get('day') or 0),int(parts.get('hour24') or 0),int(parts.get('minute') or 0),int(parts.get('second') or 0))
		except ValueError:
			return False

		# a number such as 10051231 is not likely to be a date
		return abs(year - datetime.date.today().year) <= 100

	def could_be_date(self,text):
		if self.is_an_int(text):
			return len(text) == 8
		return 5 < len(text) < 20

	# -1 means no matching format
	# > -1 is the position of the matching format in the list for that database
	def match_timestamp_type(self,timestamp_string,thisdatabase_type):
		if len(timestamp_string) > 12:
			for i, fmt in enumerate(self.timestamp_formats(thisdatabase_type)):
				if self.fits_format(timestamp_string,fmt):
					return i
		return -1

	def match_date_type(self,date_string,thisdatabase_type=database_type.Postgres):
		if self.could_be_date(date_string):
			for i, fmt in enumerate(self.date_formats(thisdatabase_type)):
				if self.fits_format(date_string,fmt):
					return i
		return -1

	def match_float_type(self,floatvalue):
		return self.is_a_float(floatvalue)

	def match_integer_type(self,intvalue):
		return self.is_an_int(intvalue)

class schemawiz:
	def __init__(self,csvfilename=''):
		self.version = '2.6.1'
		self.dbthings = dbthinger()
		self.force_delimiter = ''
		self.lastcall_tablename = ''
		self.delimiter = ''
		self.logging_on = False
		self.csvfilename = ''
		self.clear_analysis()
		if csvfilename != '':
			self.loadcsvfile(csvfilename)

	def clear_analysis(self):
		"""Forget what was found in the last file."""
		self.column_names = []
		self.column_datatypes = []
		self.BigQuery_datatypes = []
		self.mysql_datatypes = []
		self.sqlite_datatypes = []
		self.column_sample = []
		self.column_dateformats = []
		self.column_has_blanks = []
		self.analyzed = False
		self.analyzed_as = None
		self.IsaDateField = False
		self.DateField = ''
		self.clusterField1 = ''
		self.clusterField2 = ''
		self.clusterField3 = ''

	def newconnection(self,thisDatabaseType):
		"""Forget the saved default connection, so the next load asks for new details."""
		self.dbthings.forget_connection(thisDatabaseType)
		db = self.dbthings.get_db(thisDatabaseType)
		db.close()
		if thisDatabaseType == database_type.Postgres:
			self.dbthings.postgres_db = postgres_db()
		elif thisDatabaseType == database_type.MySQL:
			self.dbthings.mysql_db = mysql_db()
		else:
			self.dbthings.sqlite_db = sqlite_db()

	def newpostgresconnection(self):
		self.newconnection(database_type.Postgres)

	def newmysqlconnection(self):
		self.newconnection(database_type.MySQL)

	def newsqliteconnection(self):
		self.newconnection(database_type.sqlite)

	def newconnections(self):
		self.newpostgresconnection()
		self.newmysqlconnection()
		self.newsqliteconnection()

	def table_column_names(self,thisDatabaseType,tablename):
		"""Return the lower case names of the columns in an existing table."""
		db = self.dbthings.get_db(thisDatabaseType)
		if thisDatabaseType == database_type.sqlite:
			fields = db.getfielddefs(tablename)
		else:
			schema = db.db_conn_dets.DB_SCHEMA if thisDatabaseType == database_type.Postgres else db.db_conn_dets.DB_NAME
			if '.' in tablename:
				schema, tablename = tablename.split('.',1)
			fields = db.getfielddefs(schema,tablename)

		return [fld.column_name.lower() for fld in fields]

	def insert_fields(self,thisDatabaseType):
		return ','.join([self.quote_name(name,thisDatabaseType) for name in self.column_names])

	def justload_from_csv(self,thisDatabaseType,csvfilename,tablename,withtruncate):
		"""Load a csv file into a table that already exists.  Returns the table name, or '' if it was not loaded."""
		self.loadcsvfile(csvfilename)
		self.dbthings.connect_local_db(thisDatabaseType)
		db = self.dbthings.get_db(thisDatabaseType)

		if not db.does_table_exist(tablename):
			name = {database_type.Postgres: 'postgres', database_type.MySQL: 'mysql', database_type.sqlite: 'sqlite'}[thisDatabaseType]
			print('Table ' + tablename + ' does not exist.  Cannot load. \n alternatively try: createload_' + name + '_from_csv(csvfilename)')
			return ''

		# Name the columns when they are all there.  Otherwise leave the matching to the database
		# package, for example for tables made before digits were kept in column names.
		self.get_column_names()
		in_table = self.table_column_names(thisDatabaseType,tablename)
		fields = ''
		if all(name.lower() in in_table for name in self.column_names):
			fields = self.insert_fields(thisDatabaseType)

		db.load_csv_to_table(csvfilename,tablename,withtruncate,self.delimiter,fields)
		rowcount = db.queryone('SELECT COUNT(*) FROM ' + tablename)
		print('Loaded table ' + tablename + ' with ' + str(rowcount) + ' rows.')
		return tablename

	def createload_from_csv(self,thisDatabaseType,csvfilename,sztablename,ddlfilename):
		"""Create a table for a csv file and load it.  Returns the table name, or '' if the table already exists."""
		self.loadcsvfile(csvfilename)
		if thisDatabaseType == database_type.Postgres:
			ddl = self.guess_postgres_ddl(sztablename)
		elif thisDatabaseType == database_type.MySQL:
			ddl = self.guess_mysql_ddl(sztablename)
		else:
			ddl = self.guess_sqlite_ddl(sztablename)
		tablename = self.lastcall_tablename

		self.dbthings.connect_local_db(thisDatabaseType)
		db = self.dbthings.get_db(thisDatabaseType)
		if db.does_table_exist(tablename):
			print('Table ' + tablename + ' already exists.  Stopping Load.')
			return ''

		if ddlfilename != '':
			with open(ddlfilename,'w',encoding='utf-8') as f:
				f.write(ddl)

		print(ddl)
		db.execute(ddl)

		loadfilename = csvfilename
		if thisDatabaseType == database_type.Postgres:
			loadfilename = self.file_with_null_dates()
		try:
			db.load_csv_to_table(loadfilename,tablename,True,self.delimiter,self.insert_fields(thisDatabaseType))
		finally:
			if loadfilename != csvfilename:
				os.remove(loadfilename)

		rowcount = db.queryone('SELECT COUNT(*) FROM ' + tablename)
		print('Created/Loaded table ' + tablename + ' with ' + str(rowcount) + ' rows.')
		return tablename

	def file_with_null_dates(self):
		"""Return a copy of the csv file with NULL for blank dates, or the file itself when there are none.

		Postgres reads a blank date as the year 1 BC, and rejects a blank timestamp.
		"""
		date_columns = [i for i in range(0,len(self.column_names)) if self.column_has_blanks[i] and self.column_datatypes[i] in ('date','timestamp')]
		if not date_columns:
			return self.csvfilename

		handle, copyname = tempfile.mkstemp(suffix='.csv')
		try:
			# postgresdave reads files in this computer's own encoding
			with open(handle,'w',newline='',encoding=locale.getpreferredencoding(False)) as f:
				writer = csv.writer(f,delimiter=self.delimiter,lineterminator='\n')
				for rownbr, row in enumerate(self.read_csv_rows()):
					if rownbr > 0:
						for i in date_columns:
							if i < len(row) and row[i].strip() == '':
								row[i] = 'NULL'
					writer.writerow(row)
		except Exception:
			os.remove(copyname)
			raise

		return copyname

	def justload_sqlite_from_csv(self,csvfilename,tablename,withtruncate=False):
		return self.justload_from_csv(database_type.sqlite,csvfilename,tablename,withtruncate)

	def createload_sqlite_from_csv(self,csvfilename,sztablename='',ddlfilename=''):
		return self.createload_from_csv(database_type.sqlite,csvfilename,sztablename,ddlfilename)

	def justload_postgres_from_csv(self,csvfilename,tablename,withtruncate=False):
		return self.justload_from_csv(database_type.Postgres,csvfilename,tablename,withtruncate)

	def createload_postgres_from_csv(self,csvfilename,sztablename='',ddlfilename=''):
		return self.createload_from_csv(database_type.Postgres,csvfilename,sztablename,ddlfilename)

	def justload_mysql_from_csv(self,csvfilename,tablename,withtruncate=False):
		return self.justload_from_csv(database_type.MySQL,csvfilename,tablename,withtruncate)

	def createload_mysql_from_csv(self,csvfilename,sztablename='',ddlfilename=''):
		return self.createload_from_csv(database_type.MySQL,csvfilename,sztablename,ddlfilename)

	def add_date_format(self,dt_fmt):
		"""Add a MySQL format such as %d.%m.%Y, or a Postgres format such as DD.MM.YYYY."""
		if '%' in dt_fmt:
			self.dbthings.mysql_date_formats.append(dt_fmt)
		else:
			self.dbthings.postgres_date_formats.append(dt_fmt)
		self.analyzed = False

	def add_timestamp_format(self,tmsp_fmt):
		"""Add a MySQL format such as %d.%m.%Y %H:%i, or a Postgres format such as DD.MM.YYYY HH24:MI."""
		if '%' in tmsp_fmt:
			self.dbthings.mysql_timestamp_formats.append(tmsp_fmt)
		else:
			self.dbthings.postgres_timestamp_formats.append(tmsp_fmt)
		self.analyzed = False

	def lastcall_delimiter(self):
		return self.delimiter

	def logger(self,logline):
		if self.logging_on:
			print(logline)

	def loadcsvfile(self,csvfilename):
		"""Choose the csv file to work on.  Raises an exception if it can't be read."""
		if csvfilename == '':
			raise ValueError('schemawiz.loadcsvfile(csvfilename) requires a valid csv file.')

		self.clear_analysis()
		self.csvfilename = csvfilename
		self.get_column_names()

	def read_csv_rows(self):
		"""Yield the values of each row that is not blank, starting with the headings."""
		if self.csvfilename == '':
			yield ['field1','field2','field3','field4','field5']
			yield ['1999/02/18','0','0.001','textD','textE']
			return

		with open(self.csvfilename,'r',newline='',encoding=text_encoding(self.csvfilename)) as f:
			if len(self.delimiter) == 1:
				for row in csv.reader(f,delimiter=self.delimiter,skipinitialspace=self.delimiter != '\t'):
					if any(val.strip() for val in row):
						yield row
			else:	# the csv module only supports single character delimiters
				for line in f:
					if line.strip() != '':
						yield line.rstrip('\r\n').split(self.delimiter)

	def analyze_csvfile(self,thisdatabase_type):
		self.clear_analysis()
		if self.csvfilename == '':
			print('/* No csvfilename was provided to schemawiz.loadcsvfile().  Will use empty template */\n')
		self.get_column_names()
		self.get_column_types(thisdatabase_type)
		self.analyzed = True
		self.analyzed_as = (thisdatabase_type,self.delimiter)

	def analyze_for(self,thisdatabase_type):
		"""Analyze the file, unless that is already done for this database.

		Date formats are written differently in each one, so the result can't be shared.
		"""
		if self.force_delimiter not in ('',self.delimiter):
			self.analyzed = False
		if not self.analyzed or self.analyzed_as != (thisdatabase_type,self.delimiter):
			self.analyze_csvfile(thisdatabase_type)

	def get_just_filename(self):
		return re.split(r'[\\/]',self.csvfilename)[-1]

	def gettablename(self):
		return 'tblcsv_' + datetime.datetime.now().strftime('%Y%m%d%H%M%S')

	def get_datatype(self,datavalue,thisdatabase_type):
		"""Return the data type of one value and, for a date or timestamp, its format."""
		data = self.clean_text(datavalue)

		if thisdatabase_type != database_type.sqlite:	# sqlite has no date type
			timestamp_nbr = self.dbthings.match_timestamp_type(data,thisdatabase_type)
			if timestamp_nbr != -1:
				return 'timestamp', self.dbthings.timestamp_formats(thisdatabase_type)[timestamp_nbr]

			date_format_nbr = self.dbthings.match_date_type(data,thisdatabase_type)
			if date_format_nbr != -1:
				return 'date', self.dbthings.date_formats(thisdatabase_type)[date_format_nbr]

		return self.get_number_type(data), ''

	def get_number_type(self,data):
		if self.dbthings.match_integer_type(data):
			digits = data.lstrip('+-')
			if len(digits) > 1 and digits[0] == '0':
				return 'text'	# a code such as 00123 would lose its zeros
			if not -2**63 <= int(data) < 2**63:
				return 'text'	# too big for a bigint
			return 'bigint'
		elif self.dbthings.match_float_type(data):
			return 'numeric'
		else:
			return 'text'

	def get_column_type(self,values,thisdatabase_type):
		"""Return the data type that fits every value in a column, and the date format."""
		if thisdatabase_type != database_type.sqlite:	# sqlite has no date type
			for datatype, formats in (
				('timestamp',self.dbthings.timestamp_formats(thisdatabase_type)),
				('date',self.dbthings.date_formats(thisdatabase_type))
			):
				if datatype == 'date' and not all(self.dbthings.could_be_date(val) for val in values):
					continue
				for fmt in formats:
					if all(self.dbthings.fits_format(val,fmt) for val in values):
						return datatype, fmt

		numbertypes = set()
		for val in values:
			numbertypes.add(self.get_number_type(val))
			if 'text' in numbertypes:
				return 'text', ''

		return ('numeric' if 'numeric' in numbertypes else 'bigint'), ''

	def get_column_types(self,thisdatabase_type):
		# Keep each different value once.  Blank and null values fit any type.
		found_values = [{} for name in self.column_names]
		self.column_has_blanks = [False for name in self.column_names]
		rows = self.read_csv_rows()
		next(rows)
		for row in rows:
			for j in range(0,min(len(row),len(self.column_names))):
				val = row[j].strip()
				if val == '':
					self.column_has_blanks[j] = True
				elif val.lower() not in ('none','null'):
					found_values[j][val] = True

		for k in range(0,len(self.column_names)):
			values = list(found_values[k])
			if len(values) == 0 or self.column_names[k].lower().endswith('_text'):
				datatype, dtformat = 'text', ''
			else:
				datatype, dtformat = self.get_column_type(values,thisdatabase_type)

			self.column_sample.append(values[0] if values else '')
			self.column_dateformats.append(dtformat)
			self.column_datatypes.append(datatype)
			self.mysql_datatypes.append(self.translate_dt(database_type.MySQL,datatype))
			self.BigQuery_datatypes.append(self.translate_dt(database_type.BigQuery,datatype))
			self.sqlite_datatypes.append(self.translate_dt(database_type.sqlite,datatype))

			if not self.IsaDateField and datatype == 'date':
				self.IsaDateField = True
				self.DateField = self.column_names[k]
			elif datatype != 'numeric':
				if self.clusterField1 == '':
					self.clusterField1 = self.column_names[k]
				elif self.clusterField2 == '':
					self.clusterField2 = self.column_names[k]
				elif self.clusterField3 == '':
					self.clusterField3 = self.column_names[k]

			self.logger('column ' + self.column_names[k] + ' has data type ' + datatype)

	def translate_dt(self,targettype,postgres_datatype):
		datatype = postgres_datatype.lower().strip()
		if targettype == database_type.BigQuery:
			return {'text': 'STRING', 'date': 'DATE', 'timestamp': 'TIMESTAMP', 'integer': 'INT64', 'bigint': 'INT64', 'numeric': 'FLOAT64'}.get(datatype,'UNKNOWN')
		elif targettype == database_type.MySQL:
			# a MySQL float only keeps about 7 digits
			return 'double' if datatype == 'numeric' else postgres_datatype
		elif targettype == database_type.sqlite:
			return {'integer': 'integer', 'bigint': 'integer', 'numeric': 'real'}.get(datatype,'text')
		else:
			return postgres_datatype

	def clean_text(self,ptext): # remove optional double quotes
		text = ptext.strip()
		if len(text) > 1 and text[:1] == '"' and text[-1:] == '"':
			return text[1:-1]
		else:
			return text

	def clean_column_name(self,col_name):
		"""Keep only the letters, digits and underscores.  Spaces become underscores."""
		new_column_name = re.sub('[^A-Za-z0-9_]','',col_name.strip().replace(' ','_'))
		if new_column_name[:1].isdigit():
			new_column_name = '_' + new_column_name

		return new_column_name

	def get_column_names(self):
		if self.csvfilename != '':
			with open(self.csvfilename,'r',encoding=text_encoding(self.csvfilename)) as f:
				first_row = next((line for line in f if line.strip() != ''),'')
			self.delimiter = self.GuessDelimiter(first_row)
		else:
			self.delimiter = ','
		self.logger('file delimiter is ' + self.delimiter)

		headings = next(self.read_csv_rows(),None)
		if headings is None:
			raise ValueError(self.csvfilename + ' is empty')

		# every column needs a name, and no two can be the same
		self.column_names = []
		used = set()
		for i, heading in enumerate(headings):
			name = self.clean_column_name(heading) or 'column' + str(i + 1)
			unique_name = name
			suffix = 2
			while unique_name.lower() in used:
				unique_name = name + '_' + str(suffix)
				suffix += 1
			used.add(unique_name.lower())
			self.column_names.append(unique_name)

		self.logger('Column Names are ' + str(self.column_names))

	def GuessDelimiter(self,first_row):
		if self.force_delimiter != '':
			return self.force_delimiter

		unquoted = re.sub('"[^"]*"','',first_row)	# a heading in quotes may contain a comma
		for delimiter in ('\t',',','|',';'):
			if delimiter in unquoted:
				return delimiter

		return '~'

	def quote_name(self,name,thisdatabase_type):
		"""Quote a column name when it is a reserved word."""
		if name.lower() not in RESERVED_WORDS:
			return name
		if thisdatabase_type in (database_type.MySQL,database_type.BigQuery):
			return '`' + name + '`'
		return '"' + name.lower() + '"'

	def sample_comment(self,i):
		"""Return a comment with an example of the data."""
		sample = ' '.join(self.column_sample[i].split()).replace('*/','* /').replace('/*','/ *')
		if len(sample) > 80:
			sample = sample[:80] + '...'
		return ' \t\t/* eg. ' + sample + ' */ '

	def shown_delimiter(self):
		return '\\t' if self.delimiter == '\t' else self.delimiter

	def BigQuery_columns(self):
		lines = []
		for i in range(0,len(self.column_names)):
			line = '\t' + self.quote_name(self.column_names[i],database_type.BigQuery) + ' ' + self.BigQuery_datatypes[i]
			if self.column_dateformats[i] != '':
				line += " OPTIONS (description='" + self.BigQuery_datatypes[i].lower() + " format in csv [" + self.column_dateformats[i] + "]')"
			lines.append(line + self.sample_comment(i))

		return ',\n'.join(lines) + '\n)'

	def BigQuery_tablename(self,useproject,usedataset,usetablename):
		project = useproject or 'schemawiz-123'
		dataset = usedataset or 'sampledataset'
		tablename = usetablename or self.gettablename()
		self.lastcall_tablename = tablename
		return '`' + project.replace(' ','').lower() + '.' + dataset.replace(' ','').lower() + '.' + tablename.replace(' ','').lower() + '`'

	def sql_text(self,text):
		"""Escape text for a MySQL or BigQuery string."""
		return text.replace('\\','\\\\').replace("'","\\'").replace('"','\\"')

	def guess_BigQueryExternal_ddl(self,useproject='',usedataset='',usetablename=''):
		self.analyze_for(database_type.MySQL) # BigQuery uses the MySQL date formats

		sql = 'CREATE EXTERNAL TABLE IF NOT EXISTS ' + self.BigQuery_tablename(useproject,usedataset,usetablename) + ' (\n'
		sql += self.BigQuery_columns()
		sql += " OPTIONS (\n    format = 'CSV',\n    field_delimiter = '" + self.shown_delimiter() + "',\n    uris = ['gs://bucket/"
		sql += self.sql_text(self.get_just_filename()) + "*'],\n    skip_leading_rows = 1,\n    "
		sql += "description='This externally stored, BigQuery table was defined by schemawiz for creating a BQ table to use csv files as source.'\n);"

		return sql

	def guess_BigQuery_ddl(self,useproject='',usedataset='',usetablename=''):
		self.analyze_for(database_type.MySQL) # BigQuery uses the MySQL date formats

		sql = 'CREATE TABLE IF NOT EXISTS ' + self.BigQuery_tablename(useproject,usedataset,usetablename) + ' (\n'
		sql += self.BigQuery_columns() + '\n'

		if self.IsaDateField:
			sql += 'PARTITION BY ' + self.quote_name(self.DateField,database_type.BigQuery) + '\n'

		cluster_fields = [self.quote_name(name,database_type.BigQuery) for name in (self.clusterField1,self.clusterField2,self.clusterField3) if name != '']
		if cluster_fields:
			sql += 'CLUSTER BY \n    ' + ',\n    '.join(cluster_fields) + '\n'

		sql += 'OPTIONS (\n    '
		if self.IsaDateField:
			sql += 'require_partition_filter = False,\n    '
		sql += "description = 'This BigQuery table was defined by schemawiz for loading the csv file " + self.sql_text(self.get_just_filename()) + ', delimiter (' + self.shown_delimiter() + ")' \n);"

		return sql

	def guess_sqlite_ddl(self,usetablename=''):
		self.analyze_for(database_type.sqlite)
		tablename = usetablename or self.gettablename()
		self.lastcall_tablename = tablename

		lines = []
		for i in range(0,len(self.column_names)):
			lines.append('\t' + self.quote_name(self.column_names[i],database_type.sqlite) + ' ' + self.sqlite_datatypes[i] + self.sample_comment(i))

		sql = '/* DROP TABLE IF EXISTS ' + tablename + '; */\n'
		sql += 'CREATE TABLE IF NOT EXISTS ' + tablename + '(\n'
		sql += ',\n'.join(lines) + '\n);\n\n'

		return sql

	def guess_postgres_ddl(self,usetablename=''):
		self.analyze_for(database_type.Postgres)
		tablename = usetablename or self.gettablename()
		self.lastcall_tablename = tablename

		lines = []
		fldcommentsql = ''
		for i in range(0,len(self.column_names)):
			name = self.quote_name(self.column_names[i],database_type.Postgres)
			lines.append('\t' + name + ' ' + self.column_datatypes[i] + self.sample_comment(i))
			if self.column_dateformats[i] != '':
				fldcommentsql += 'COMMENT ON COLUMN ' + tablename + '.' + name + " IS '" + self.column_datatypes[i] + ' format in csv [' + self.column_dateformats[i] + "]';\n"

		sql = 'DROP TABLE IF EXISTS ' + tablename + ';\n'
		sql += 'CREATE TABLE IF NOT EXISTS ' + tablename + '(\n'
		sql += ',\n'.join(lines) + '\n);\n\n'
		sql += 'COMMENT ON TABLE ' + tablename + " IS 'This Postgres table was defined by schemawiz for loading the csv file " + self.csvfilename.replace("'","''") + ', delimiter (' + self.shown_delimiter().replace("'","''") + ")';\n"
		sql += fldcommentsql

		return sql

	def guess_mysql_ddl(self,usetablename=''):
		self.analyze_for(database_type.MySQL)
		tablename = usetablename or self.gettablename()
		self.lastcall_tablename = tablename

		lines = []
		for i in range(0,len(self.column_names)):
			line = '\t' + self.quote_name(self.column_names[i],database_type.MySQL) + ' ' + self.mysql_datatypes[i]
			if self.column_dateformats[i] != '':
				line += " COMMENT '" + self.mysql_datatypes[i] + ' format in csv [' + self.column_dateformats[i] + "]'"
			lines.append(line + self.sample_comment(i))

		sql = '/* DROP TABLE IF EXISTS ' + tablename + '; */\n'
		sql += 'CREATE TABLE IF NOT EXISTS ' + tablename + '(\n'
		sql += ',\n'.join(lines) + '\n)\n'
		sql += "COMMENT='This MySQL table was defined by schemawiz for loading the csv file " + self.sql_text(self.csvfilename) + ', delimiter (' + self.shown_delimiter() + ")';\n"

		return sql


if __name__ == '__main__':
	sys.exit(main())
