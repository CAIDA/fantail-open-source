"""
Contains various utilities for toq and related scripts.

Specifying -t TIMERANGE:
  DATE          # time == DATE
  DATE,         # time >= DATE
  DATE1,DATE2   # DATE1 <= time < DATE2
  ,DATE         # time < DATE

  Examples:

  1430443968
  1430443968,
  1430443968,1430443969
  2015
  2015-01
  2015-01-02
  "2015-01-02 03:04:05"   # must specify all or none of HH:MM:SS
  ,2015-01
  2015-01-02,1430443968
  2015-01-02,3w2d15h10s  # end = start + 3 weeks + 2 days + 15 hours + 10s
"""

import re
import os
import sys
import time
import calendar
import struct
import socket
import collections
import json

#===========================================================================

class DB:
   """A lightweight wrapper around an LMDB database that's useful when working
with multiple concurrently open databases, where using the py-lmdb context
manager for cleanup is a bit inconvenient (need too many levels of nesting
to create the env, txn, and cursor of each database).  In such cases, either
use a context manager on this object (which aggregates env, txn, and curs
into one context) or call the individual open_db() and close() methods using
try-finally.
   """

   @classmethod
   def open(cls, name):
      retval = cls()
      retval.open_db(name)
      return retval


   def __init__(self):
      self.name = None
      self.env = None


   def open_db(self, name):
      self.name = name
      if not os.path.exists(name):
         print("ERROR: LMDB database {} missing".format(name), file=sys.stderr)
         sys.exit(1)

      self.env = None

      try:
         self.env = lmdb.Environment(name, readonly=True)
         self.txn = self.env.begin()
         self.curs = self.txn.cursor()

      except:
         # Closing the env causes all transactions and cursors to be discarded.
         if self.env is not None: self.env.close()

         print("ERROR: couldn't open LMDB database {}".format(name),
               file=sys.stderr)
         sys.exit(1)


   def close(self):
      if self.env is not None:
         self.env.close()
         self.env = None
         self.txn = None
         self.curs = None


   def __enter__(self):
      return self


   def __exit__(self, exc_type, exc_value, traceback):
      self.close()
      return False


#===========================================================================

# Exclude 5:"gap limit" and 7:"hop limit" since they happen too often.
stop_reason_names = {4: "loop", 6:"sendto error"}

def print_trace(trace, radix=None):
   addresses = set()  # { dotted-IP-address }
   hops = collections.defaultdict(list) # hop_num=>[hop]

   for hop in trace.hops:
      hops[hop.probe_ttl].append(hop)

   print("{} from {}".format(gmt(trace.timestamp), trace.src_addr))
   print("traceroute to {}".format(trace.dest_addr))

   previous_hop_num = 0
   for hop_num, hop_list in sorted(hops.items()):
      for hop in hop_list:
         if hop_num == previous_hop_num + 1:
            print("{:2d}".format(hop_num), end="")
         elif hop_num > previous_hop_num + 1:
            for n in range(previous_hop_num + 1, hop_num):
               print("{:2d}  *".format(n))
            print("{:2d}".format(hop_num), end="")
         elif hop_num == previous_hop_num:
            print("  ", end="")
         else: assert(False)

         previous_hop_num = hop_num

         if hop.addr == trace.dest_addr:
            is_dest = True
            print("@", end="")
         else:
            is_dest = False
            print(" ", end="")

         prefix = ""
         if radix:
            rnode = radix.search_best(hop.addr)
            if rnode:
               prefix = " << {} ({})".format(rnode.prefix,
                                             rnode.data["index"] + 1)

         print(" {}{}  {:.3f} ms".format(hop.addr, prefix, hop.rtt), end="")
         print_response_data(hop, is_dest)

   if "dest_rtt_ms" not in trace:  # if destination didn't respond
      if trace.stop_reason in stop_reason_names:
         print("==== STOPPED:", stop_reason_names[trace.stop_reason])


# XXX handle 'port unreachable' responses from dest for UDP traceroutes
# XXX handle standard TCP responses from dest for TCP traceroutes
icmp_code_to_text = {0:"!N", 1:"!H", 9:"!AN", 10:"!AH", 13:"!A"}

