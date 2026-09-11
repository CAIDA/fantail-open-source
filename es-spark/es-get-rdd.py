# Extracts unique hop addresses from an example Elasticsearch index using Spark RDDs.
import json
import sys

from pyspark import SparkConf
from pyspark.sql import SQLContext
from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("ES_Get").getOrCreate()
sc = spark.sparkContext

q ="""{
  "query": {
    "match_all": {}
  }  
}"""

es_read_conf = {
    "es.nodes" : "localhost",
    "es.port" : "9200",
    "es.resource" : "traces.example.2018",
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
rdd.saveAsTextFile("addrs")

spark.stop()
