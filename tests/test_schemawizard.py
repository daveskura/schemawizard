"""
  Checks that need no database server.  sqlite is tested for real, and Postgres and MySQL
  through their packages with a stand-in connection.

  py -m unittest discover tests
"""
import contextlib
import io
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from garbledave_package.garbledave import garbledave
from schemawizard_package import schemawizard
from schemawizard_package.schemawizard import database_type, dbthinger, schemawiz

HERE = os.path.dirname(os.path.abspath(__file__))

class FakeServer:
	"""Records the SQL, and answers the few queries that loading a table needs."""
	def __init__(self,columns=(),exists=False):
		self.columns = columns
		self.exists = exists
		self.queries = []
		self.answer = []
		self.connect_args = None
		self.description = [('x',)]
		self.autocommit = True
		self.in_transaction = False
		self.closed = 0
		self.info = mock.Mock(transaction_status=0)	# psycopg2: no transaction is open

	def connect(self,**args):
		self.connect_args = args
		return self

	def cursor(self): return self
	def set_session(self,**args): pass
	def is_connected(self): return True
	def close(self): pass

	def execute(self,sql,params=None):
		self.queries.append((sql,params))
		low = sql.lower()
		if 'create table' in low:
			self.exists = True
		if 'information_schema.columns' in low:
			self.answer = list(self.columns)
		elif 'referential_constraints' in low:
			self.answer = [(0,)]
		elif 'information_schema.tables' in low:
			self.answer = [(1 if self.exists else 0,)]
		else:
			self.answer = [(3,)]

	def fetchall(self):
		answer, self.answer = self.answer, []
		return answer

	def fetchone(self):
		return self.answer.pop(0) if self.answer else None

	def inserts(self):
		return [q for q in self.queries if 'INSERT INTO' in q[0]]