def print_response_data(hop, from_dest):
   icmp_type = hop.icmp_type
   icmp_code = hop.icmp_code

   if (not from_dest) and icmp_type == 11 and icmp_code == 0: # time excd
      print()
   elif from_dest and icmp_type == 0 and icmp_code == 0:  # echo reply
      print()
   elif icmp_type == 3 and icmp_code in [0, 1, 9, 10, 13]: # unreach
      print("", icmp_code_to_text[icmp_code])
   else:
      print(" [ICMP:{},{}]".format(icmp_type, icmp_code))

#   elif from_dest:
#      # with protobuf, icmp_type will be undef for ICMP 0,0 (echo reply)
#      print
#   else:
#      print(" [TCP:{}]".format(hop.tcp_flags))
   

#----------------------------------------------------------------------------

# hops: [ (hop_num, { hop_address }) ] as returned by extract_ip_path()
def print_trace_brief(trace, hops, key):
   print("{} ({})\ntraceroute to {}".\
         format(gmt(trace.start_time.sec), key, ip_str(trace.destination)))

   previous_hop_num = 0
   for hop_num, hop_addresses in sorted(hops.iteritems()):
      for hop_address in hop_addresses:
         if hop_num == previous_hop_num + 1:
            print("{:2d}".format(hop_num), end="")
         elif hop_num > previous_hop_num + 1:
            for n in range(previous_hop_num + 1, hop_num):
               print("{:2d}  *".format(n))
            print("{:2d}".format(hop_num), end="")
         elif hop_num == previous_hop_num:
            print("  ", end="")
         else: assert(False)

         previous_hop_num = hop_num
         print(" {}".format(ip_str(hop_address)))


#----------------------------------------------------------------------------

# See SCAMPER_TRACE_STOP_* defines in scamper's scamper_trace.h.
#define SCAMPER_TRACE_STOP_NONE      0x00 /* null reason */
#define SCAMPER_TRACE_STOP_COMPLETED 0x01 /* got an ICMP port unreach */
#define SCAMPER_TRACE_STOP_UNREACH   0x02 /* got an other ICMP unreach code */
#define SCAMPER_TRACE_STOP_ICMP      0x03 /* got an ICMP msg, not unreach */
#define SCAMPER_TRACE_STOP_LOOP      0x04 /* loop detected */
#define SCAMPER_TRACE_STOP_GAPLIMIT  0x05 /* gaplimit reached */
#define SCAMPER_TRACE_STOP_ERROR     0x06 /* sendto error */
#define SCAMPER_TRACE_STOP_HOPLIMIT  0x07 /* hoplimit reached */
#define SCAMPER_TRACE_STOP_GSS       0x08 /* found hop in global stop set */
#define SCAMPER_TRACE_STOP_HALTED    0x09 /* halted */

stop_reason_codes = {0:"S", 1:"S", 2:"U", 4:"L", 5:"G"}

