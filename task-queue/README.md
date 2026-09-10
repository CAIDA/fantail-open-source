# FANTAIL Worker Process Setup

The user-submitted queries are passed to worker processes via Redis, so
they all need access to the Redis server at `<REDIS_HOST>`. The
following setup is run on `<WORKER_HOST>` but can be split across multiple
machines if the processing turns out to be very computation-intensive.

Currently Redis keys from past queries and intermediate files are not
removed when the final results are transferred to the web server.
They should be removed in the future.

```bash
export FANTAILDIR=/opt/fantail
export ALIASQDIR=/opt/fantail/aliasq
export PROCESSING=/var/tmp/fantail-processing
export FANTAIL_ES_SERVER=<ELASTICSEARCH_HOST>
export REDIS_HOST=<REDIS_HOST>
# Use <PRODUCTION_REDIS_DB> for production and <DEVELOPMENT_REDIS_DB> for development/testing
export REDIS_DB=<DEVELOPMENT_REDIS_DB>

cd $FANTAILDIR/task-queue
# XXX Processing scripts assume these are in the same directory
ln -s ../es-spark/spark-anno-aliases.py
ln -s ../es-spark/spark-anno-ases.py
ln -s ../es-spark/spark-anno-hostnames.py
ln -s ../es-spark/spark-anno-ixps.py

# task-scheduler coordinates tasks between workers
./task-scheduler --host $REDIS_HOST --db $REDIS_DB run &

# query-worker requires FANTAIL_ES_SERVER to be set, and multiple worker
# instances can be run with different values (<ELASTICSEARCH_HOST>) to spread
# the query/processing load.
./query-worker --host $REDIS_HOST --db $REDIS_DB --dbdir=$ALIASQDIR --outdir=$PROCESSING/out --tmpdir=$PROCESSING/out --fantail=../fantail &

# Set results directory (on remote server) to wherever web instance will
# read them
export RESULTS=/opt/fantail/web-app/public/results
# XXX result-uploader is currently hardcoded to transfer to <RESULTS_SSH_USER>@<RESULTS_HOST>
# This requires proper SSH key setup and/or changing the code to transfer
# elsewhere.
./result-uploader --host $REDIS_HOST --db $REDIS_DB --resultdir $RESULTS &
```
