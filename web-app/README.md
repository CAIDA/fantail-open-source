# FANTAIL Web UI setup

FANTAIL's web UI currently runs on `<PRODUCTION_HOST>` as the `<DEPLOY_USER>` user.
It is run using the Passenger module in apache. For the production site,
it should be started up automatically, and can be managed using
`passenger-config`.

For example, if the code or config has been changed, one can restart
with `passenger-config restart-app` (for interactive use) or
`passenger-config restart-app /opt/fantail/web-app` as
a single-liner.

The following code is how to build a site from scratch, e.g. for local
development. The examples should be edited to match your use case; in
particular the dates of imported data will differ.

For development, one also needs to run a complete set of worker scripts
found in `task-queue`.

```bash
# Web development machine should have ruby/gem/bundler
git clone <FANTAIL_REPO_URL>
cd fantail/web-app

# Web app requires several data files to run

# state.db
sqlite3 state.db < bin/create-state-db.sql
# Create <PUBLIC_SHARED_ACCOUNT> user (requires exact username)
bin/add-account --user <PUBLIC_SHARED_ACCOUNT> --password "$(ruby -e 'require "securerandom"; puts SecureRandom.hex(16)')" --state-db state.db
# Create admin user (any username allowed)
bin/add-account --user <ADMIN_USER> --password <ADMIN_PASSWORD> --features admin --full-name "FANTAIL admin" --state-db state.db

# vp-avail.js
# Initial setup requires going through all warts files, but if file lists are
# saved from previous imports, they can be concatenated to save time.
find <TRACE_DATA_DIR> -type f -name \*.warts.gz > files-2016-2022.out
cat files-2016-2022.out | ../compute-data-dates | ../condense-data-dates --json > vp-avail.json

# vp-avail.js is vp-avail.json with extra variable names at the top
echo "var data_import_start_date = '2016-01-01';\
var data_import_end_date = '2022-12-31';\
var vp_data_avail =" | cat - vp-avail.json > public/vp-avail.js

# vp-metadata.json
bin/gen-vp-metadata --vp-avail vp-avail.json > vp-metadata.json

# vp-metadata.js is vp-metadata.json with variable name at the top
echo "var vp_data =" | cat - vp-metadata.json > public/vp-metadata.js
```

`main.rb` requires a `config.yaml` file to do basic setup (and will look
for it in its working directory). Here is an example of one to develop
with:

```yaml
---
result_path: public/results
redis_host: <REDIS_HOST>
redis_port: 6379
redis_db: <DEVELOPMENT_REDIS_DB>
state_db: state.db
session_domain: <SESSION_DOMAIN>
session_expire: 259200
session_secret: <GENERATED_SESSION_SECRET>
use_ssl: false
limit_default: 1000
limit_max: 1000000
```

***IMPORTANT***
Every development instance requires using a different Redis DB number,
otherwise results will be copied to a different instance. The number
used needs to match with what is set up for `task-queue/result-uploader`

The `session_secret` is just AN EXAMPLE and should not be copied. (For
more read https://sinatrarb.com/intro.html#session-secret-security)
As explained there, you can set your session secret with:

`ruby -e "require 'securerandom'; puts SecureRandom.hex(64)"`

Once all the files are in place, you can start up the active processes
for development.

```bash
export REDIS_HOST=<REDIS_HOST>
# Use <PRODUCTION_REDIS_DB> for production; use a different DB number for testing
export REDIS_DB=<DEVELOPMENT_REDIS_DB>

bundle install
# Results dir has to match with what result-uploader is transferring to.
# For results to show up in the web UI, the results dir must be
# ./public/results/ (or symlinked).
export RESULTS=/opt/fantail/web-app/public/results
# result-handler requires write access to state.db
bundle exec bin/result-handler --host $REDIS_HOST --db $REDIS_DB --public-dir $RESULTS --state-db state.db -v &
# This will run on the Sinatra default, http://localhost:4567
bundle exec main.rb
```
