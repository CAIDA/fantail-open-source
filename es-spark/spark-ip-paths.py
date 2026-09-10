#!/usr/bin/env python3

#############################################################################
## Uses Spark to extract unique IP paths from traces in JSON format pulled
## from Elasticsearch.
##
## Output format:
##
##   <path> <count>
##
## where <path> is a sequence of hops separated by "=" or "-n-".
## Specifically, for hop addresses A and B, a <path> will have
##
##   A=B      for adjacent address A and B, and
##   A-n-B    for addresses A and B separated by n nonresponding hops.
##
## If a trace has a responding destination, then the destination address
## will appear prefixed with "D" in the path.  If a hop has more than one
## address in a path, then all hop addresses are listed separated with commas
## in the output.
##
## <count> is the number of traces with the given path.
##
## For example:
##
## 192.0.2.1=192.0.2.2=198.51.100.1,198.51.100.2=198.51.100.3=203.0.113.1-2-203.0.113.2=D203.0.113.3 1
##
## represents the following path
##
## 192.0.2.1
## 192.0.2.2
## 198.51.100.1,198.51.100.2 (two addresses at this hop)
## 198.51.100.3
## 203.0.113.1
## *
## *
## 203.0.113.2
## 203.0.113.3 (responding destination)
##
#############################################################################

"""Usage:
  spark-ip-links [options]
  spark-ip-links (-h | --help)
  spark-ip-links --version

Options:
  --qfile FILENAME  Spark file containing the query in JSON format.
  --out PATH     Output path (must not exist) [default: out].
  --index NAME   Elasticsearch index(es) [default: _all].
  --server HOST  Elasticsearch server hostname/address [default: localhost].
  --debug      Print additional debugging information.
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

#===========================================================================

def extract_ip_paths(trace_json):
#   print("trace_json", trace_json)
   trace = json.loads(trace_json)
   path = extract_ip_path(trace)
#   print("path", path)

   path_counts = collections.Counter()
   count_ip_paths(path, path_counts)
#   print("path_counts", path_counts)
   return path_counts.items()


# Returns [ (hop_num, { hop_address }) ], sorted by hop_num.
def extract_ip_path(trace):
   path = collections.defaultdict(set)  # hop_num => { address }
   seen = {}  # address => hop_num; need for loop detection

   for hop in trace.get("hops", []):
      addr = hop["addr"]
      hop_num = hop["probe_ttl"]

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

         path[hop_num].add("D" + addr)
         break

      seen[addr] = hop_num
      path[hop_num].add(addr)

   return sorted(path.items())


def count_ip_paths(path, path_counts):
   segments = []

   prev_hop = None
   for hop, addrs in path:
      if prev_hop is not None:
         if hop == prev_hop + 1:
            gap = "="
         else:
            gap = "-{}-".format(hop - prev_hop - 1)

         segments.append(gap)

      prev_hop = hop
      segments.append(",".join(sorted(addrs)))

   path_counts["".join(segments)] += 1


#===========================================================================
# MAIN
#===========================================================================

spark = SparkSession.builder.appName("ip-paths").getOrCreate()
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

rdd = es_rdd.values().flatMap(extract_ip_paths)\
                     .reduceByKey(lambda a, b: a + b)
#rdd.saveAsTextFile(g_out)

df = spark.createDataFrame(rdd, "path: string, count: int")
df.write.csv(g_out)

spark.stop()
