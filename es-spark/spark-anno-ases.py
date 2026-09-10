#!/usr/bin/env python3

#############################################################################
## Uses Spark to annotate IP paths from Elasticsearch with ITDK AS assignments
## (via bdrmapIT or earlier techniques).
##
#############################################################################

"""Usage:
  spark-anno-ases [options]
  spark-anno-ases (-h | --help)
  spark-anno-ases --version

Options:
  --time TIMESTAMP  Select single closest dataset to this date.
  --db PATH     Path to AS nums sqlite database file [default: asnums.db].
  --qfile FILENAME  Spark file containing the query in JSON format.
  --out PATH     Output path (must not exist) [default: out].
  --index NAME   Elasticsearch index(es) [default: _all].
  --server HOST  Elasticsearch server hostname/address [default: localhost].
  --debug      Print additional debugging information.
  --pipe       Process traces from stdin and write to stdout (no Spark).
  --rdd-pipe  Do Spark processing with RDD.pipe().
  -h --help    Show this screen.
  --version    Show version.
"""

import json
import os
import socket
import sqlite3
import struct
import sys
import time

g_full_args = " ".join(sys.argv[1:])
g_pipe_command = "python3 " + os.path.abspath(__file__) + " --pipe " + g_full_args

from docopt import docopt
args = docopt(__doc__, version='0.6')

def parse_nonnegative_arg(s):
   try:
      n = int(s)
      if n < 0: raise RuntimeError
      return n
   except:
      print(f"ERROR: invalid argument '{s}'; must be a number >= 0",
            file=sys.stderr)
      sys.exit(1)

#---------------------------------------------------------------------------

g_qfile = args["--qfile"]
g_out = args["--out"]
g_index = args["--index"]
g_server = args["--server"]
g_debug = args["--debug"]
g_pipe = args["--pipe"]
g_rdd_pipe = args["--rdd-pipe"]

if args["--time"] is None:
   print("ERROR: must specify --time", file=sys.stderr)
   sys.exit(1)

g_time = parse_nonnegative_arg(args["--time"])

if not g_pipe:
   from pyspark import SparkConf, SparkFiles
   from pyspark.sql import SQLContext
   from pyspark.sql import SparkSession

#===========================================================================

def ipaddr_to_string(n):
   return socket.inet_ntoa(struct.pack("!L", n))


# Parses a dotted-decimal IP address and returns the addr as a native integer.
def ipaddr_atoi(s):
   try:
      addr_bytes = socket.inet_aton(s)
      return struct.unpack("!L", addr_bytes)[0]
   except:
      return None


def find_asnums(conn, datasets, target_txt):
   retval = []
   cursor = conn.cursor()

   dataset_ids = ",".join([str(row[0]) for row in datasets])
   target = ipaddr_atoi(target_txt)
   for row in conn.execute\
       (f"""SELECT asnum,name,datetime
            FROM ASNums JOIN Datasets ON dataset_id=Datasets.id
            WHERE address=? AND dataset_id IN ({dataset_ids})
            ORDER BY datetime""", (target,)):
      asnum, name, datetime = row
      retval.append((name, datetime, asnum))

   return retval


def find_closest_dataset(conn, timestamp):
   row_before = None
   for row in conn.execute("""SELECT * FROM Datasets
                              WHERE datetime < ?
                              ORDER BY datetime DESC LIMIT 1""",
                           (timestamp,)):
      row_before = row

   row_after = None
   for row in conn.execute("""SELECT * FROM Datasets
                              WHERE datetime >= ?
                              ORDER BY datetime LIMIT 1""",
                           (timestamp,)):
      row_after = row

   if g_debug:
      print(f"row_before={row_before}", file=sys.stderr)
      print(f"row_after={row_after}", file=sys.stderr)

   if row_before is not None and row_after is not None:
      if abs(timestamp - row_before[2]) < abs(timestamp - row_after[2]):
         return row_before
      else:
         return row_after
   elif row_before is not None:
      return row_before
   elif row_after is not None:
      return row_after
   else:
      return None


#===========================================================================
# MAIN
#===========================================================================

g_conn = None
g_dataset = None

def open_asnum_db():
   global g_conn, g_dataset

   if not os.path.exists(args["--db"]):
      print("ERROR: asnum database file", args["--db"], "doesn't exist",
            file=sys.stderr)
      sys.exit(1)

   db_uri = "file:{}?mode=ro".format(args["--db"])  # open in read-only mode
   g_conn = sqlite3.connect(db_uri, uri=True)

   g_dataset = find_closest_dataset(g_conn, g_time)
   if g_dataset is None:
      print("ERROR: No matching datasets found.", file=sys.stderr)
      sys.exit(1)


#---------------------------------------------------------------------------

def annotate_ip_path(trace_json):
   if g_conn is None:
      open_asnum_db()

   trace = json.loads(trace_json)

   modified = False
   for hop in trace.get("hops", []):
      addr = hop["addr"]
      asnums = find_asnums(g_conn, [g_dataset], addr)
      if len(asnums) > 1:
         print("INTERNAL ERROR: UNIMPLEMENTED", file=sys.stderr)
         sys.exit(1)

      # XXX not implemented for multiple asnums
      for dataset_name, timestamp, asnum in asnums:
         modified = True
         hop["asnum"] = { "id": f"{dataset_name}@{timestamp}", "value": asnum }

   return json.dumps(trace) if modified else trace_json


#---------------------------------------------------------------------------

if g_pipe:
   for line in sys.stdin:
      trace = line.strip()
      new_trace = annotate_ip_path(trace)
      print(new_trace)

   sys.exit(0)

#---------------------------------------------------------------------------

spark = SparkSession.builder.appName("anno-ases").getOrCreate()
sc = spark.sparkContext

q = """{
  "query": {
    "match_all": {}
  }  
}"""

if g_qfile is not None:
   path = SparkFiles.get(g_qfile)
   with open(path, "r") as f:
      q = f.read()

es_read_conf = {
    "es.nodes" : g_server,
    "es.port" : "9200",
    "es.resource" : g_index,
    "es.query" : q,
    "es.read.field.as.array.include": "hops",
    "es.output.json": "true"
}

es_rdd = sc.newAPIHadoopRDD(
    inputFormatClass="org.elasticsearch.hadoop.mr.EsInputFormat",
    keyClass="org.apache.hadoop.io.NullWritable", 
    valueClass="org.elasticsearch.hadoop.mr.LinkedMapWritable", 
    conf=es_read_conf)

if g_rdd_pipe:
   rdd = es_rdd.values().pipe(g_pipe_command)
else:
   rdd = es_rdd.values().map(annotate_ip_path)

rdd.saveAsTextFile(g_out)
spark.stop()
