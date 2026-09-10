#!/usr/bin/env ruby

#############################################################################
## A web interface to Ark's FANTAIL service.
##
## --------------------------------------------------------------------------
## Copyright (C) 2012-2013 The Regents of the University of California.
##
## This program is free software: you can redistribute it and/or modify
## it under the terms of the GNU General Public License as published by
## the Free Software Foundation, either version 2 of the License, or
## (at your option) any later version.
##
## This program is distributed in the hope that it will be useful,
## but WITHOUT ANY WARRANTY; without even the implied warranty of
## MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
## GNU General Public License for more details.
##
## You should have received a copy of the GNU General Public License
## along with this program.  If not, see <http://www.gnu.org/licenses/>.
##
#############################################################################

$: << File.dirname($0)

require 'rubygems'
require 'ipaddr'
require 'ostruct'
require 'optparse'
require 'fileutils'
require 'securerandom'
require 'yaml'
require 'json'
require 'socket'
require 'stringio'
require 'uri'

require 'amalgalite'
require 'bcrypt'
require 'redis'
require 'sinatra'
require 'sinatra/flash'

$verbose = false

#============================================================================

$options = OpenStruct.new
$options.vp_metadata = "vp-metadata.json"
$options.cctlds = "cctlds.json"
$options.result_path = "."
$options.redis_host = "127.0.0.1"
$options.redis_port = 6379
$options.redis_db = 1
$options.state_db = "state.db"
$options.use_ssl = false
$options.session_domain = "<SESSION_DOMAIN>"
$options.session_expire = 3600 * 36 # secs
$options.limit_default = 1_000  # default result limit for FANTAIL queries
$options.limit_max = 1_000_000  # max result limit
$options.config_yaml = "config.yaml"

unless File.exists? $options.config_yaml
  $stderr.printf "ERROR: missing config file '%s'\n", $options.config_yaml
  exit 1
end

config = YAML.load_file $options.config_yaml
config.each do |key, value|
  $options.send(key + "=", value)
end

#----------------------------------------------------------------------------

class VPMetadata

  MIN_CHECK_INTERVAL = 60 # secs

  def initialize(metadata_path, cctlds_path)
    @last_checked_time = nil

    @metadata_path = metadata_path
    @metadata = []
    @metadata_mtime = nil

    @vp_by_continent = {}
    @vp_by_country = {}
    @vp_by_orgtype = {}

    @country_to_continent = {}
    JSON.load_file(cctlds_path).each do |mapping|
      country = mapping["code"].downcase()
      continent = mapping["continent_code"].downcase()
      @country_to_continent[country] = continent
    end

    update()
  end

  def vp_count
    @metadata.size
  end

  def match_all(by_continent, by_country, by_orgtype)
    terms = []

    unless by_continent.empty?
      terms << match(by_continent, @vp_by_continent)
    end

    unless by_country.empty?
      terms << match(by_country, @vp_by_country)
    end

    unless by_orgtype.empty?
      terms << match(by_orgtype, @vp_by_orgtype)
    end

    return nil if terms.empty?

    term = terms.pop()
    return term if terms.empty?

    return term.intersection *terms
  end

  def match(criteria, metadata)
    matches = []
    criteria.each do |value|
      matches.concat(metadata[value] || [])
    end
    matches
  end

  def breakdown_all
    vps = @metadata.map { |d| d["vp"] }
    breakdown_match vps, @vp_by_continent.keys.sort, @vp_by_country.keys.sort,
                    @vp_by_orgtype.keys.sort
  end

  def breakdown_match(source, by_continent, by_country, by_orgtype)
    retval = {}

    unless by_continent.empty?
      retval.merge!(breakdown_match_by(source, by_continent, @vp_by_continent))
    end

    unless by_country.empty?
      retval.merge!(breakdown_match_by(source, by_country, @vp_by_country))
    end

    unless by_orgtype.empty?
      retval.merge!(breakdown_match_by(source, by_orgtype, @vp_by_orgtype))
    end

    retval
  end

  def breakdown_match_by(source, criteria, metadata)
    counts = {}
    criteria.each do |value|
      counts[value] = source.intersection(metadata[value]).size
    end
    counts
  end

  def update
    now = Time.now
    return if @last_checked_time &&
              now < @last_checked_time + MIN_CHECK_INTERVAL
    @last_checked_time = now

    metadata, mtime = load @metadata_path, @metadata_mtime
    if metadata
      metadata.each do |data|
        country = data["vp"][-2..]
        continent = @country_to_continent[country]
        data["country"] = country
        data["continent"] = continent
      end

      @metadata = metadata
      @metadata_mtime = mtime

      @vp_by_continent = breakdown_by "continent", metadata
      @vp_by_country = breakdown_by "country", metadata
      @vp_by_orgtype = breakdown_by "orgtype", metadata
    end
  end

  def breakdown_by(criteria, metadata)
    retval = Hash.new { |h,k| h[k] = [] }
    metadata.each do |data|
      retval[data[criteria]] << data["vp"]
    end
    retval
  end

  def load(path, last_mtime)
    begin
      mtime = File.stat(path).mtime
      if last_mtime == nil || last_mtime < mtime
        data = JSON.load(File.read(path))
        return data, mtime
      end

    rescue Errno::ENOENT
      $stderr.printf "WARNING: missing '%s'\n", path

    rescue JSON::ParserError
      $stderr.printf "ERROR: malformed JSON file '%s'\n", path
    end

    return nil
  end

end

$vp_metadata = VPMetadata.new $options.vp_metadata, $options.cctlds

#----------------------------------------------------------------------------

$redis = Redis.new host: $options.redis_host, port: $options.redis_port,
                   db: $options.redis_db

$db = Amalgalite::Database.new $options.state_db, "r+"
$db.define_busy_handler do |n| true end   # always retry on busy

#============================================================================

enable :sessions
set :session_name, "fantail.session"
set :session_secure, true if $options.use_ssl
set :session_domain, $options.session_domain
set :session_expire, $options.session_expire  # secs
set :session_secret, $options.session_secret
set :session_httponly, true
# set :bind, '0.0.0.0'

enable :lock  # use locks when handling requests in non-multithread-safe app

helpers Rack::Utils
helpers do

  def authenticated?
    session.has_key?(:user_id) && session.has_key?(:name) &&
      session.has_key?(:features) 
  end

  def authenticate!
    unless authenticated?
      session[:calling_path] = request.fullpath
      redirect '/login'
    end
  end

  def logout!
    session.delete :user_id
    session.delete :name
    session.delete :features
  end

end


#============================================================================
# FANTAIL web app
#============================================================================

get '/' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  return erb(:main)
end

get '/about' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  return erb(:about)
end


#...........................................................................

