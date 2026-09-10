#############################################################################
## Uses Spark to extract all unique IP addresses from traces in JSON format
## pulled from Elasticsearch.
##
## This doesn't output the source, and this only outputs the destination if
## it responded.
##
#############################################################################

"""Usage:
  spark-hop-addrs [options]
  spark-hop-addrs (-h | --help)
  spark-hop-addrs --version

Options:
  --qfile FILENAME  Spark file containing the query in JSON format.
  --out PATH     Output path (must not exist) [default: out].
  --index NAME   Elasticsearch index(es) [default: _all].
  --server HOST  Elasticsearch server hostname/address [default: localhost].
  --debug      Print additional debugging information.
  -h --help    Show this screen.
  --version    Show version.
"""

import json
import sys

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

spark = SparkSession.builder.appName("hop-addrs").getOrCreate()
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

rdd = es_rdd.values().flatMap(lambda s: json.loads(s)["hop_addrs"]).distinct()
rdd.saveAsTextFile(g_out)

spark.stop()