# Prints out a trace in the sc_analysis_dump format.
# hops: [ (hop_num, { hop_address }) ] as returned by extract_ip_path()
def print_trace_sc_dump(trace):
   fields = ["T"]
   fields.append(ip_str(trace.source))
   fields.append(ip_str(trace.destination))
   fields.append(0)  # list ID
   fields.append(0)  # cycle ID
   fields.append(trace.start_time.sec)

   if trace.destination_response.hop_num:
      fields.append("R")
      fields.append("{:.3f}".format(trace.destination_response.rtt_ms))
      fields.append(trace.destination_response.hop_num)
      fields.append(0)  # reply TTL; XXX not currently available
      fields.append("S")  # HaltReason == no_halt
      fields.append(0)  # no HaltReasonData
      is_complete = True   # there's a *chance* for the path to be complete
   else:
      fields.extend(["N", 0, 0, 0])
      is_complete = False  # path can never be complete without dest response

      stop_data = 0
      stop_reason = trace.destination_response.stop_reason
      if stop_reason in stop_reason_codes:
         stop_code = stop_reason_codes[stop_reason]
         if stop_reason == 2:  # SCAMPER_TRACE_STOP_UNREACH
            type_code = trace.destination_response.response_data.icmp_type_code
            stop_data = (type_code >> 8) & 0xFF  # ICMP code
                 # see scamper_trace_do.c:trace_stop_reason()
         #elif stop_reason == 5:  # SCAMPER_TRACE_STOP_GAPLIMIT
         #   stop_data = 5  # XXX ideally, should get from the trace
         #                  # NOTE: sc_analysis_dump always outputs 0
         # elif stop_reason == 4:  # SCAMPER_TRACE_STOP_LOOP
            # XXX loop_length not currently available; is it even useful?
      else:
         stop_code = '?'  # XXX nonstandard, but also used by rb-wartslib

      fields.extend([stop_code, stop_data])

   hops = collections.defaultdict(list)  # hop_num => hop
   for hop in trace.hops:
      hops[hop.hop_num].append(hop)

   full_path = []  # [ hop_data ]; hop_data == [ (addr, RTT) ]
   previous_hop_num = 0
   for hop_num, hop_list in sorted(hops.iteritems()):
      if hop_num > previous_hop_num + 1:
         is_complete = False
         for n in range(previous_hop_num + 1, hop_num):
            full_path.append( [ ('q', None) ] )

      previous_hop_num = hop_num
      hop_data = []
      for hop in hop_list:
         address = ip_str(hop.address)
         rtt_ms = "{:.3f}".format(hop.rtt_ms)
         hop_data.append( (address, rtt_ms) )

      full_path.append(hop_data)

   if trace.destination_response.hop_num and \
      previous_hop_num + 1 < trace.destination_response.hop_num:
      is_complete = False
   fields.append("C" if is_complete else "I")

   for hop_data in full_path:
      hop_str = []
      for addr, rtt in hop_data:
         if addr == 'q':
            hop_str.append("q")
         else:
            # XXX always setting the attempt to 1 since info isn't available
            hop_str.append(",".join([addr, str(rtt), "1"]))

      fields.append(";".join(hop_str))

   print("\t".join([str(x) for x in fields]))


#----------------------------------------------------------------------------

trace_method_names = {1:"icmp-echo", 2:"udp", 3:"tcp", 4:"icmp-echo-paris",
                      5:"udp-paris", 6:"tcp-ack"}

stop_reason_names = {0:"NONE", 1:"COMPLETED", 2:"UNREACH", 3:"ICMP",
                     4:"LOOP", 5:"GAPLIMIT", 6:"ERROR", 7:"HOPLIMIT",
                     8:"GSS", 9:"HALTED"}

# Prints out a trace in the scamper sc_analysis_dump v0.1 format, where
# applicable (we don't have all data from a warts trace, so our output
# will be a subset).
def print_trace_json(trace, radix=None, pretty_print=False):
   hop_count = 0
   probe_ids = collections.Counter()  # hop_num => probe_id

   hops = collections.defaultdict(list)  # hop_num => hop_data
   for hop in trace.hops:
      if hop.hop_num > hop_count: hop_count = hop.hop_num

      probe_ids[hop.hop_num] += 1
      probe_id = probe_ids[hop.hop_num]
      addr = ip_str(hop.address)

      data = { "addr": addr, "probe_ttl": hop.hop_num,
               "probe_id": probe_id, "rtt": hop.rtt_ms,
               "icmp_type": hop.response_data.icmp_type_code & 0xFF,
               "icmp_code": hop.response_data.icmp_type_code >> 8 }

      _annotate_matching_target(addr, radix, data)
      hops[hop.hop_num].append(data)

   dest_hop_num = trace.destination_response.hop_num
   if dest_hop_num:
      if dest_hop_num > hop_count: hop_count = dest_hop_num

      probe_ids[dest_hop_num] += 1
      probe_id = probe_ids[dest_hop_num]
      addr = ip_str(trace.destination)
      rtt = trace.destination_response.rtt_ms
      icmp_type = trace.destination_response.response_data.icmp_type_code & 0xFF
      icmp_code = trace.destination_response.response_data.icmp_type_code >> 8
      # XXX implement support for TCP responses

      data = { "addr": addr, "probe_ttl": dest_hop_num,
               "probe_id": probe_id, "rtt": rtt,
               "icmp_type": icmp_type, "icmp_code": icmp_code }

      _annotate_matching_target(addr, radix, data)
      hops[dest_hop_num].append(data)

   hops_list = []
   for hop_num, data_list in sorted(hops.iteritems()):
      hops_list += data_list

   stop_reason_code = trace.destination_response.stop_reason
   stop_reason = stop_reason_names.get(stop_reason_code, str(stop_reason_code))

   stop_data = 0
   if stop_reason_code == 2:  # SCAMPER_TRACE_STOP_UNREACH
      type_code = trace.destination_response.response_data.icmp_type_code
      stop_data = (type_code >> 8) & 0xFF  # ICMP code
           # see scamper_trace_do.c:trace_stop_reason()
   #elif stop_reason == 5:  # SCAMPER_TRACE_STOP_GAPLIMIT
   #   stop_data = 5  # XXX ideally, should get from the trace
   #                  # NOTE: sc_analysis_dump always outputs 0
   # elif stop_reason == 4:  # SCAMPER_TRACE_STOP_LOOP
      # XXX loop_length not currently available; is it even useful?

   trace_hash = {
      "version": "0.1", "type": "trace",
      "method": trace_method_names.get(trace.trace_type, str(trace.trace_type)),
      "start": { "sec": trace.start_time.sec,
                 "usec": trace.start_time.usec },
      "src": ip_str(trace.source), "dst": ip_str(trace.destination),
      "stop_reason": stop_reason, "stop_data": stop_data,
      "hop_count": hop_count, "hops": hops_list
   }

   if pretty_print:
      trace_json = json.dumps(trace_hash, indent=4, separators=(',', ': '))
   else:
      trace_json = json.dumps(trace_hash, separators=(',',':'))

   print(trace_json)


