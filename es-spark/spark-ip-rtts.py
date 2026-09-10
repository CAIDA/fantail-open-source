#!/usr/bin/env python3

#############################################################################
## Uses Spark to extract RTT values from traces in JSON format pulled
## from Elasticsearch.
##
## Output format:
##
##   <vp=addr> <count> <min> <max> <avg> <stddev> <25th> <50th> <75th> <95th>
##   <MONITOR>=192.0.2.1,6741,144.686,809.482,164.122,20.135,152.469,157.417,175.264,191.777
##
## where <count> is the number of RTT samples for the given <vp=addr>.
##
#############################################################################

"""Usage:
  spark-ip-rtts [options]
  spark-ip-rtts (-h | --help)
  spark-ip-rtts --version

Options:
  --qfile FILENAME  Spark file containing the query in JSON format.
  --out PATH     Output path (must not exist) [default: out].
  --index NAME   Elasticsearch index(es) [default: _all].
  --server HOST  Elasticsearch server hostname/address [default: localhost].
  --debug      Print additional debugging information.
  --dev        Run without Spark, reading traces from stdin.
  -h --help    Show this screen.
  --version    Show version.
"""

import collections
import json
import os
import sys
import time

from pyspark import SparkConf, SparkFiles
from pyspark.sql import SQLContext
from pyspark.sql import SparkSession

from docopt import docopt
args = docopt(__doc__, version='0.6')

g_qfile = args["--qfile"]
g_out = args["--out"]
g_index = args["--index"]
g_server = args["--server"]
g_debug = args["--debug"]
g_dev = args["--dev"]

#===========================================================================

def extract_ip_rtts(trace_json):
#   print("trace_json", trace_json)
   trace = json.loads(trace_json)
   vp_name = trace["vp_name"]

   path = extract_ip_path_with_rtts(trace)
#   print("path", path)

   retval = []
   for _, addr_rtts in path:
      for addr, rtt in addr_rtts:
         retval.append((f"{vp_name}={addr}", rtt))

   return retval


# Returns [ (hop_num, { (hop_address, rtt) }) ], sorted by hop_num.
def extract_ip_path_with_rtts(trace):
   path = collections.defaultdict(set)  # hop_num => { (address, rtt) }
   seen = {}  # address => hop_num; need for loop detection

   for hop in trace.get("hops", []):
      addr = hop["addr"]
      hop_num = hop["probe_ttl"]
      rtt = hop["rtt"]

      seen_hop_num = seen.get(addr)
      if seen_hop_num is not None and seen_hop_num < hop_num - 1:
#         print("deleting hops {} to {}".format(seen_hop_num + 1, hop_num))
         for n in list(filter(lambda n: n > seen_hop_num, path.keys())):
#            print(n)
            del path[n]

         break  # only allow loops involving repeated addrs in adjacent hops
         
      # Note: Ignore (erroneous) TTL-exeeded responses from the destination.
      # XXX:  We only accept echo-reply (icmp_type == 0), which assumes
      #       we're sending echo-request probes, so this won't work for
      #       UDP/TCP traceroute.
      if addr == trace["dest_addr"] and hop["icmp_type"] == 0:
         if hop_num in path:
            del path[hop_num] # discard addresses at the same hop as resp dest

         path[hop_num].add(("D" + addr, rtt))
         break

      seen[addr] = hop_num
      path[hop_num].add((addr, rtt))

   return sorted(path.items())


#===========================================================================
# MAIN
#===========================================================================

if g_dev:
   for line in sys.stdin:
      line = line.strip()
      rtts = extract_ip_rtts(line)
      for link, rtt in rtts:
         print(link, rtt)

   sys.exit(0)


#---------------------------------------------------------------------------

spark = SparkSession.builder.appName("ip-rtts").getOrCreate()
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

rdd = es_rdd.values().flatMap(extract_ip_rtts)
#rdd.saveAsTextFile(g_out + "-rdd")

df = spark.createDataFrame(rdd, "addr: string, rtt: float")
df.createOrReplaceTempView("rtts")

df2 = spark.sql("""
SELECT addr, count(*) AS count, min(rtt) AS min, max(rtt) AS max,
       bround(avg(rtt), 3) AS avg,
       bround(stddev(rtt), 3) AS stddev,
       bround(percentile_approx(rtt, 0.25), 3) AS pct25,
       bround(percentile_approx(rtt, 0.50), 3) AS pct50,
       bround(percentile_approx(rtt, 0.75), 3) AS pct75,
       bround(percentile_approx(rtt, 0.95), 3) AS pct95
FROM rtts GROUP BY addr""")
df2.write.csv(g_out)

spark.stop()
