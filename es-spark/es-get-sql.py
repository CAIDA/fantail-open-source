# Displays the document count and schema of an example Elasticsearch index using Spark SQL.
import sys
from pyspark import SparkConf
from pyspark.sql import SQLContext
from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("ES_Get").getOrCreate()
sc = spark.sparkContext
sqlContext = SQLContext(sc)

df = sqlContext.read.format("org.elasticsearch.spark.sql").load("traces.example.2018")
print("count", df.count())
df.printSchema()
spark.stop()
sys.exit(0)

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
    "es.read.field.as.array.include": "hops"
}

es_rdd = sc.newAPIHadoopRDD(
    inputFormatClass="org.elasticsearch.hadoop.mr.EsInputFormat",
    keyClass="org.apache.hadoop.io.NullWritable", 
    valueClass="org.elasticsearch.hadoop.mr.LinkedMapWritable", 
    conf=es_read_conf)

df = sqlContext.createDataFrame(es_rdd).collect()
print("count", df.count())

spark.stop()