def _annotate_matching_target(addr, radix, data):
  if radix:
     rnode = radix.search_best(addr)
     if rnode:
        target = rnode.prefix if rnode.prefixlen < 32 else rnode.network
        data["target_prefix"] = target
        data["target_index"] = rnode.data["index"]


#===========================================================================
# Specifying -t TIMERANGE:
#   DATE          # time == DATE
#   DATE,         # time >= DATE
#   DATE1,DATE2   # DATE1 <= time < DATE2
#   ,DATE         # time < DATE
#
#   Examples:
#
#   1430443968
#   1430443968,
#   1430443968,1430443969
#   2015
#   2015-01
#   2015-01-02
#   "2015-01-02 03:04:05"   # must specify all or none of HH:MM:SS
#   ,2015-01
#   2015-01-02,1430443968
#   2015-01-02,3w2d15h10s  # end = start + 3 weeks + 2 days + 15 hours + 10s

class ParseError(Exception):
   pass

def parse_time_range(arg):
   start_time, end_time = parse_time_range_raw(arg)
   if start_time is not None and end_time is not None:
      if start_time == end_time:
         raise ParseError("start time must not equal end time "\
                          "(end time is taken exclusively)")
      elif start_time > end_time:
         raise ParseError("start time must be earlier than end time")

      return [start_time, end_time - 1]  # make end_time inclusive
   else:
      return [start_time, end_time]


def parse_time_range_raw(arg):
   time_range = [s.strip() for s in arg.split(",")]
   if len(time_range) == 1:
      s = time_range[0]
      if s == "": raise ParseError("expected 1 or 2 dates/times")

      timestamp = parse_time_duration(s)
      if timestamp is not None:
         raise ParseError("can't specify a time duration by itself; "\
                          "missing a start date/time")

      timestamp = parse_date_time(s)
      if timestamp is None: raise ParseError("malformed date/time")

      # Shorthand: -t ts => -t ts,1s
      return (timestamp, timestamp + 1)
   elif len(time_range) == 2:
      s1, s2 = time_range

      if s1 == "": start_time = None
      else:
         start_time = parse_date_time(s1)
         if start_time is None: raise ParseError("malformed start date/time")

      end_is_duration = False
      if s2 == "": end_time = None
      else:
         end_time = parse_time_duration(s2)
         if end_time is not None:
            end_is_duration = True
         else:
            end_time = parse_date_time(s2)
            if end_time is None:
               raise ParseError("malformed end date/time/duration")

      if start_time is not None:
         if end_time is None:
            return (start_time, None)
         elif end_is_duration:
            return (start_time, start_time + end_time)
         else:
            return (start_time, end_time)
      elif end_time is not None:
         if end_is_duration:
            raise ParseError("can't specify a time duration by itself; "\
                             "missing a start date/time")
         else:
            return (None, end_time)
      else: # start_time == None and end_time == None
         raise ParseError("expected 1 or 2 dates/times")
   else:
      raise ParseError("too many values; expected 1 or 2 dates/times")


