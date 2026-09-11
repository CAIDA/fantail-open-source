# FANTAIL
Large-scale traceroute topology query and analysis system.

> [!WARNING]
> This repository is an archival open-source release. It may not build or run
> without modification and may depend on services that are no longer available.


## Table of Contents
* [Introduction](#introduction)
* [Dependencies](#dependencies)
* [Technologies Used](#technologies-used)
* [Features](#features)
* [Setup](#setup)
* [Usage](#usage)
* [Future Work](#future-work)
* [Contact](#contact)


## Introduction
FANTAIL is a system for storing and retrieving traceroutes via a query
page (`<PROJECT_URL>`). The [aliasq](<ALIASQ_REPO_URL>)
repository includes scripts to add annotations from other datasets.


## Dependencies
See [DEPENDENCIES.md](DEPENDENCIES.md) for an inventory of required CAIDA
datasets and repositories, retired or internal services, runtime software,
generated data files, and sanitized deployment-specific placeholders.


## Technologies Used
- Ruby
- Python
- Elasticsearch
- Redis


## Features
- Query by IP address/prefix or target autonomous system number


## Setup
Ideally FANTAIL will already be set up and not require building from
scratch, but if it needs it, the instructions are here:

<details>
<summary>Initial setup instructions</summary>

As an organization-specific project, this requires some specific resources
- Code was most recently tested on `<TEST_HOST>`
- Adding traces requires access to `<TRACE_DATA_DIR>` for trace files
- Extracting trace data requires `/opt/scamper/lib`
- Annotating from ITDK currently uses internal data to extract MIDAR targets

### Repo checkout and Python setup
```bash
export FANTAILDIR=/opt/fantail
export ALIASQDIR=/opt/fantail/aliasq
export PROCESSING=/var/tmp/fantail-processing
cd "$(dirname "$FANTAILDIR")"
git clone <FANTAIL_REPO_URL>
cd fantail
git clone <ALIASQ_REPO_URL>
git clone <ALIAS_RESOLUTION_REPO_URL>
cd alias-resolution
autoconf
./configure --with-scamper=/opt/scamper
make

cd $FANTAILDIR
# Set up venv
python3 -m venv venv
source venv/bin/activate
# FIXME Code won't work with current elasticsearch module
pip install -r requirements.txt
```

### Initializing annotation databases
> Document annotation database creation
```bash
cd $ALIASQDIR

# MIDAR aliases
sqlite3 aliases.db < create-state-db.sql

# ITDK AS numbers
sqlite3 asnums.db < create-asnums-db.sql

# IXP prefixes
sqlite3 ixps.db < create-ixps-db.sql
```

### Import initial data
> Use scripts to loop over old data
```bash
cd $ALIASQDIR
# MIDAR aliases don't have a script to loop over datasets for import yet
# Requires access to MIDAR run data, currently on
# <INTERNAL_HOST>:<MIDAR_RUN_DIR>/run-2*
# If doing initial database creation, probably best to just run on <INTERNAL_HOST> and
# copy DB file over, but future imports can just copy over new
# midar-noconflicts.sets file and use that.

# ITDK AS numbers
# Script automatically loops over all ITDK files
./do-import-asnums
# NB itdk-201004 data seems to have bad data, fix with
# echo "DELETE FROM asnums WHERE dataset_id=1 AND asnum='single'" | sqlite3 asnums.db
# Finish with "ANALYZE" to clean up db.
echo "ANALYZE" | sqlite3 asnums.db

# IXP prefixes
./do-import-ixps
echo "ANALYZE" | sqlite3 ixps.db
```
</details>

Similarly, the management scripts shouldn't need to be restarted, but if
they do, those instructions are here:

<details>
<summary>Process startup instructions</summary>

### Starting up worker processes
The [worker documentation](task-queue/README.md) describes how to set up and run the worker processes that perform the data collection and annotation.

### Starting up web process
The [web UI documentation](web-app/README.md) describes how to build and configure the web interface.

</details>


## Usage

### Repeated data import and processing

```bash
cd $FANTAILDIR
# Not sure if it matters which server one uses
export ES=<ELASTICSEARCH_HOST>

# Figure out last imported data
curl -H "Content-Type: application/json" -XPOST "${ES}:9200/traces.*/_search?size=0" --data @elasticsearch-api-input/min_max_timestamps.json | python -m json.tool
# aggregations["max_date"]["value"] will give the latest timestamp,
# e.g. 1667286851, so make human-readable with `date --date='@1667286851'`
# Because of the way traces are collected, it won't be a clean boundary but
# will generally indicate which files were last processed.

# Each month of import
export YYYY=2022
export MM=12
export WARTSDIR=<TRACE_DATA_DIR>
export FILELIST=files-$YYYY.$MM
export MONLIST=monitors-$YYYY.$MM

# Collect files and monitor names for later scripts
find $WARTSDIR/$YYYY/cycle-$YYYY$MM?? -name \*.warts.gz | sort > $FILELIST
cat $FILELIST | ./do-find-monitors $YYYY.$MM

# TODO Add check to make sure monitors-????.?? isn't empty

# Actual import
# XXX Relies on /opt/scamper/bin/sc_warts2json
#     existing; should make configurable
# NB  The first part creates indices that may exist, returning an error
#     that can be ignored.
./do-import-year $ES $YYYY $FILELIST $MONLIST

# Not sure why this isn't included in do-import-year; probably it should be
cat $MONLIST | ./do-refresh-interval on $ES $YYYY

# Double-check data was actually imported by checking max_timestamp again
curl -H "Content-Type: application/json" -XPOST "${ES}:9200/traces.*/_search?size=0" --data @elasticsearch-api-input/min_max_timestamps.json | python -m json.tool
```

### Repeated annotation imports
#### MIDAR
```bash
cd $ALIASQDIR
# Find last imported MIDAR data
./aliasq list
# e.g. itdk-20220224-midar
# Use next run date in alias-resolution folder
export YYYY=2023
export MM=03
export DD=01
./import-midar-sets --db=aliases.db itdk-$YYYY$MM$DD-midar $YYYY-$MM-$DD /var/tmp/fantail-scratch/alias-resolution/run-$YYYY$MM$DD/midar-analysis/midar-noconflicts.sets
# import-midar-sets sends its own ANALYZE command
```

#### ITDK
```bash
# Find last imported MIDAR data
echo "SELECT MAX(name) FROM datasets" | sqlite3 asnums.db
# e.g. itdk-202103
# Use next ITDK date in ITDK folder (<ITDK_DATA_DIR>)
export YYYY=2022
export MM=03
export ITDKDIR=<ITDK_DATA_DIR>/ITDK-$YYYY-$MM
./import-asnums itdk-$YYYY$MM $YYYY$MM <(bzip2 -dc $ITDKDIR/midar-iff.nodes.bz2) <(bzip2 -dc $ITDKDIR/midar-iff.nodes.as.bz2)
echo "ANALYZE" | sqlite3 asnums.db
```

#### IXPs
```bash
# Find last imported IXP data
echo "SELECT MAX(name) FROM datasets" | sqlite3 ixps.db
# e.g. ixps-202204
# Use next IXP date in <IXP_DATA_DIR>/ixs_*.jsonl
export YYYY=2022
export MM=07
export IXPDIR=<IXP_DATA_DIR>
./import-ixps ixps-$YYYY$MM $YYYY$MM $IXPDIR/ixs_$YYYY$MM.jsonl
# Might not be necessary for smaller databases but...
echo "ANALYZE" | sqlite3 ixps.db
```

#### Hostnames
The hostname annotation database is different than the others; because it summarizes many measurements into time ranges, the entire dataset needs to be re-read to generate the database. Because of that, we try to save the intermediate files for later processing.

```bash
# XXX Relies on /opt/scamper/lib
#     existing; should make configurable
# XXX Also uses specific path on <INTERNAL_HOST> for alias-resolution repo;
#     should copy over just the needed files
# Find last imported hostnames
echo "SELECT DATETIME(MAX(end_time), 'unixepoch') FROM Hostnames" | sqlite3 hostnames.db
# e.g. 2022-04-30 18:50:15
export YYYY=2022
export MM=05
cd $FANTAILDIR/dns-names
# Works on entire month; for a finer granularity the code will need some tweaks
$ALIASQDIR/do-condense-dnsnames $YYYY$MM
# The .log and .solutions files are only used to make a list of addresses.
rm target-digest.$YYYY$MM/*.log target-digest.$YYYY$MM/*.solutions

# Goes through unprocessed target-digest files, generates dns-names dirs, and creates dns-names.$YYYYMM/*.routers files.
DOIT=1 $ALIASQDIR/gen-monthly-addrs

# Yearly processing, probably broken into years for memory reasons
# Loop is only needed for the first run, assuming we save the yearly summary
# files for later
for Y in 2015 2016 2017 2018 2019 2020 2021 2022; do echo $Y; cat dns-names.$Y??/*.routers | sort -s -k 1,1 -k 2n,2 | $ALIASQDIR/combine-multresp > $PROCESSING/dns-names.$Y.sorted.combined; done

# Reads ALL data to create final runs for import
cat $PROCESSING/dns-names.????.sorted.combined | $ALIASQDIR/reduce-equal-runs | sort -T. -s -k 1,1 > $PROCESSING/dns-names.all.sorted.combined.runs.sorted

# Actual import
cd $ALIASQDIR
# Create database from scratch each time
sqlite3 hostnames.new.db < create-hostnames-db.sql
./import-hostnames --db hostnames.new.db $PROCESSING/dns-names.all.sorted.combined.runs.sorted
echo "ANALYZE" | sqlite3 hostnames.new.db
# Overwrites old db; use symbolic links if you want to keep old versions
mv hostnames.new.db hostnames.db
```

> Show how to use web UI here


## Future Work
To do:
- Use newer scamper code
- Get ITDK from released data
- Automate worker scripts
- Improve documentation


## Contact
The historical project contact is `<SUPPORT_EMAIL>`.
