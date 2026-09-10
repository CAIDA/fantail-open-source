#!/usr/bin/env python3

#############################################################################
## Uses Spark to annotate IP paths from Elasticsearch with IXP data
## from CAIDA Internet eXchange Points (IXPs) Dataset
## (https://www.caida.org/catalog/datasets/ixps/).
##
#############################################################################

"""Usage:
  spark-anno-ixps [options]
  spark-anno-ixps (-h | --help)
  spark-anno-ixps --version

Options:
  --time TIMESTAMP  Select single closest dataset to this date.
  --db PATH     Path to IXPs sqlite database file [default: ixps.db].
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
import radix
import sqlite3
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

def load_dataset(conn, dataset_id):
   retval = radix.Radix()
   cursor = conn.cursor()

   for row in conn.execute\
       ("""SELECT ix_id,name,v4prefixes FROM IXPs
           WHERE dataset_id=?""", (dataset_id,)):
      ix_id, name, v4prefixes = row

      if v4prefixes != "":  # can be empty if IXP only has IPv6 prefixes
         for prefix in v4prefixes.split(","):
            rnode = retval.add(prefix)
            rnode.data["ix_id"] = ix_id
            rnode.data["name"] = name
            rnode.data["v4prefixes"] = v4prefixes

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
g_dataset_label = None  # used for "id" field of "ixp" annotation object
g_radix = None

def open_ixp_db():
   global g_conn, g_dataset

   if not os.path.exists(args["--db"]):
      print("ERROR: ixp database file", args["--db"], "doesn't exist",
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
   global g_dataset_label, g_radix

   if g_conn is None:
      open_ixp_db()

      dataset_id, dataset_name, dataset_timestamp = g_dataset
      g_dataset_label = f"{dataset_name}@{dataset_timestamp}"
      g_radix = load_dataset(g_conn, dataset_id)

   trace = json.loads(trace_json)

   modified = False
   for hop in trace.get("hops", []):
      addr = hop["addr"]
      rnode = g_radix.search_best(addr)
      if rnode:
         modified = True
         prefix = rnode.prefix
         ix_id = rnode.data["ix_id"]
         name = rnode.data["name"]

         if g_debug:
            print(f" ... {addr} -> {prefix} {name}", file=sys.stderr)

         hop["ixp"] = { "id": f"{g_dataset_label}:{ix_id}",
                        "prefix": prefix, "name": name }

   return json.dumps(trace) if modified else trace_json


#---------------------------------------------------------------------------

if g_pipe:
   for line in sys.stdin:
      trace = line.strip()
      new_trace = annotate_ip_path(trace)
      print(new_trace)

   sys.exit(0)

#---------------------------------------------------------------------------

spark = SparkSession.builder.appName("anno-ixps").getOrCreate()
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