def parse_date_time(s):
   # Check for a timestamp-looking string.
   # timestamp 100,000,000 => 1973-03-03; timestamp 1,000,000,000 => 2001-09-08
   m = re.search(r'^\d{9,}', s)
   if m: return int(s)
      
   m = re.search(r'^(\d\d\d\d)(?:-(\d\d)(?:-(\d\d)(?:\s+(\d\d:\d\d:\d\d))?)?)?$', s)
   if m:
      year, month, day, hhmmss = m.groups()
      year = int(year)
      month = int(month) if month else 1
      day = int(day) if day else 1
      if hhmmss: hh, mm, ss = [int(n) for n in hhmmss.split(":")]
      else:      hh, mm, ss = 0, 0, 0

      tm = (year, month, day, hh, mm, ss, 0, 0, 0)
      try:
         return calendar.timegm(tm)
      except:
         pass

   return None


def parse_time_duration(s):
   m = re.search(r'^(-)?((?:\s*\d+[wdhms])+)$', s)
   if m:
      t = 0
      for n, unit in re.findall(r'(\d+)([wdhms])', m.group(2)):
         k = {'w': 3600*24*7, 'd': 3600*24, 'h': 3600, 'm': 60, 's': 1}[unit]
         t += k * int(n)

      if m.group(1): t = -t
      return t

   return None


#----------------------------------------------------------------------------

def parse_num_range(arg, conv):
   num_range = [parse_num(s.strip(), conv) for s in arg.split(",")]

   if len(num_range) == 1: return (num_range[0], num_range[0])
   elif len(num_range) == 2: return num_range  # can be [None, None]
   else:
      raise ParseError("expected 1 or 2 numbers")


def parse_num(s, conv):
   if s == "": return None
   try:
      n = conv(s)
      if n < 0: raise RuntimeError
      return n

   except:
      raise ParseError("malformed or negative number")


#===========================================================================

# Convert a dotted-decimal IP address or prefix to (prefix_addr, prefix_len),
# where 'prefix_addr' is the address portion as a network byte order packed
# integer, and 'prefix_len' is the prefix length for a prefix or None for
# a simple address.  Returns (None, None) on malformed input.
prefix_re = re.compile(r'^(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?:/(\d{1,2}))?$')

def parse_prefix(s):
   try:
      match_data = prefix_re.match(s)
      if match_data:
         prefix_addr, prefix_len = match_data.groups()
         prefix_addr = socket.inet_aton(prefix_addr)
         if prefix_len:
            prefix_len = int(prefix_len)
            if prefix_len > 32: raise RuntimeError
         return prefix_addr, prefix_len
   except:
      pass

   print("ERROR: invalid IPv4 address/prefix: {}".format(s), file=sys.stderr)
   return None, None


# Convert a dotted-decimal IP address to a network byte order packed integer.
def pack_ip(s):
   try:
      return socket.inet_aton(s)
   except socket.error:
      print("ERROR: invalid IPv4 address: {}".format(s), file=sys.stderr)
      return None


def ip_str(n):
   return socket.inet_ntoa(struct.pack(">L", n & 0xFFFFFFFF))


def pack_addr(addr):
   return struct.pack(">L", addr)


def unpack_addr(s):
   return struct.unpack(">L", s)[0]


def pack_ts(timestamp):
   return struct.pack(">L", timestamp)


def unpack_ts(timestamp_bin):
   return struct.unpack(">L", timestamp_bin[0:4])[0]


def gmt(t):
   return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(t))


def hexstr(s):
   return "".join(["{:02x}".format(ord(c)) for c in s])


#===========================================================================

def extract_int_arg(args, name):
   try:
      value = int(args[name]) if args[name] else 0
      if value < 0: raise RuntimeError
      return value
   except:
      print("ERROR: {} argument must be a number >= 0".format(name),
            file=sys.stderr)
      sys.exit(1)