class SchemawizTest(unittest.TestCase):
	def setUp(self):
		self.start_dir = os.getcwd()
		self.tmp = tempfile.TemporaryDirectory()
		os.chdir(self.tmp.name)
		self.addCleanup(self.tmp.cleanup)
		self.addCleanup(os.chdir,self.start_dir)
		self.out = io.StringIO()
		quiet = contextlib.redirect_stdout(self.out)
		quiet.__enter__()
		self.addCleanup(quiet.__exit__,None,None,None)
		blocked = mock.patch('builtins.input',side_effect=AssertionError('asked for details'))
		blocked.start()
		self.addCleanup(blocked.stop)
		clean_env = mock.patch.dict(os.environ)
		clean_env.start()
		self.addCleanup(clean_env.stop)
		for name in list(os.environ):
			if name.startswith('MYSQLDAVE'):
				del os.environ[name]

	def write(self,text,name='t.csv',encoding='utf-8'):
		with open(name,'w',newline='',encoding=encoding) as f:
			f.write(text)
		return name

	def types(self,text,db=database_type.Postgres):
		obj = schemawiz(self.write(text))
		obj.analyze_csvfile(db)
		return dict(zip(obj.column_names,zip(obj.column_datatypes,obj.column_dateformats)))

	def use_server(self,target,server):
		p = mock.patch(target,side_effect=server.connect)
		p.start()
		self.addCleanup(p.stop)

	# ---- data types

	def test_type_fits_every_row(self):
		t = self.types('a,b,c,d\n1,1,2023-01-31,5\n2,1.5,hello,x\n')
		self.assertEqual([v[0] for v in t.values()],['bigint','numeric','text','text'])

	def test_mismatch_after_row_100(self):
		self.assertEqual(self.types('a,b\n' + '1,1\n' * 500 + 'x,1\n')['a'][0],'text')

	def test_blanks_and_nulls_fit_any_type(self):
		t = self.types('a,b,c\n,NULL,\n5,1.5,\nnone,,\n')
		self.assertEqual([v[0] for v in t.values()],['bigint','numeric','text'])

	def test_last_value_without_newline(self):
		obj = schemawiz(self.write('a,b\n1,132.49'))
		self.assertIn('eg. 132.49 ',obj.guess_sqlite_ddl('t'))

	def test_numbers_that_must_stay_text(self):
		t = self.types('zip,big,zero,neg,under\n00123,9999999999999999999999999999,0,-5,1_000\n')
		self.assertEqual([v[0] for v in t.values()],['text','text','bigint','bigint','text'])

	def test_date_format_fits_every_row(self):
		self.assertEqual(self.types('d,x\n2018-05-06,1\n2018-25-12,1\n')['d'],('date','YYYY-DD-MM'))
		self.assertEqual(self.types('d,x\n2018-05-06,1\n05/06/2018,1\n')['d'][0],'text')

	def test_every_default_date_format(self):
		for text, fmt in (('2018/10/15','YYYY/MM/DD'),('2018-10-15','YYYY-MM-DD'),('2018-Oct-15','YYYY-Mon-DD'),('10/15/2018','MM/DD/YYYY'),
				('Oct-15-2018','Mon-DD-YYYY'),('Oct-15-18','Mon-DD-YY'),('15-Oct-2018','DD-Mon-YYYY'),('20181015','YYYYMMDD'),('Jan 31/23','Mon dd/YY')):
			self.assertEqual(self.types('d\tx\n' + text + '\t1\n')['d'],('date',fmt),text)

	def test_not_dates(self):
		t = self.types('a,b,c\n12345678,2023-02-30,10051231\n')
		self.assertEqual([v[0] for v in t.values()],['bigint','text','bigint'])

	def test_timestamps(self):
		self.assertEqual(self.types('t,x\n2023-02-23 13:30:00,1\n')['t'],('timestamp','YYYY-MM-DD HH24:MI:SS'))
		self.assertEqual(self.types('t,x\n2023-03-31 10:21:49.254579-04:00,1\n')['t'][0],'timestamp')
		self.assertEqual(self.types('t,x\n2023-03-31T10:21:49Z,1\n')['t'][0],'timestamp')
		self.assertEqual(self.types('t,x\n2023-02-23 13:30:00,1\n',database_type.MySQL)['t'],('timestamp','%Y-%m-%d %H:%i:%s'))

	def test_day_and_month_order(self):
		for db, month, day in ((database_type.Postgres,'MM/DD/YYYY','DD/MM/YYYY'),(database_type.MySQL,'%m/%d/%Y','%d/%m/%Y')):
			either = self.types('d,t\n03/04/2024,03/04/2024 10:00:00\n',db)
			self.assertEqual([v[1].split(' ')[0] for v in either.values()],[month,month])
			clear = self.types('d,t\n03/04/2024,03/04/2024 10:00:00\n13/04/2024,05/04/2024 10:00:00\n',db)
			self.assertEqual([v[1].split(' ')[0] for v in clear.values()],[day,day])
			mixed = self.types('d,e\n13/04/2024,04/13/2024\n',db)
			self.assertEqual([v[1] for v in mixed.values()],[day,month])

	def test_added_formats(self):
		obj = schemawiz(self.write('d,t\n31.12.2020,31.12.2020 23:59\n'))
		for fmt in ('DD.MM.YYYY','%d.%m.%Y'):
			obj.add_date_format(fmt)
		for fmt in ('DD.MM.YYYY HH24:MI','%d.%m.%Y %H:%i'):
			obj.add_timestamp_format(fmt)
		self.assertIn('[DD.MM.YYYY HH24:MI]',obj.guess_postgres_ddl('t'))
		self.assertIn('[%d.%m.%Y]',obj.guess_mysql_ddl('t'))

	def test_chk_date(self):
		self.assertEqual(dbthinger('2023-01-31').date_type,1)

	# ---- reading files

	def test_quoted_values(self):
		obj = schemawiz(self.write('"last, first",b\n"x, ""y""",2\n"two\nlines",3\n'))
		ddl = obj.guess_sqlite_ddl('t')
		self.assertEqual(obj.column_names,['last_first','b'])
		self.assertIn('b integer',ddl)

	def test_byte_order_mark(self):
		self.assertEqual(schemawiz(os.path.join(HERE,'testcase1.csv')).column_names,['first_name','cost','long_description'])

	def test_column_names(self):
		obj = schemawiz(self.write('col1,col2,,Port#,port,2020 total\n1,2,3,4,5,6\n'))
		self.assertEqual(obj.column_names,['col1','col2','column3','Port','port_2','_2020_total'])

	def test_second_file_replaces_the_first(self):
		obj = schemawiz(self.write('a,b\n1,2\n','one.csv'))
		obj.guess_postgres_ddl('t')
		obj.loadcsvfile(self.write('c;d\nx;y\n','two.csv'))
		ddl = obj.guess_postgres_ddl('t')
		self.assertIn('c text',ddl)
		self.assertNotIn('a bigint',ddl)

	def test_each_database_gets_its_own_date_format(self):
		obj = schemawiz(self.write('d,x\n2018-10-15,1\n'))
		self.assertIn('d text',obj.guess_sqlite_ddl('t'))
		self.assertIn('[YYYY-MM-DD]',obj.guess_postgres_ddl('t'))
		self.assertIn('[%Y-%m-%d]',obj.guess_mysql_ddl('t'))
		self.assertIn('d DATE',obj.guess_BigQuery_ddl())

	def test_bad_files(self):
		self.assertRaises(OSError,schemawiz,'missing.csv')
		self.assertRaises(ValueError,schemawiz,self.write(''))
		self.assertRaises(ValueError,schemawiz().loadcsvfile,'')

	def test_no_file_gives_a_template(self):
		self.assertIn('field1 date',schemawiz().guess_postgres_ddl('t'))

	def test_force_delimiter(self):
		obj = schemawiz()
		obj.force_delimiter = '|'
		obj.loadcsvfile(self.write('a,b|c\n1|2\n'))
		self.assertEqual(obj.column_names,['ab','c'])

	# ---- the statements

	def test_sample_cannot_end_the_comment(self):
		ddl = schemawiz(self.write('a,b\n*/ DROP TABLE x; /*,1\n')).guess_sqlite_ddl('t')
		sqlite3.connect(':memory:').execute(ddl)
		self.assertNotIn('eg. */',ddl)

	def test_reserved_words(self):
		obj = schemawiz(self.write('Order,open\n1,2\n'))
		self.assertIn('\t"order" bigint',obj.guess_postgres_ddl('t'))
		self.assertIn('\t`Order` bigint',obj.guess_mysql_ddl('t'))
		self.assertIn('\topen bigint',obj.guess_mysql_ddl('t'))

	def test_quote_in_file_name(self):
		obj = schemawiz(self.write('a,b\n1,2\n',"dave's.csv"))
		self.assertIn("dave''s.csv",obj.guess_postgres_ddl('t'))
		self.assertIn("dave\\'s.csv",obj.guess_mysql_ddl('t'))

	def test_bigquery(self):
		ddl = schemawiz(self.write('d\tn\n2018-10-15\t1.5\n')).guess_BigQuery_ddl('p','ds','t')
		self.assertIn('PARTITION BY d\nOPTIONS (',ddl)
		self.assertNotIn('CLUSTER',ddl)
		ddl = schemawiz(self.write('n,m\n1.5,2.5\n')).guess_BigQuery_ddl('p','ds','t')
		self.assertIn('\n)\nOPTIONS (',ddl)
		self.assertNotIn('partition',ddl)
		self.assertIn("field_delimiter = '\\t'",schemawiz(self.write('a\tb\n1\t2\n')).guess_BigQueryExternal_ddl())

	def test_mysql_keeps_all_the_digits(self):
		self.assertIn('n double',schemawiz(self.write('n,m\n1234567.89,1\n')).guess_mysql_ddl('t'))

	# ---- loading

	def test_sqlite_create_and_load(self):
		obj = schemawiz()
		obj.dbthings.sqlite_db.db_conn_dets.DB_NAME = 'my.db'
		f = self.write('col1,col2,,order\n1,"a, b",2.5,x\n2,c,3.5,y')
		self.assertEqual(obj.createload_sqlite_from_csv(f,'t','t.ddl'),'t')
		self.assertEqual(obj.createload_sqlite_from_csv(f,'t'),'')
		self.assertEqual(obj.justload_sqlite_from_csv(f,'t'),'t')
		self.assertEqual(obj.justload_sqlite_from_csv(f,'missing'),'')
		self.assertTrue(os.path.exists('t.ddl'))
		conn = sqlite3.connect('my.db')
		rows = conn.execute('SELECT * FROM t').fetchall()
		conn.close()
		self.assertEqual(rows,[(1,'a, b',2.5,'x'),(2,'c',3.5,'y')] * 2)

	def test_mysql_create_and_load(self):
		server = FakeServer([('d','date','QUOTE',1,'date format in csv [%Y-%m-%d]'),('col1','bigint','NO QUOTE',2,'')])
		self.use_server('mysql.connector.connect',server)
		with open('.schemawiz_config2','w') as f:
			f.write(garbledave().garbleit('default - me - pw - host - 3306 - mydb') + '\n')
		f = self.write('d,col1\n2018-10-15,1\n,2\n')
		self.assertEqual(schemawiz().createload_mysql_from_csv(f,'t'),'t')
		self.assertEqual(server.connect_args['user'],'me')
		sql, params = server.inserts()[0]
		self.assertIn('(d,col1)',sql)
		self.assertEqual(params,['2018-10-15','%Y-%m-%d','1',None,'%Y-%m-%d','2'])

	def test_mysql_env_login(self):
		server = FakeServer([('a','bigint','NO QUOTE',1,'')],exists=True)
		self.use_server('mysql.connector.connect',server)
		os.environ.update({'MYSQLDAVE_DB_USERNAME': 'envuser','MYSQLDAVE_DB_PASSWORD': 'x','MYSQLDAVE_DB_NAME': 'd'})
		self.assertEqual(schemawiz().justload_mysql_from_csv(self.write('a,\n1,\n'.replace(',','')),'t'),'t')
		self.assertEqual(server.connect_args['user'],'envuser')

	def test_postgres_create_and_load(self):
		server = FakeServer([('d','date','QUOTE',1,'date format in csv [YYYY-MM-DD]'),('col1','bigint','NO QUOTE',2,None)])
		self.use_server('psycopg2.connect',server)
		with open('.schemawiz_config1','w') as f:
			f.write(garbledave().garbleit('default - me - pw - host - 5432 - mydb - public') + '\n')
		f = self.write('d,col1\n2018-10-15,1\n,2\n')
		self.assertEqual(schemawiz().createload_postgres_from_csv(f,'t'),'t')
		sql, params = server.inserts()[0]
		self.assertIn('(d,col1)',sql)
		self.assertIn('(to_date(%s,%s),%s),(to_date(%s,%s),%s)',sql)
		self.assertEqual(params,['2018-10-15','YYYY-MM-DD','1',None,'YYYY-MM-DD','2'])

	def test_postgres_load_with_other_alphabets(self):
		server = FakeServer([('name','text','QUOTE',1,None),('d','date','QUOTE',2,'date format in csv [YYYY-MM-DD]')])
		self.use_server('psycopg2.connect',server)
		with open('.schemawiz_config1','w') as f:
			f.write(garbledave().garbleit('default - me - pw - host - 5432 - mydb - public') + '\n')
		f = self.write('name,d\n\u5317\u4eac,2020-01-31\nx,\n')
		self.assertEqual(schemawiz().createload_postgres_from_csv(f,'t'),'t')
		self.assertEqual(server.inserts()[0][1],['\u5317\u4eac','2020-01-31','YYYY-MM-DD','x',None,'YYYY-MM-DD'])

	def test_connection_saved_by_an_older_version(self):
		server = FakeServer()
		self.use_server('mysql.connector.connect',server)
		self.use_server('psycopg2.connect',server)
		with open('.schemawiz_config2','w') as f:
			f.write(garbledave().garbleit('old - pw - host - 3306 - mydb'))
		with open('.schemawiz_config1','w') as f:
			f.write(garbledave().garbleit('oldpg - pw - host - 5432 - mydb - public'))
		things = dbthinger()
		things.connect_local_db(database_type.MySQL)
		self.assertEqual(server.connect_args['user'],'old')
		things.connect_local_db(database_type.Postgres)
		self.assertEqual(server.connect_args['user'],'oldpg')

	def test_forget_keeps_named_connections(self):
		with open('.schemawiz_config2','w') as f:
			for name in ('default','work'):
				f.write(garbledave().garbleit(name + ' - me - pw - host - 3306 - mydb') + '\n')
		obj = schemawiz()
		obj.newconnections()	# the others have no saved file, which is fine
		with open('.schemawiz_config2') as f:
			self.assertEqual(garbledave().ungarbleit(f.read()),'work - me - pw - host - 3306 - mydb\n')

	# ---- command line

	def test_command_line(self):
		self.assertEqual(schemawizard.main([]),0)
		self.assertIn('usage',self.out.getvalue())
		self.assertEqual(schemawizard.main([self.write('a,b\n1,2\n'),'mysql','t']),0)
		self.assertIn('CREATE TABLE IF NOT EXISTS t(',self.out.getvalue())
		self.assertEqual(schemawizard.main(['missing.csv']),1)

if __name__ == '__main__':
	unittest.main()
