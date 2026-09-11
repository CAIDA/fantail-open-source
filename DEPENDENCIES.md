# FANTAIL dependencies and external resources

This is an inventory for future maintainers, not a tested installation guide.
It was assembled from the archived code and operational notes. The repository
does not include the datasets, services, credentials, databases, or deployed
configuration described below.

> [!WARNING]
> FANTAIL is an archival open-source release. It may not build or run without
> modification and may depend on services that are no longer available.

## CAIDA data and software

| Dependency | Where it is used | Availability or replacement work |
| --- | --- | --- |
| Ark/scamper traceroute data in compressed `warts` files | The import scripts expect files under `<TRACE_DATA_DIR>/<year>/cycle-<date>/*.warts.gz`; the web metadata build also scans these filenames. | Data is not included. Obtain suitable traceroute data and preserve or adapt the expected directory and filename conventions. Access to the original CAIDA archive is not assumed. |
| scamper | `do-import-warts2json` invokes `sc_warts2json`; hostname processing historically used `/opt/scamper/lib`. | Install a compatible scamper release. The converter defaults to `/opt/scamper/bin`, overridable with `SCAMPER_BIN_DIR`; other historical paths may require code or environment changes. |
| `<ALIASQ_REPO_URL>` (`aliasq`) | Creates and updates the alias, AS-number, hostname, and IXP SQLite databases and supplies hostname-processing utilities. Worker setup assumes it is checked out at `/opt/fantail/aliasq`. | Not included in this repository. Obtain the repository or reimplement the database creation/import commands named in `README.md`. |
| `<ALIAS_RESOLUTION_REPO_URL>` | Produces MIDAR alias-set files such as `midar-noconflicts.sets` and was used by the hostname pipeline. | Not included. The documented workflow also refers to `<INTERNAL_HOST>` and `<MIDAR_RUN_DIR>`; a maintainer must provide a replacement source and paths. |
| CAIDA ITDK data | Builds `aliases.db` from MIDAR output and `asnums.db` from `midar-iff.nodes.bz2` plus `midar-iff.nodes.as.bz2` under `<ITDK_DATA_DIR>`. | Data is not included. Obtain compatible ITDK releases and check their terms and formats before importing. |
| CAIDA Internet Exchange Points dataset | Builds `ixps.db` from files such as `<IXP_DATA_DIR>/ixs_YYYYMM.jsonl`. | Data is not included. Obtain a compatible release or replace the annotation step. |
| IPv4 Routed /24 DNS Names data and intermediate `target-digest`/`dns-names` files | Builds `hostnames.db`; the documented pipeline uses `do-condense-dnsnames`, `gen-monthly-addrs`, `combine-multresp`, `reduce-equal-runs`, and `import-hostnames` from `aliasq`. | Neither source data nor intermediate files are included. The workflow depended on CAIDA-local storage and an alias-resolution checkout and will need reconstruction. |
| `<METADATA_GRAPHQL_URL>` | `web-app/bin/gen-vp-metadata` requests monitor names and organization types to generate `vp-metadata.json`. | Sanitized organization-specific service endpoint. Supply a compatible GraphQL service or generate the metadata file another way. |
| AS-to-prefix HTTP API | The React target selector calls `/as2prefix/suggestions/...` and `/as2prefix/prefixes`; `AS2PREFIX_API_BASE_URL` can select another base path. | Service is not included. Deploy a compatible API, proxy the route, or remove this optional UI feature. |

The annotation workers require all four generated SQLite databases in the
directory passed with `--dbdir`: `aliases.db`, `asnums.db`, `hostnames.db`, and
`ixps.db`. The repository contains neither these databases nor all of the
schemas/importers needed to recreate them.

## Historical infrastructure and services

The files under `es-spark/` preserve an older batch-processing deployment. They
are not a portable cluster configuration.

- `comet-submit-job`, `comet-check-jobs`, and the `*.sb` scripts target the
  retired SDSC Comet host (`comet.sdsc.edu`) and its Slurm scheduler. They
  assume SSH access, an account named by `<SLURM_ACCOUNT>`, and directories
  represented by `<HPC_USER_HOME>`, `<PROJECT_STORAGE>`, and `<SCRATCH_DIR>`.
  A future maintainer must port this workflow to another scheduler or compute
  environment.
- The batch scripts expect Java, Hadoop/HDFS, Spark/PySpark, Slurm commands
  (`sbatch` and `sacct`), and an Elasticsearch-Hadoop connector at a path ending
  in `elasticsearch-spark-20_2.11-7.4.0.jar`. Spark, Scala, Java, and
  Elasticsearch versions must be mutually compatible.
- Optional `--notify` behavior in the Comet scripts loads the Ruby `marinda`
  library and contacts a Vela tuple-space service through `/tmp/localts.sock`
  and port `2101`. This CAIDA-specific service and library are not included;
  leave notifications disabled or replace the integration.
- Result collection assumes passwordless SSH and `rsync`. Some paths are
  configurable, but `task-queue/result-uploader` and `comet-check-jobs` retain
  sanitized `<RESULTS_SSH_USER>@<RESULTS_HOST>` destinations that must be
  changed before use.

## Datastores and network services

- **Elasticsearch:** stores traceroute indices named
  `traces.<monitor>.<year>`. The code and Spark connector reflect an older 7.x
  API. Server and Python client versions are not pinned as a compatible set;
  the existing README specifically warns that current `elasticsearch` modules
  may not work. Most scripts use port `9200`, while `do-import-warts2json`
  passes port `9201`, reflecting a deployment-specific endpoint that must be
  reviewed.