get '/list-completed/queries' do
  authenticate!
  @user_id = session[:user_id]
  @username = session[:name]

  @rows = $db.execute(
     "SELECT type, q.result_id, q.timestamp as start_ts, form_vars,
             definition, c.timestamp as end_ts, status
      FROM Queries q JOIN Completed c
           ON q.result_id=c.result_id
      WHERE q.user_id=?
      ORDER BY q.timestamp DESC", @user_id)
  unless @rows
    halt "Database access error."
  end

  return erb(:list_queries)
end


#...........................................................................

get '/list-unfinished/queries' do
  authenticate!
  @user_id = session[:user_id]
  @username = session[:name]

  @rows = $db.execute(
     "SELECT type, q.result_id, q.timestamp as start_ts, form_vars,
             definition, u.timestamp as status_ts, status
      FROM Queries q JOIN Unfinished u
           ON q.result_id=u.result_id
      WHERE q.user_id=?
      ORDER BY q.timestamp DESC", @user_id)
  unless @rows
    halt "Database access error."
  end

  return erb(:list_unfinished_queries)
end


#...........................................................................

get '/view-query' do
  @username = session[:name] if authenticated?

  result_id = params[:result_id] || ""
  if result_id.empty?
    flash.now[:fatal] = "Missing result_id parameter.  Please check your URL for completeness."
    return erb(:view_query_error)
  end

  @task = $db.first_row_from "SELECT * FROM Queries
                              WHERE result_id=? ", result_id
  if @task.empty?
    flash.now[:fatal] = "Unknown result_id value.  Please check your URL for correctness."
    return erb(:view_query_error)
  end

  @definition = YAML.unsafe_load @task[:definition]
  @base_route = @definition.has_key?("recipe") ? \
                "/execute-recipe" : "/query-trace"

  @completed = $db.first_row_from "SELECT * FROM Completed
                                   WHERE result_id=? ", result_id
  if @completed.empty?
    return erb(:waiting_for_query_results)

  elsif @completed[:status] =~ /^error:(.+)$/
    flash.now[:fatal] = "query error: " + escape_html($1)
    return erb(:view_query_error)

  else # success
    case @task[:type]
    when "trace"
      @traces = []
      path = sprintf "%s/%s.out", $options.result_path, result_id
      IO.foreach(path) do |line|
        begin
          @traces << JSON.load(line)
        rescue
          halt_error 404, "INTERNAL ERROR: malformed JSON file"
        end
      end

      return erb(:display_trace_query_results)

    when "spark"
      return erb(:display_spark_query_results)

    else
      flash.now[:fatal] = "INTERNAL ERROR: unsupported task type '" +
                          escape_html(@task[:type].inspect) +
                          "' in /view-query"
      return erb(:view_query_error)
    end
  end
end


#---------------------------------------------------------------------------

get '/query-trace' do
  authenticate!
  @username = session[:name]

  return erb(:query_trace)
end


get '/execute-recipe' do
  authenticate!
  @username = session[:name]

  return erb(:execute_recipe)
end


#...........................................................................

post '/query-trace' do
  authenticate!
  @user_id = session[:user_id]
  @username = session[:name]

  # Note: 'form_vars' may be obsolete in newer rack.
  form_vars = env['rack.request.form_vars'] || env['rack.request.query_string']
  definition = validate_query_trace()
  redirect "/query-trace?" + form_vars unless definition

  result_id = SecureRandom.hex 16 # 16 bytes => 128 bits
  qtype = (definition["transform"] ? "spark" : "trace")

  now = Time.now.to_i
  $db.transaction do
    $db.execute "INSERT INTO Unfinished
                 VALUES(?, ?, 'init')",
                result_id, now

    $db.execute "INSERT INTO Queries
                 VALUES(NULL, ?, ?, ?, ?, ?, ?)", qtype,
                @user_id, result_id, now, form_vars, YAML.dump(definition)
  end

  task = {}
  task["user_id"] = "w" + @user_id.to_s # hack to distinguish from api IDs
  task["username"] = @username
  task["submitter"] = "web"
  task["result_id"] = result_id

  # A bit ugly, but modify 'definition' in place to become the task step
  # structure wanted by the backend task queue.
  definition["step"] = "query"
  task["steps"] = [definition]

  # Unconditionally apply all annotations for interactive users to give them
  # a rich display of results.  Annotations aren't useful for transforms with
  # text output, but we just apply them anyway--maybe reconsider if too costly.
  definition.delete "annotate"
  task["steps"] << {"step" => "annotate",
                    "data" => ["aliases", "ases", "hostnames", "ixps"]}

  transform = definition.delete "transform"
  if transform
    if transform == "router-graph"
      # router-graph postprocesses the output of ip-links in JSON format
      task["steps"] << {"step" => "ip-links", "format" => "json"}
      task["steps"] << {"step" => "router-graph", "format" => "json"}
    else
      task["steps"] << {"step" => transform}
    end
  end

  $redis.rpush "task_inbox", JSON.dump(task)
  redirect "/view-query?result_id=" + result_id
end

def validate_query_trace
  target = (params[:target] || "").strip
  target.gsub! /\s*,\s*/, ","
  if target.empty?
    flash[:fatal] = "Please provide a query Target Address/Prefix."
    return nil
  else
    error = validate_query_target target
    if error
      flash[:fatal] = "Invalid first target: " + error
      return nil
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  start_date = (params[:start_date] || "").strip
  if !start_date.empty? && !validate_query_date(start_date)
    flash[:fatal] = "Malformed query start date."
    return nil
  end

  end_date = (params[:end_date] || "").strip
  if !end_date.empty? && !validate_query_date(end_date)
    flash[:fatal] = "Malformed query end date."
    return nil
  end

  if !start_date.empty? && !end_date.empty? && start_date >= end_date
    flash[:fatal] = "Start date must be earlier than end date."
    return nil
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  method = params[:method] || ""
  if method.empty?
    flash[:fatal] = "Missing query method."
    return nil
  else
    unless method == "dest" || method == "addr" || method == "neigh"
      flash[:fatal] = "Invalid query method."
      return nil
    end
  end

  if method == "neigh"
    target2 = (params[:target2] || "").strip
    target2.gsub! /\s*,\s*/, ","
    if target2.empty?
      flash[:fatal] = "Please provide a second target for a 'neigh' query."
      return nil
    else
      error = validate_query_target target2
      if error
        flash[:fatal] = "Invalid second target: " + error
        return nil
      end
    end
  else
    target2 = ""
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  limit = params[:limit] || ""
  if limit.empty?
    flash[:fatal] = "Missing limit value."
    return nil
  else
    unless limit =~ /^[0-9]{1,3}$/
      flash[:fatal] = "Invalid limit value."
      return nil
    end
  end

  limit = limit.to_i
  unless limit >= 1 && limit <= 500
    flash[:fatal] = "Invalid limit value."
    return nil
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  more_spec = {}
  [:pathlen_ge, :pathlen_le, :destrtt_ge, :destrtt_le].each do |key|
    value = params[key] || ""
    next if value.empty?

    unless value =~ /^[0-9]+$/
      flash[:fatal] = sprintf("Invalid %s value.", key)
      return nil
    end

    more_spec[key.to_s] = value.to_i
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  value = params[:status] || ""
  unless value.empty?
    unless ["COMPLETED", "LOOP", "GAPLIMIT", "UNREACH"].include? value
      flash[:fatal] = "Invalid status value."
      return nil
    end

    more_spec["status"] = value
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  transform = params[:transform] || ""
  unless transform.empty?
    unless ["hop-addrs", "ip-links", "ip-paths", "ip-rtts",
            "peering-links", "router-graph"].include? transform
      flash[:fatal] = "Invalid transform value."
      return nil
    end

    more_spec["transform"] = transform
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  $vp_metadata.update()

  by_continent = params[:continent] || []
  unless by_continent.instance_of? Array
    flash[:fatal] = "Invalid continent value."
    return nil
  end

  by_country = params[:country] || []
  unless by_country.instance_of? Array
    flash[:fatal] = "Invalid country value."
    return nil
  end

  by_orgtype = params[:orgtype] || []
  unless by_orgtype.instance_of? Array
    flash[:fatal] = "Invalid orgtype value."
    return nil
  end

  if by_continent.empty? && by_country.empty? && by_orgtype.empty?
    source = []
  else
    source = $vp_metadata.match_all by_continent, by_country, by_orgtype
    unless source
      flash[:fatal] = "Invalid continent, country, or orgtype value."
      return nil
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  definition = { "target" => target, "target2" => target2,
                 "start_date" => start_date, "end_date" => end_date,
                 "method" => method, "limit" => limit,
                 "source" => source }
  definition.merge!(more_spec)
  return definition
end


post '/execute-recipe' do
  authenticate!
  @user_id = session[:user_id]
  @username = session[:name]

  # Note: 'form_vars' may be obsolete in newer rack.
  form_vars = env['rack.request.form_vars'] || env['rack.request.query_string']
  definition = validate_execute_recipe()
  redirect "/execute-recipe?" + form_vars unless definition

  result_id = SecureRandom.hex 16 # 16 bytes => 128 bits
  qtype = "spark"

  now = Time.now.to_i
  $db.transaction do
    $db.execute "INSERT INTO Unfinished
                 VALUES(?, ?, 'init')",
                result_id, now

    $db.execute "INSERT INTO Queries
                 VALUES(NULL, ?, ?, ?, ?, ?, ?)", qtype,
                @user_id, result_id, now, form_vars, YAML.dump(definition)
  end

  task = {}
  task["user_id"] = "w" + @user_id.to_s # hack to distinguish from api IDs
  task["username"] = @username
  task["submitter"] = "web"
  task["result_id"] = result_id

  # A bit ugly, but modify 'definition' in place to become the task step
  # structure wanted by the backend task queue.
  definition["step"] = "query"
  task["steps"] = [definition]

  # Unconditionally apply all annotations to keep things simple for user.
  task["steps"] << {"step" => "annotate",
                    "data" => ["aliases", "ases", "hostnames", "ixps"]}

  target_asnum = definition["recipe"]["target_asnum"]
  transform = definition["recipe"]["name"]
  if transform == "router-graph"
    # router-graph postprocesses the output of ip-links in JSON format
    task["steps"] << {"step" => "ip-links", "format" => "json",
                      "filter" => target_asnum}
    task["steps"] << {"step" => "router-graph", "format" => "json"}
  else
    task["steps"] << {"step" => transform, "filter" => target_asnum}
  end

  $redis.rpush "task_inbox", JSON.dump(task)
  redirect "/view-query?result_id=" + result_id
end

def validate_execute_recipe
  name = (params[:name] || "").strip
  if name.empty?
    flash[:fatal] = "Missing recipe name."
    return nil
  else
    unless ["peering-links", "router-graph"].include? name
      flash[:fatal] = "Invalid receipe name."
      return nil
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  target = (params[:target] || "").strip
  if target.empty?
    flash[:fatal] = "Please provide a query target."
    return nil
  else
    if target =~ /^as([0-9]+(?:\.[0-9]+)?)$/
      target_asnum = $1
    else
      flash[:fatal] = "Invalid target."
      return nil
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  start_date = (params[:start_date] || "").strip
  if !start_date.empty? && !validate_query_date(start_date)
    flash[:fatal] = "Malformed query start date."
    return nil
  end

  end_date = (params[:end_date] || "").strip
  if !end_date.empty? && !validate_query_date(end_date)
    flash[:fatal] = "Malformed query end date."
    return nil
  end

  if !start_date.empty? && !end_date.empty? && start_date >= end_date
    flash[:fatal] = "Start date must be earlier than end date."
    return nil
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  $vp_metadata.update()

  by_continent = params[:continent] || []
  unless by_continent.instance_of? Array
    flash[:fatal] = "Invalid continent value."
    return nil
  end

  by_country = params[:country] || []
  unless by_country.instance_of? Array
    flash[:fatal] = "Invalid country value."
    return nil
  end

  by_orgtype = params[:orgtype] || []
  unless by_orgtype.instance_of? Array
    flash[:fatal] = "Invalid orgtype value."
    return nil
  end

  if by_continent.empty? && by_country.empty? && by_orgtype.empty?
    source = []
  else
    source = $vp_metadata.match_all by_continent, by_country, by_orgtype
    unless source
      flash[:fatal] = "Invalid continent, country, or orgtype value."
      return nil
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  definition = { "target" => target, "target2" => "",
                 "start_date" => start_date, "end_date" => end_date,
                 "method" => "addr", "limit" => $options.limit_max,
                 "source" => source,
                 "recipe" => { "name" => name, "target_asnum" => target_asnum,
                               "options" => options } }
  return definition
end


#---------------------------------------------------------------------------

# Example: 192.0.2.1,10.0.0.0/8,as1234
# {target} should be strip()'d before calling this function.
#
# NOTE: This returns nil on success and an error message (string) on failure.
def validate_query_target(target_list)
  return "Must not contain any whitespace" if target_list =~ /\s/

  target_list.split(",").each do |target|
    addr = IPAddr.new target rescue nil  # raises ArgumentError
    if addr
      return "IPv6 target not supported" if addr.ipv6?
      return nil
    else
      case target
      when /^as([0-9]+(?:\.[0-9]+)?)$/
        return nil

      else
        return "Malformed target value: " + escape_html(target)
      end
    end
  end
end


# XXX: This doesn't check for a valid calendar date (some months only have
#      30 days), which means input dates may be interpreted slightly
#      differently (e.g., xxxx-06-31 becomes xxxx-07-01).
def validate_query_date(date)
  md = date.match(/^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/)
  if md
    if md[2]
      month = md[2].to_i
      return false unless month >= 1 and month <= 12
      if md[3]
        day = md[3].to_i
        return false unless day >= 1 and day <= 31
      end
    end
    return true
  end
  return false
end


def validate_timestamp(timestamp)
  return timestamp.match(/^\d{9,19}$/)  # handle 32 to 63 bits
end


#============================================================================
# FANTAIL API
#============================================================================

get '/api/status' do
  @user_id = api_authenticate params[:key], "FANTAIL_Accounts"

  result_id = params[:id]
  unless result_id
    halt_error 400, "missing id parameter"
  end

  @task = $db.first_row_from "SELECT * FROM FANTAIL_Tasks
                              WHERE id=? AND user_id=?", result_id, @user_id
  if @task.empty?
    halt_error 404, "no such result"
  end

  data = { 'id' => result_id, 'created' => @task[:created],
           'task_spec' => @task[:task_spec], 'status' => @task[:status] }

  case @task[:status]
  when "queued"  # XXX return position in queue?
    # nothing to do

  when "inprogress"
    data['updated'] = @task[:updated]

  when "finished"
    data['ended'] = @task[:updated]

  when "error"
    data['message'] = @task[:details]

  else
    halt_error 500, "INTERNAL ERROR: unknown FANTAIL_Tasks#status value"
  end

  halt_success 200, data
end


get '/api/get' do
  @user_id = api_authenticate params[:key], "FANTAIL_Accounts"

  result_id = params[:id]
  unless result_id
    halt_error 400, "missing id parameter"
  end

  @task = $db.first_row_from "SELECT * FROM FANTAIL_Tasks
                              WHERE id=? AND user_id=?", result_id, @user_id
  if @task.empty?
    halt_error 404, "no such result"
  end

  unless @task[:status] == "finished"
    halt 204, {'Content-Type' => 'text/plain'}, ""
  end

  result_path = @task[:details]
  filename = "fantail-#{result_id}.out"
  send_file result_path, :type => 'text/plain', :disposition => 'attachment',
            :filename => filename
end


#---------------------------------------------------------------------------

get '/api/select-vp' do
  @user_id = api_authenticate params[:key], "FANTAIL_Accounts"

  $vp_metadata.update()

  by_continent = params[:continent] || []
  unless by_continent.instance_of? Array
    halt_error 400, "invalid 'continent' parameter"
  end

  by_country = params[:country] || []
  unless by_country.instance_of? Array
    halt_error 400, "invalid 'country' parameter"
  end

  by_orgtype = params[:orgtype] || []
  unless by_orgtype.instance_of? Array
    halt_error 400, "invalid 'orgtype' parameter"
  end

  if by_continent.empty? && by_country.empty? && by_orgtype.empty?
    vp_count = $vp_metadata.vp_count
    breakdown = $vp_metadata.breakdown_all()
  else
    source = $vp_metadata.match_all by_continent, by_country, by_orgtype
    unless source
      halt_error 400, "invalid 'continent', 'country', or 'orgtype' parameter"
    end
    vp_count = source.size

    breakdown = $vp_metadata.breakdown_match source, by_continent, by_country,
                                             by_orgtype
  end

  data = { "vp_count" => vp_count, "matches" => breakdown }
  halt_success 200, data
end


#---------------------------------------------------------------------------

post '/api/query' do
  @user_id = api_authenticate params[:key], "FANTAIL_Accounts"

  definition = validate_fantail_api_query_or_fail()

  now = Time.now
  $db.execute "INSERT INTO FANTAIL_Tasks
               VALUES(NULL, ?, ?, ?, ?, 'inprogress', NULL)",
               @user_id, now.to_i, now.to_i, JSON.dump(definition)

  result_id = $db.last_insert_rowid.to_s
  username = @user_id.to_s

  task = {}
  task["user_id"] = "a" + @user_id.to_s # hack to distinguish from web IDs
  task["username"] = username
  task["submitter"] = "api"
  task["result_id"] = result_id

  # A bit ugly, but modify 'definition' in place to become the task step
  # structure wanted by the backend task queue.
  definition["step"] = "query"
  task["steps"] = [definition]

  annotate_data = (definition.delete("annotate") || "").split(",")

  transform = definition.delete "transform"
  if transform
    # These transforms need particular annotations to function.
    if transform == "peering-links"
      annotate_data << "ases"
    elsif transform == "router-graph"
      annotate_data << "aliases"
    end
  end

  unless annotate_data.empty?
    task["steps"] << {"step" => "annotate", "data" => annotate_data.uniq}
  end

  if transform
    if transform == "router-graph"
      # router-graph postprocesses the output of ip-links in JSON format
      task["steps"] << {"step" => "ip-links", "format" => "json"}
      task["steps"] << {"step" => "router-graph", "format" => "json"}
    else
      task["steps"] << {"step" => transform}
    end
  end

  $redis.rpush "task_inbox", JSON.dump(task)
  halt_success 200, 'result_id' => result_id
end


def validate_fantail_api_query_or_fail()
  target = (params[:target] || "").strip
  target.gsub! /\s*,\s*/, ","
  if target.empty?
    halt_error 400, "missing 'target' parameter"
  else
    error = validate_query_target target
    if error
      halt_error 400, "malformed 'target' parameter: " + error
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  start_date = (params[:start_date] || "").strip
  if !start_date.empty? && !validate_query_date(start_date) \
     && !validate_timestamp(start_date)
    halt_error 400, "malformed 'start_date' parameter"
  end

  end_date = (params[:end_date] || "").strip
  if !end_date.empty? && !validate_query_date(end_date) \
     && !validate_timestamp(end_date)
    halt_error 400, "malformed 'end_date' parameter"
  end

  # XXX -- comparison no longer works with support for timestamps;
  #        let 'fantail' script do the validation on the server
  #if !start_date.empty? && !end_date.empty? && start_date >= end_date
  #  halt_error 400, "'start_date' must be earlier than 'end_date'"
  #end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  method = params[:method] || ""
  if method.empty?
    halt_error 400, "missing 'method' parameter"
  else
    unless method == "dest" || method == "addr" || method == "neigh"
      halt_error 400, "invalid 'method' parameter"
    end
  end

  if method == "neigh"
    target2 = (params[:target2] || "").strip
    target2.gsub! /\s*,\s*/, ","
    if target2.empty?
      halt_error 400, "missing 'target2' parameter for 'neigh' query"
    else
      error = validate_query_target target2
      if error
        halt_error 400, "malformed 'target2' parameter: " + error
      end
    end
  else
    target2 = ""
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  limit = params[:limit] || ""
  if limit.empty?
    limit = $options.limit_default
  else
    unless limit =~ /^[0-9]+$/
      halt_error 400, "invalid 'limit' parameter"
    end
  end

  limit = limit.to_i
  limit = $options.limit_max if limit == 0 || limit > $options.limit_max

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  more_spec = {}
  [:pathlen_ge, :pathlen_le, :destrtt_ge, :destrtt_le].each do |key|
    value = params[key] || ""
    next if value.empty?

    unless value =~ /^[0-9]+$/
      halt_error 400, sprintf("invalid '%s' parameter", key)
    end

    more_spec[key.to_s] = value.to_i
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  value = params[:status] || ""
  unless value.empty?
    unless ["COMPLETED", "LOOP", "GAPLIMIT", "UNREACH"].include? value
      halt_error 400, "invalid 'status' parameter"
    end

    more_spec["status"] = value
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  transform = params[:transform] || ""
  unless transform.empty?
    unless ["hop-addrs", "ip-links", "ip-paths", "ip-rtts",
            "peering-links", "router-graph"].include? transform
      halt_error 400, "invalid 'transform' parameter"
    end

    more_spec["transform"] = transform
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  annotate = params[:annotate] || ""
  unless annotate.empty?
    annotate.split(",").each do |value|
      unless ["aliases", "ases", "hostnames", "ixps"].include? value
        halt_error 400, "invalid 'annotate' parameter"
      end
    end

    more_spec["annotate"] = annotate
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  $vp_metadata.update()

  by_continent = params[:continent] || []
  unless by_continent.instance_of? Array
    halt_error 400, "invalid 'continent' parameter"
  end

  by_country = params[:country] || []
  unless by_country.instance_of? Array
    halt_error 400, "invalid 'country' parameter"
  end

  by_orgtype = params[:orgtype] || []
  unless by_orgtype.instance_of? Array
    halt_error 400, "invalid 'orgtype' parameter"
  end

  if by_continent.empty? && by_country.empty? && by_orgtype.empty?
    source = []
  else
    source = $vp_metadata.match_all by_continent, by_country, by_orgtype
    unless source
      halt_error 400, "invalid 'continent', 'country', or 'orgtype' parameter"
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  definition = { "target" => target, "target2" => target2,
                 "start_date" => start_date, "end_date" => end_date,
                 "method" => method, "limit" => limit,
                 "source" => source }
  definition.merge!(more_spec)
  return definition
end


#---------------------------------------------------------------------------

post '/api/recipe' do
  @user_id = api_authenticate params[:key], "FANTAIL_Accounts"

  definition = validate_fantail_api_recipe_or_fail()

  now = Time.now
  $db.execute "INSERT INTO FANTAIL_Tasks
               VALUES(NULL, ?, ?, ?, ?, 'inprogress', NULL)",
               @user_id, now.to_i, now.to_i, JSON.dump(definition)

  result_id = $db.last_insert_rowid.to_s
  username = @user_id.to_s

  task = {}
  task["user_id"] = "a" + @user_id.to_s # hack to distinguish from web IDs
  task["username"] = username
  task["submitter"] = "api"
  task["result_id"] = result_id

  # A bit ugly, but modify 'definition' in place to become the task step
  # structure wanted by the backend task queue.
  definition["step"] = "query"
  task["steps"] = [definition]

  # Unconditionally apply all annotations to keep things simple for user.
  task["steps"] << {"step" => "annotate",
                    "data" => ["aliases", "ases", "hostnames", "ixps"]}

  target_asnum = definition["recipe"]["target_asnum"]
  transform = definition["recipe"]["name"]
  if transform == "router-graph"
    # router-graph postprocesses the output of ip-links in JSON format
    task["steps"] << {"step" => "ip-links", "format" => "json",
                      "filter" => target_asnum}
    task["steps"] << {"step" => "router-graph", "format" => "json"}
  else
    task["steps"] << {"step" => transform, "filter" => target_asnum}
  end

  $redis.rpush "task_inbox", JSON.dump(task)
  halt_success 200, 'result_id' => result_id
end


def validate_fantail_api_recipe_or_fail()
  name = (params[:name] || "").strip
  if name.empty?
    halt_error 400, "missing receipe 'name' parameter"
  else
    unless ["peering-links", "router-graph"].include? name
      halt_error 400, "invalid receipe 'name' parameter"
    end
  end

  options = {}
  params.each do |k, v|
    if k =~ /^opt_(.+)$/
      options[$1] = v
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  target = (params[:target] || "").strip
  if target.empty?
    halt_error 400, "missing 'target' parameter"
  else
    if target =~ /^as([0-9]+(?:\.[0-9]+)?)$/
      target_asnum = $1
    else
      halt_error 400, "malformed 'target' parameter"
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  start_date = (params[:start_date] || "").strip
  if !start_date.empty? && !validate_query_date(start_date) \
     && !validate_timestamp(start_date)
    halt_error 400, "malformed 'start_date' parameter"
  end

  end_date = (params[:end_date] || "").strip
  if !end_date.empty? && !validate_query_date(end_date) \
     && !validate_timestamp(end_date)
    halt_error 400, "malformed 'end_date' parameter"
  end

  # XXX -- comparison no longer works with support for timestamps;
  #        let 'fantail' script do the validation on the server
  #if !start_date.empty? && !end_date.empty? && start_date >= end_date
  #  halt_error 400, "'start_date' must be earlier than 'end_date'"
  #end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  $vp_metadata.update()

  by_continent = params[:continent] || []
  unless by_continent.instance_of? Array
    halt_error 400, "invalid 'continent' parameter"
  end

  by_country = params[:country] || []
  unless by_country.instance_of? Array
    halt_error 400, "invalid 'country' parameter"
  end

  by_orgtype = params[:orgtype] || []
  unless by_orgtype.instance_of? Array
    halt_error 400, "invalid 'orgtype' parameter"
  end

  if by_continent.empty? && by_country.empty? && by_orgtype.empty?
    source = []
  else
    source = $vp_metadata.match_all by_continent, by_country, by_orgtype
    unless source
      halt_error 400, "invalid 'continent', 'country', or 'orgtype' parameter"
    end
  end

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  definition = { "target" => target, "target2" => "",
                 "start_date" => start_date, "end_date" => end_date,
                 "method" => "addr", "limit" => $options.limit_max,
                 "source" => source,
                 "recipe" => { "name" => name, "target_asnum" => target_asnum,
                               "options" => options } }
  return definition
end


#============================================================================
# Helpers
#============================================================================

# HTTP status 401 == "Unauthorized" (authentication required but missing/failed)
def api_authenticate(param_key, table)
  remote_addr = env['REMOTE_ADDR']
#  unless remote_addr == '127.0.0.1' ||      # local dev run
#         remote_addr =~ /^<TRUSTED_NETWORK_CIDR>$/  # trusted network
#    halt 401
#  end

  api_key = (param_key || "").strip
  halt 401 if api_key.empty?

  account = $db.first_row_from "SELECT id FROM #{table}
                                 WHERE key=?", api_key
  halt 401 if account.empty?

  return account[:id]
end


JSON_CONTENT_TYPE = {'Content-Type' => 'application/json'}

def halt_error(status_code, message)
  result_json = JSON.dump({'result' => 'error', 'message' => message})
  halt status_code, JSON_CONTENT_TYPE, result_json
end


def halt_success(status_code, data)
  result = {'result' => 'success'}.merge!(data)
  result_json = JSON.dump(result)
  halt status_code, JSON_CONTENT_TYPE, result_json
end


#============================================================================
# Session Management
#============================================================================

get '/login' do
  if authenticated?
    redirect '/'
  else
    remote_addr = env['REMOTE_ADDR']
    @trusted_host = (remote_addr =~ /^<TRUSTED_NETWORK_CIDR>$/ ? remote_addr : nil)
    return erb(:login)
  end
end

post '/login' do
  if params[:name] && params[:password]
    values = $db.first_row_from "SELECT id,password,features FROM Accounts
                                 WHERE username=? ", params[:name]
    unless values.empty?
      user_id, password, features = values
      features = features.split ","
      if BCrypt::Password.new(password) == params[:password]
        login_user user_id, params[:name], features
      end
    end
  end

  flash[:fatal] = "Invalid username or password."
  redirect '/login'
end

post '/login-shared' do
  remote_addr = env['REMOTE_ADDR']
  @trusted_host = (remote_addr =~ /^<TRUSTED_NETWORK_CIDR>$/ ? remote_addr : nil)
  if @trusted_host
    values = $db.first_row_from "SELECT id,features FROM Accounts
                                 WHERE username='<PUBLIC_SHARED_ACCOUNT>' "
    if values.empty?
      flash[:fatal] = "INTERNAL ERROR: shared network login account missing."
      redirect '/login'
    end

    user_id, features = values
    login_user user_id, "<PUBLIC_SHARED_ACCOUNT>", features.split(",")
  else
    flash[:fatal] = "You are not on the trusted network and cannot log in with the shared account."
    redirect '/login'
  end
end

get '/logout' do
  logout!
  redirect '/'
end


def login_user(user_id, username, features)
  $db.execute "INSERT OR REPLACE INTO AccountActivity
               VALUES(?, ?)", user_id, Time.now.to_i

  session[:user_id] = user_id
  session[:name] = username
  session[:features] = features

  path = session.fetch :calling_path, '/'
  session.delete :calling_path
  redirect path
end


#============================================================================
# Account Management
#============================================================================

CONFIRMATION_URL_LIFETIME = 3 * 86400 # seconds

get '/confirm' do
  request_id = params[:request_id] || ""
  if request_id.empty?
    @error_message = "Missing request_id parameter.  Please check your URL for completeness."
    return erb(:confirm_request_error)
  end

  sleep 1  # XXX Limit query rate from user to prevent abuse.  Useful?
  account_request = $db.first_row_from "SELECT * FROM AccountRequests
                                        WHERE request_id=? ", request_id
  if account_request.empty?
    @error_message = "Unknown request_id value.  Please check your URL for correctness."
    return erb(:confirm_request_error)
  end

  if account_request[:status] == "activated"
    completion_date = Time.at(account_request[:timestamp]).gmtime.to_s
    client_address = account_request[:ip_address]
    @error_message = "This account was activated earlier on #{completion_date} from IP address #{client_address}.  You cannot visit this URL more than once.  Please contact <SUPPORT_ORG> immediately if this was your first attempt at visiting this URL.  If you accidentally visited this URL more than once, then you can safely ignore this message."
    return erb(:confirm_request_error)
  end

  now = Time.now.to_i
  if now - account_request[:timestamp] > CONFIRMATION_URL_LIFETIME
    deadline = Time.at(account_request[:timestamp] + CONFIRMATION_URL_LIFETIME).
                 gmtime.to_s
    @error_message = "This account cannot be activated because this confirmation URL has expired (deadline was #{deadline}.  Please contact <SUPPORT_ORG> to obtain another account confirmation URL."
    return erb(:confirm_request_error)
  end

  begin
    @password = `pwgen -c -n -N 1`
    raise unless $?.exited? && $?.success?

    @password.chomp!
    @password_hash = BCrypt::Password.create @password

  rescue
    @error_message = "INTERNAL ERROR: couldn't generate password.  Please contact <SUPPORT_ORG>."
    return erb(:confirm_request_error)
  end

  remote_addr = env['REMOTE_ADDR']

  $db.transaction do
    $db.execute "UPDATE AccountRequests
                 SET timestamp=?, ip_address=?, status=?
                 WHERE request_id=? ", now, remote_addr, "activated",
                 request_id

    $db.execute "UPDATE Accounts
                 SET password=?
                 WHERE id=? ", @password_hash, account_request[:user_id]
  end

  return erb(:confirm_request)
end


#---------------------------------------------------------------------------

get '/admin' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  unless @features.include?("admin")
    redirect '/'
  end

  return erb(:admin_main)
end


#---------------------------------------------------------------------------

get '/admin/users' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  unless @features.include?("admin")
    redirect '/'
  end

  return erb(:admin_users)
end


#...........................................................................

post '/admin/users' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  unless @features.include?("admin")
    redirect '/'
  end

  # Note: 'form_vars' may be obsolete in newer rack.
  form_vars = env['rack.request.form_vars'] || env['rack.request.query_string']
  @user_spec = validate_admin_users()
  redirect "/admin/users?" + form_vars unless @user_spec
#  return '<p>' + user_spec.inspect + '</p>'

  @now = Time.now.to_i
  @request_id = SecureRandom.hex 16 # 16 bytes => 128 bits
  remote_addr = env['REMOTE_ADDR']

  $db.transaction do
    $db.execute "INSERT INTO Accounts
                 VALUES(NULL, ?, 'pending', ?, ?, ?, ?)",
                 @user_spec["username"], @user_spec["features"],
                 @user_spec["full_name"], @user_spec["organization"],
                 @user_spec["notes"]

    $db.execute "INSERT INTO AccountRequests
                 VALUES(?, ?, ?, ?, 'pending')",
                 @request_id, @now, remote_addr, $db.last_insert_rowid
  end

  return erb(:admin_users_pending)
end


def validate_admin_users
  username = (params[:username] || "").strip
  if username.empty?
    flash[:fatal] = "Please provide a username."
    return nil
  end

  @row = $db.first_row_from "SELECT * FROM Accounts
                             WHERE username=? ", username
  unless @row.empty?
    status = (@row[:password] == "pending" ? "A pending" : "An activated")
    flash[:fatal] = status + " account already exists for this username."
    return nil
  end

  full_name = (params[:full_name] || "").strip
  organization = (params[:organization] || "").strip
  notes = (params[:notes] || "").strip

  # . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .

  selected_features = []
  valid_features = ["admin"]
  (0..2).each do |i|
    param_name = ("feature" + i.to_s).to_sym
    feature = params[param_name] || ""
    next if feature.empty?

    if valid_features.include? feature
      selected_features << feature
    else
      flash[:fatal] = "Invalid feature value."
      return nil
    end
  end

  return { "username" => username, "full_name" => full_name,
           "organization" => organization, "notes" => notes,
           "features" => selected_features.uniq.sort.join(",") }
end


#---------------------------------------------------------------------------

get '/admin/reset' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  unless @features.include?("admin")
    redirect '/'
  end

  return erb(:admin_reset)
end


#...........................................................................

post '/admin/reset' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  unless @features.include?("admin")
    redirect '/'
  end

  # Note: 'form_vars' may be obsolete in newer rack.
  form_vars = env['rack.request.form_vars'] || env['rack.request.query_string']
  @user_spec = validate_admin_reset()
  redirect "/admin/reset?" + form_vars unless @user_spec
#  return '<p>' + user_spec.inspect + '</p>'

  @now = Time.now.to_i
  @request_id = SecureRandom.hex 16 # 16 bytes => 128 bits
  remote_addr = env['REMOTE_ADDR']

  $db.transaction do
    # Note: Be sure to handle old accounts that predate the new account
    #       management scheme; namely, accounts that have SHA1 password
    #       hashes and don't have a record in AccountRequests.

    updated_features = @user_spec["features"].split(",").
                         reject {|x| x == "sha1_pw"}.join(",")

    $db.execute "UPDATE Accounts
                 SET password='pending', features=?
                 WHERE username=? ", updated_features, @user_spec["username"]

    # The straightforward thing to do here is an UPDATE, but do DELETE +
    # INSERT instead since old accounts won't have records in
    # AccountRequests.
#    $db.execute "UPDATE AccountRequests
#                 SET request_id=?, timestamp=?, status='pending'
#                 WHERE user_id=? ", @request_id, @now, @user_spec["user_id"]

    $db.execute "DELETE FROM AccountRequests
                 WHERE user_id=? ", @user_spec["user_id"]

    $db.execute "INSERT INTO AccountRequests
                 VALUES(?, ?, ?, ?, 'pending')",
                 @request_id, @now, remote_addr, @user_spec["user_id"]
  end

  return erb(:admin_reset_pending)
end


def validate_admin_reset
  username = (params[:username] || "").strip
  if username.empty?
    flash[:fatal] = "Please provide a username."
    return nil
  end

  @row = $db.first_row_from "SELECT * FROM Accounts
                             WHERE username=? ", username
  if @row.empty?
    flash[:fatal] = "No account exists for this username."
    return nil
  end

  return { "username" => username, "user_id" => @row[:id],
           "features" => @row[:features] }
end


#============================================================================
# System Management
#============================================================================

get '/admin/stats' do
  authenticate!
  @username = session[:name]
  @features = session[:features]
  unless @features.include?("admin")
    redirect '/'
  end

  @active_user_count = $db.first_value_from "SELECT count(*)
                                             FROM Accounts
                                             WHERE password<>'pending'"

  @pending_user_count = $db.first_value_from "SELECT count(*)
                                              FROM Accounts
                                              WHERE password='pending'"

  @feature_histogram = Hash.new 0
  features_rows = $db.execute "SELECT features FROM Accounts"
  features_rows.each do |row|
    row[0].split(",").each do |feature|
      @feature_histogram[feature] += 1
    end
  end

  @last_logins = $db.execute "SELECT username,last_login
                              FROM Accounts,AccountActivity
                              WHERE Accounts.id=AccountActivity.user_id
                              ORDER BY last_login DESC, username"

  @query_counts = $db.execute(
    "SELECT Accounts.username, count(user_id) AS cnt
     FROM Queries, Accounts
     WHERE Queries.user_id=Accounts.id
     GROUP BY user_id
     ORDER BY cnt DESC, Accounts.username")

  @total_queries = 0
  @query_counts.each do |row|
    @total_queries += row[1]
  end

  return erb(:admin_stats)
end




#============================================================================
# Utility Methods
#============================================================================

module GeneralUtils

  # {period} should be in seconds.
  def self.human_time_period(period)
    return "0 seconds" if period == 0

    future = (period < 0)
    period = -period if future

    result = []
    if period >= 86400
      days = period / 86400
      period = period % 86400
      result << count_with_unit(days, "day")
    end

    if period >= 3600
      hours = period / 3600
      period = period % 3600
      result << count_with_unit(hours, "hour") if hours > 0
    end

    if period >= 60
      minutes = period / 60
      period = period % 60
      result << count_with_unit(minutes, "minute") if minutes > 0
    end

    result << count_with_unit(period, "second") if period > 0
    result.join(" ") + (future ? " [in the future]" : "")
  end

  def self.utc_date_string(timestamp)
    t = Time.at(timestamp).gmtime
    sprintf "%s %d, %d UTC", t.strftime("%a %b"), t.mday, t.year
  end

  def self.count_with_unit(count, unit, suffix="s")
    retval = "#{count} #{unit}"
    retval += suffix unless count == 1
    retval
  end

end


#============================================================================
# Utility Methods
#============================================================================

module ResultUtils

  # hops = [ [hop_number, attempt, address, rtt,
  #           target_prefix, target_index] ]
  # Note: target_prefix and target_index are optional, and only available
  #       when taking JSON results.
  TraceResult = Struct.new :source_address, :source_name, :destination,
    :timestamp, :date, :hops, :stop_reason, :error

  # XXX validate fields more
  def self.print_human_trace_results(result)
    out = StringIO.new

    fields = result.split "\t"
    if fields[6] == "R"
      response = fields[2] + "," + fields[7] + ",1"
      dest_index = 12 + fields[8].to_i
      (fields.length .. dest_index - 1).each do |index|
        fields[index] = "q" unless fields[index]
      end

      case fields[dest_index]
      when "q", nil
        fields[dest_index] = response
      else
        fields[dest_index] += ";" + response
      end
    end

    out.printf "traceroute from %s to %s\n", fields[1], fields[2]
    hop_number = 1
    fields[13..-1].each do |hop|
      if hop == "q"
        out.printf " %2d.1:  *\n", hop_number
      else
        hop.split(";").each do |response|
          address, rtt, attempt = response.split ","
          out.printf " %2d.%d:  %s  ", hop_number, attempt, address
          out.printf "  %s ms\n", rtt
        end
      end
      hop_number += 1
    end

    case fields[10]
    when "S"
      # nothing to do
    when "U" then out.puts "STOPPED: icmp code " + fields[12]
    when "L" then out.puts "STOPPED: loop in path"
    when "G" then out.puts "STOPPED: gap limit exceeded"
    end

    out.string
  end


  # Mapping from sc_analysisdump HaltReason to sc_warts2json stop_reason.
  #
  # XXX Are there other HaltReason values?  scamper itself can have other
  #     halt reasons ({0=>"NONE", 1=>"COMPLETED", 2=>"UNREACH", 3=>"ICMP",
  #                    4=>"LOOP", 5=>"GAPLIMIT", 6=>"ERROR", 7=>"HOPLIMIT",
  #                    8=>"GSS", 9=>"HALTED"}).

  STOP_REASON_NAMES = { "S" => "COMPLETED", "U" => "UNREACH", "L" => "LOOP",
                        "G" => "GAPLIMIT" }

  # XXX validate fields more
  def self.print_json_trace_results(result)
    fields = result.split "\t"

    trace = {
      "version" => "0.1", "type" => "trace",
      "method" => "icmp-echo-paris",  # XXX don't hardcode
      "start" => { "sec" => fields[5].to_i, "usec" => 0 },
      "src" => fields[1],
      "dst" => fields[2]
    }

    dest_hop = dest_ttl = nil
    if fields[6] == "R"
      dest_ttl = fields[8].to_i  # note: TTL is a 1-based index
      dest_hop = { "probe_ttl" => dest_ttl, "probe_id" => 1,
                   "addr" => fields[2], "rtt" => fields[7].to_f,
                   "dest_resp" => true }
    end

    hops = []
    fields[13..-1].each_with_index do |hop, i|  # i is 0-based; TTL is 1-based
      next if hop == "q"

      highest_attempt = 0
      hop.split(";").each do |response|
        address, rtt, attempt = response.split ","
        rtt = rtt.to_f
        attempt = attempt.to_i

        hops << { "probe_ttl" => i + 1, "probe_id" => attempt,
                   "addr" => address, "rtt" => rtt }
        highest_attempt = attempt if attempt > highest_attempt
      end

      if dest_hop && i + 1 == dest_ttl
        dest_hop["probe_id"] = highest_attempt + 1
        hops << dest_hop
        dest_hop = dest_ttl = nil
      end
    end
    hops << dest_hop if dest_hop

    trace["hops"] = hops
    trace["stop_data"] = fields[11].to_i

    trace["stop_reason"] = STOP_REASON_NAMES[fields[10]] || fields[10]
    return JSON.dump(trace)
  end


  # XXX validate fields more
  def self.extract_trace_results(result)
    fields = result.split "\t"

    retval = TraceResult.new
    retval.source_address = fields[1]
    retval.destination = fields[2]
    retval.timestamp = fields[5].to_i
    retval.date = utc_date_string retval.timestamp

    if fields[6] == "R"
      response = fields[2] + "," + fields[7] + ",1"
      dest_index = 12 + fields[8].to_i
      (fields.length .. dest_index - 1).each do |index|
        fields[index] = "q" unless fields[index]
      end

      case fields[dest_index]
      when "q", nil
        fields[dest_index] = response
      else
        fields[dest_index] += ";" + response
      end
    end

    retval.hops = []
    hop_number = 1
    fields[13..-1].each do |hop|
      if hop == "q"
        retval.hops << [hop_number, 1, nil, nil]
      else
        hop.split(";").each do |response|
          address, rtt, attempt = response.split ","
          rtt = rtt.to_f
          retval.hops << [hop_number, attempt, address, rtt]
        end
      end
      hop_number += 1
    end

    case fields[10]
    when "S"  # nothing to do
    when "U" then retval.stop_reason = "STOPPED: icmp code " + fields[12]
    when "L" then retval.stop_reason = "STOPPED: loop in path"
    when "G" then retval.stop_reason = "STOPPED: gap limit exceeded"
    end

    retval
  end


  # XXX validate fields more
  # Parses JSON in sc_warts2json format.
  def self.extract_warts_json_trace_results(result_json)
    result = JSON.load(result_json)

    retval = TraceResult.new
    retval.source_address = result["src"]
    retval.destination = result["dst"]
    retval.timestamp = result["start"]["sec"]
    retval.date = utc_date_string retval.timestamp

    extract_warts_json_hops(retval, result)
    retval
  end


  # XXX validate fields more
  # Parses JSON in FANTAIL format, which is a modified version of
  # sc_warts2json format.
  def self.extract_fantail_json_trace_results(result_json)
    result = JSON.load(result_json)

    retval = TraceResult.new
    retval.source_address = result["src_addr"]
    retval.destination = result["dest_addr"]
    retval.timestamp = result["timestamp"]
    retval.date = utc_date_string retval.timestamp

    extract_warts_json_hops(retval, result)
    retval
  end


  # Extracts hops from `result` (JSON in sc_warts2json format) into
  # `retval` (TraceResult).
  def self.extract_warts_json_hops(retval, result)
    retval.hops = []
    last_hop = 0
    (result["hops"] || []).each do |hop|
      # Fill in missing hops.
      (last_hop + 1 ... hop["probe_ttl"]).each do |n|
        retval.hops << [n, 1, nil, nil]
      end

      last_hop = hop["probe_ttl"]
      hop_data = [hop["probe_ttl"], hop["probe_id"], hop["addr"], hop["rtt"]]
      hop_data << hop["target_prefix"] if hop.has_key? "target_prefix"
      hop_data << hop["target_index"] if hop.has_key? "target_index"
      retval.hops << hop_data
    end
    #puts; retval["hops"].each do |hop| p hop; end

    case result["stop_reason"]
    when "NONE","COMPLETED"  # nothing to do
    when "UNREACH" then retval.stop_reason = "STOPPED: icmp code " + \
                                             result["stop_data"].to_s
    when "LOOP" then retval.stop_reason = "STOPPED: loop in path"
    when "GAPLIMIT" then retval.stop_reason = "STOPPED: gap limit exceeded"
    end
  end


  def self.utc_date_string(timestamp)
    return Time.at(timestamp).gmtime.strftime("%Y-%m-%d %H:%M:%S")
  end


  def self.array_to_hash(array)
    retval = {}
    array.each do |values|
      k = values.shift
      v = (values.length == 1 ? values[0] : values)
      retval[k] = v
    end
    retval
  end

end

if false && $options.use_ssl
  Sinatra::Application.run! do |server|
    server.ssl = true
    server.ssl_options = {
      :private_key_file => $options.ssl_key_file,
      :cert_chain_file => $options.ssl_cert_file
    }
  end
end
