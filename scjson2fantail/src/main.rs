// Converts sc_warts2json output into the trace document format used by
// FANTAIL in Elasticsearch.

#[macro_use]
extern crate serde_derive;

use std::collections::HashSet;
use std::fs::File;
use std::io::{self, BufRead, BufReader};

use docopt::Docopt;
use serde_json::{json, Value};

const USAGE: &str = "
Converts sc_warts2json output into the trace document format
used by FANTAIL in Elasticsearch.

Usage:
  scjson2fantail [options] <monitor> <file>
  scjson2fantail (-h | --help)
  scjson2fantail --version

Options:
  --addrs-only  Print out trace addresses only.
  -h --help     Show this screen.
  --version     Show version.

<file> can be '-' to read from stdin.
";

#[derive(Debug, Deserialize)]
struct Args {
   arg_monitor: String,
   arg_file: String,
   flag_addrs_only: bool,
   flag_help: bool,
   flag_version: bool,
}


//--------------------------------------------------------------------------

fn other(desc: &str) -> io::Error {
   io::Error::new(io::ErrorKind::Other, desc)
}


fn load_json_file<F>(reader: Box<dyn BufRead>, path: &str, mut f: F)
                     -> io::Result<()>
   where F: FnMut(Value) -> io::Result<()> {
   let mut lineno = 0usize;
   for line in reader.lines() {
      let line = line?;
      let line = line.trim();
      lineno += 1;
      if line.len() == 0 {
         continue;
      }

      match serde_json::from_str(line) {
         Ok(value) => {
            if let Err(e) = f(value) {
               let message = format!("{}: line {} in '{}': {}",
                                     e, lineno, path, line);
               return Err(other(&message));
            }
         },
         Err(e) => {
            let message =
               format!("couldn't parse JSON: line {} in '{}': {:?}: {}",
                       lineno, path, e, line);
            return Err(other(&message));
         },
      }
   }

   Ok(())
}


fn convert_traces(reader: Box<dyn BufRead>, path: &str, monitor: &str,
                  addrs_only: bool) -> io::Result<()> {
   let mut count = 0usize;

   load_json_file(reader, path, |mut input| {
      count += 1;

      let dest_addr = input["dst"].as_str().expect("missing 'dst' field");

      let mut path_len = 0u64;
      let mut hop_addrs = HashSet::new();
      let mut dest_rtt_ms = None;

      if !input["hops"].is_null() {
         for hop in input["hops"].as_array().expect("missing 'hops' field") {
            let hop_addr = hop["addr"].as_str().expect("missing 'addr' field");
            hop_addrs.insert(hop_addr.to_string());

            let probe_ttl = hop["probe_ttl"].as_u64()
               .expect("missing 'probe_ttl' field");
            if probe_ttl > path_len {
               path_len = probe_ttl;
            }

            // Note: Ignore (erroneous) TTL-exeeded responses from
            // the destination.  XXX: We only accept echo-reply
            // (icmp_type == 0), which assumes we're sending
            // echo-request probes, so this won't work for UDP/TCP
            // traceroute.
            let icmp_type = hop["icmp_type"].as_u64()
               .expect("missing 'icmp_type' field");
            if *hop_addr == *dest_addr && icmp_type == 0u64 {
               dest_rtt_ms = hop["rtt"].as_f64();
            }
         }
      }

      let mut hop_addrs_vec = Vec::new();
      hop_addrs_vec.extend(hop_addrs.iter());

      if addrs_only {
         for addr in &hop_addrs_vec {
            println!("{}", addr);
         }
      } else {
         let mut trace = json!({
            "stop_reason": input["stop_reason"].take(),
            "stop_data": input["stop_data"].take(),
            "timestamp": input["start"]["sec"].take(),
            "timestamp_usec": input["start"]["usec"].take(),
            "src_addr": input["src"].take(),
            "dest_addr": input["dst"].take(),
            "hops": input["hops"].take(),
            "vp_name": monitor.to_string(),
            "path_len": path_len,
            "hop_addrs": hop_addrs_vec
         });

         if let Some(rtt) = dest_rtt_ms {
            trace.as_object_mut().unwrap().insert("dest_rtt_ms".to_string(),
                                                  json!(rtt));
         }

         println!("{}", trace);
      }

      Ok(())
   })?;

   eprintln!("Loaded {} traces from '{}'", count, path);
   Ok(())
}


//--------------------------------------------------------------------------

fn main() -> io::Result<()> {
   let args: Args = Docopt::new(USAGE)
      .and_then(|dopt| dopt.deserialize())
      .unwrap_or_else(|e| e.exit());

   let reader: Box<dyn BufRead> = if args.arg_file == "-" {
      Box::new(BufReader::new(io::stdin()))
   } else {
      let file = File::open(&args.arg_file)?;
      Box::new(BufReader::new(file))
   };

   convert_traces(reader, &args.arg_file, &args.arg_monitor,
                  args.flag_addrs_only)?;
   Ok(())
}