- **Redis 6.2 or newer:** transports tasks and results between the web process
  and workers. `task-queue/result-uploader` uses commands such as `LMOVE` that
  require Redis 6.2. Every deployment must use matching host, port, and database
  numbers across the web app and worker processes.
- **SQLite:** stores web accounts/query state (`web-app/state.db`), legacy
  Comet job state, and the four annotation databases listed above. The web
  process and result handler both require access to the same writable state
  database.
- **HTTP services:** the web client requires a FANTAIL API base URL
  (`<API_BASE_URL>`), and the application may require the metadata and
  AS-to-prefix services described above.

## Language and package dependencies

### Python

The scripts require Python 3. `requirements.txt` lists `docopt`,
`elasticsearch`, `elasticsearch-dsl`, `py-radix`, `python-dateutil`, `redis`,
`requests`, `tdigest`, and packaging support libraries. Versions are not
pinned, so installing the newest releases is not expected to reproduce the
historical environment. Spark scripts additionally import `pyspark`, which is
not listed in `requirements.txt` because it was supplied by the cluster.

### Ruby

The web application uses Bundler and the gems in `web-app/Gemfile.lock`,
including Sinatra 2.2.0, Redis 4.6.0, Amalgalite 1.7.0, bcrypt 3.1.18,
sinatra-flash 0.3.0, and WEBrick 1.7.0. The lockfile records Bundler 2.3.7.
The historical production deployment also used Apache with Passenger.

The Comet scripts separately require `sshkit`; their optional notification
path requires the unavailable or organization-specific `marinda` library.
Those dependencies are not declared in the web Gemfile.

### Rust

`scjson2fantail/` is an alternative converter built with Cargo. Its manifest
uses the Rust 2018 edition and declares `docopt`, `serde`, `serde_derive`, and
`serde_json` dependencies. A Rust toolchain and network access to the Cargo
registry are needed to build it.

### JavaScript

`web-app/react/` uses Node.js/npm, React 18, Vite 5, and ESLint 9. Exact package
versions and transitive dependencies are recorded in `package-lock.json`.
`npm run build-and-copy` replaces the checked-in generated
`web-app/public/targetquery-tabs.min.js` bundle.

## System tools

The documented workflows and scripts call common Unix tools plus `bash`,
`curl`, `gzip`, `bzip2`, `find`, `sort`, `uniq`, `fgrep`, `rsync`, `ssh`, GNU
Parallel (`parallel`), and the `sqlite3` CLI. Some commands are GNU-specific,
including `date --date`, and may need changes on BSD/macOS systems. Building
the HTML documentation under `web-app/docs/` requires `make` and `pandoc`.
The sample process configuration uses `tmux`/`tmuxinator` conventions.

## Required generated files and local configuration

A working deployment must create or supply at least the following:

- Elasticsearch indices populated from traceroute data.
- `web-app/config.yaml`, including Redis, session, state database, result path,
  SSL, and query limit settings.
- `web-app/state.db`, created from `web-app/bin/create-state-db.sql`, plus at
  least one account.
- `web-app/vp-metadata.json`, `web-app/public/vp-metadata.js`, and
  `web-app/public/vp-avail.js`.
- A writable result directory shared with, mounted from, or copied from the
  worker deployment.
- The four annotation databases described above when annotation or AS-number
  expansion is enabled.
- Credentials and network routes for Elasticsearch, Redis, any HTTP APIs, and
  any replacement batch/result-transfer infrastructure.

## Sanitized placeholders

Angle-bracket values such as `<ELASTICSEARCH_HOST>`, `<TRACE_DATA_DIR>`,
`<FANTAIL_REPO_URL>`, and `<SUPPORT_EMAIL>` are intentional sanitization
placeholders, not shell syntax or usable defaults. Search the repository for
`<[A-Z][A-Z0-9_]*>` before attempting a deployment and replace each operational
placeholder with a value appropriate for the new environment. Example-only
tokens such as `<MONITOR>`, `<VP_NAME>`, and `<EXAMPLE_HOSTNAME>` may remain in
documentation.

The operational placeholders fall into these groups:

- Project identity and locations: `<PROJECT_URL>`, `<FANTAIL_REPO_URL>`,
  `<ALIASQ_REPO_URL>`, `<ALIAS_RESOLUTION_REPO_URL>`, `<TRACE_DATA_DIR>`,
  `<ITDK_DATA_DIR>`, `<IXP_DATA_DIR>`, and `<MIDAR_RUN_DIR>`.
- Hosts and services: `<TEST_HOST>`, `<INTERNAL_HOST>`, `<PRODUCTION_HOST>`,
  `<WORKER_HOST>`, `<ELASTICSEARCH_HOST>`, `<REDIS_HOST>`, `<RESULTS_HOST>`,
  `<API_BASE_URL>`, `<METADATA_GRAPHQL_URL>`, `<DEVELOPMENT_REDIS_DB>`, and
  `<PRODUCTION_REDIS_DB>`.
- Cluster paths and identities: `<SLURM_ACCOUNT>`, `<HPC_USER_HOME>`,
  `<PROJECT_STORAGE>`, `<SCRATCH_DIR>`, `<DEPLOY_USER>`, and
  `<RESULTS_SSH_USER>`.
- Web configuration and identity: `<PUBLIC_SHARED_ACCOUNT>`, `<ADMIN_USER>`,
  `<ADMIN_PASSWORD>`, `<SESSION_DOMAIN>`, `<GENERATED_SESSION_SECRET>`,
  `<TRUSTED_NETWORK_CIDR>`, `<SUPPORT_ORG>`, and `<SUPPORT_EMAIL>`.
- Attribution and legal contacts: `<AUTHOR_NAME>`, `<AUTHOR_EMAIL>`, and
  `<LEGAL_CONTACT_EMAIL>`.
