#!/usr/bin/env python3

#############################################################################
## Uses Spark to annotate IP paths from Elasticsearch with dns-names data.
##
#############################################################################

"""Usage:
  spark-anno-hostnames [options]
  spark-anno-hostnames (-h | --help)
  spark-anno-hostnames --version

Options:
  --db PATH     Path to hostnames sqlite database file [default: hostnames.db].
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

g_qfile = args["--qfile"]
g_out = args["--out"]
g_index = args["--index"]
g_server = args["--server"]
g_debug = args["--debug"]
g_pipe = args["--pipe"]
g_rdd_pipe = args["--rdd-pipe"]

if not g_pipe:
   from pyspark import SparkConf, SparkFiles
   from pyspark.sql import SQLContext
   from pyspark.sql import SparkSession

#===========================================================================

def find_closest_record(conn, target_addr, target_time):
   cur = conn.cursor()

   cur.execute("""SELECT * FROM Hostnames
                  WHERE address=? AND start_time < ?
                  ORDER BY start_time DESC LIMIT 1""",
               (target_addr, target_time))
   row_before = cur.fetchone()
   if g_debug:
      print(f"#   row_before={row_before}", file=sys.stderr)

   if row_before is not None:
      end_time = row_before[2]
      if target_time <= end_time:
         return row_before

   # by here, row_before is either None or doesn't enclose target_time

   cur.execute("""SELECT * FROM Hostnames
                  WHERE address=? AND start_time >= ?
                  ORDER BY start_time LIMIT 1""",
               (target_addr, target_time))
   row_after = cur.fetchone()
   if g_debug:
      print(f"#   row_after={row_after}", file=sys.stderr)

   if row_after is None:
      return row_before  # could be None

   if row_before is None:
      return row_after

   # by here, target_time lies between (i.e., outside) row_before and row_after

   end_time_before = row_before[2]
   delta_before = target_time - end_time_before

   start_time_after = row_after[1]
   delta_after = start_time_after - target_time

   if delta_before < delta_after:
      return row_before
   else:
      return row_after


# Parses a dotted-decimal IP address and returns the addr as a native integer.
def ipaddr_atoi(s):
   try:
      addr_bytes = socket.inet_aton(s)
      return struct.unpack("!L", addr_bytes)[0]
   except:
      return None


#===========================================================================
# MAIN
#===========================================================================

g_conn = None

def open_hostnames_db():
   global g_conn

   if not os.path.exists(args["--db"]):
      print("ERROR: hostnames database file", args["--db"], "doesn't exist",
            file=sys.stderr)
      sys.exit(1)

   db_uri = "file:{}?mode=ro".format(args["--db"])  # open in read-only mode
   g_conn = sqlite3.connect(db_uri, uri=True)


#---------------------------------------------------------------------------

def annotate_ip_path(trace_json):
   if g_conn is None:
      open_hostnames_db()

   trace = json.loads(trace_json)
   trace_time = trace["timestamp"]

   modified = False
   for hop in trace.get("hops", []):
      addr = ipaddr_atoi(hop["addr"])
      row = find_closest_record(g_conn, addr, trace_time)
      if row is None:
         continue

      if g_debug:
         _address, start_time, end_time, lookup_count, hostnames = row

         if True:
            start_time = time.strftime("%Y-%m-%dT%H:%M:%S",
                                       time.gmtime(start_time))
            end_time = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(end_time))

         print(f" ... {hop['addr']} -> ", start_time, end_time, lookup_count,
               hostnames, file=sys.stderr)

      modified = True
      hostnames = row[4].split("|")
      hop["hostnames"] = { "id": f"dns-names@{trace_time}",
                           "values": hostnames }


   return json.dumps(trace) if modified else trace_json


#---------------------------------------------------------------------------

if g_pipe:
   for line in sys.stdin:
      trace = line.strip()
      new_trace = annotate_ip_path(trace)
      print(new_trace)

   sys.exit(0)

#---------------------------------------------------------------------------

spark = SparkSession.builder.appName("anno-hostnames").getOrCreate()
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
