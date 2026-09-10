#!/usr/bin/env python3

#############################################################################
## Uses Spark to extract IP links from traces in JSON format pulled from
## Elasticsearch.
##
## Output format:
##
##   <link> <count>
##
## where <link> is
##
##   A=B      for adjacent address A and B, and
##   A-n-B    for addresses A and B separated by n nonresponding hops;
##
## and <count> is the number of traces where a given link appeared.
##
## If a trace has a responding destination, then the destination address
## will appear prefixed with "D" in a link.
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

def extract_ip_links(trace_json):
#   print("trace_json", trace_json)
   trace = json.loads(trace_json)
   path = extract_ip_path(trace)
#   print("path", path)

   link_counts = collections.Counter()
   count_ip_links(path, link_counts)
#   print("link_counts", link_counts)
   return link_counts.items()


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


def count_ip_links(path, link_counts):
   prev_hop = prev_addrs = None
   for hop, addrs in path:
      if prev_hop is not None:
         if hop == prev_hop + 1:
            gap = "="
         else:
            gap = "-{}-".format(hop - prev_hop - 1)

         if g_debug: print("{!r} {} {!r}".format(list(prev_addrs), gap,
                                                 list(addrs)))
         for src_addr in prev_addrs:
            for dst_addr in addrs:
               if src_addr != dst_addr:
                  link = "{}{}{}".format(src_addr, gap, dst_addr)
                  link_counts[link] += 1

      prev_hop = hop
      prev_addrs = addrs


#===========================================================================
# MAIN
#===========================================================================

spark = SparkSession.builder.appName("ip-links").getOrCreate()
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

rdd = es_rdd.values().flatMap(extract_ip_links)\
                     .reduceByKey(lambda a, b: a + b)
#rdd.saveAsTextFile(g_out)

df = spark.createDataFrame(rdd, "link: string, count: int")
df.write.csv(g_out)

spark.stop()
