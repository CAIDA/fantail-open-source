__author__ = "<AUTHOR_NAME>"
__email__ = "<AUTHOR_EMAIL>"
# This software is Copyright © 2022 The Regents of the University of
# California. All Rights Reserved. Permission to copy, modify, and
# distribute this software and its documentation for educational, research
# and non-profit purposes, without fee, and without a written agreement is
# hereby granted, provided that the above copyright notice, this paragraph
# and the following three paragraphs appear in all copies. Permission to
# make commercial use of this software may be obtained by contacting:
#
# Office of Innovation and Commercialization
#
# 9500 Gilman Drive, Mail Code 0910
#
# University of California
#
# La Jolla, CA 92093-0910
#
# (858) 534-5815
#
# <LEGAL_CONTACT_EMAIL>
#
# This software program and documentation are copyrighted by The Regents of
# the University of California. The software program and documentation are
# supplied “as is”, without any accompanying services from The Regents. The
# Regents does not warrant that the operation of the program will be
# uninterrupted or error-free. The end-user understands that the program
# was developed for research purposes and is advised not to rely
# exclusively on the program for any reason.
#
# IN NO EVENT SHALL THE UNIVERSITY OF CALIFORNIA BE LIABLE TO ANY PARTY FOR
# DIRECT, INDIRECT, SPECIAL, INCIDENTAL, OR CONSEQUENTIAL DAMAGES,
# INCLUDING LOST PR OFITS, ARISING OUT OF THE USE OF THIS SOFTWARE AND ITS
# DOCUMENTATION, EVEN IF THE UNIVERSITY OF CALIFORNIA HAS BEEN ADVISED OF
# THE POSSIBILITY OF SUCH DAMAGE. THE UNIVERSITY OF CALIFORNIA SPECIFICALLY
# DISCLAIMS ANY WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
# WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE. THE
# SOFTWARE PROVIDED HEREUNDER IS ON AN “AS IS” BASIS, AND THE UNIVERSITY OF
# CALIFORNIA HAS NO OBLIGATIONS TO PROVIDE MAINTENANCE, SUPPORT, UPDATES,
# ENHANCEMENTS, OR MODIFICATIONS.
# encoding=utf-8

"""
Contains various utilities for fantail-api and related scripts.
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

orgtypes = {"business", "commercial", "educational", "infrastructure", "research", "residential"}

continent_names = {'af': 'Africa', 'as': 'Asia', 'eu': 'Europe', 'na': 'North America', 'sa': 'South America', 'oc': 'Oceania', 'an': 'Antarctica'}

country_names = {'af': 'Afghanistan', 'ax': 'Åland Islands', 'al': 'Albania', 'dz': 'Algeria', 'as': 'American Samoa', 'ad': 'Andorra', 'ao': 'Angola', 'ai': 'Anguilla', 'aq': 'Antarctica', 'ag': 'Antigua and Barbuda', 'ar': 'Argentina', 'am': 'Armenia', 'aw': 'Aruba', 'au': 'Australia', 'at': 'Austria', 'az': 'Azerbaijan', 'bs': 'Bahamas', 'bh': 'Bahrain', 'bd': 'Bangladesh', 'bb': 'Barbados', 'by': 'Belarus', 'be': 'Belgium', 'bz': 'Belize', 'bj': 'Benin', 'bm': 'Bermuda', 'bt': 'Bhutan', 'bo': 'Bolivia', 'bq': 'Bonaire, Sint Eustatius and Saba', 'ba': 'Bosnia and Herzegovina', 'bw': 'Botswana', 'bv': 'Bouvet Island (Bouvetoya)', 'br': 'Brazil', 'io': 'British Indian Ocean Territory (Chagos Archipelago)', 'vg': 'British Virgin Islands', 'bn': 'Brunei Darussalam', 'bg': 'Bulgaria', 'bf': 'Burkina Faso', 'bi': 'Burundi', 'kh': 'Cambodia', 'cm': 'Cameroon', 'ca': 'Canada', 'cv': 'Cape Verde', 'ky': 'Cayman Islands', 'cf': 'Central African Republic', 'td': 'Chad', 'cl': 'Chile', 'cn': 'China', 'cx': 'Christmas Island', 'cc': 'Cocos (Keeling) Islands', 'co': 'Colombia', 'km': 'Comoros', 'cd': 'Congo', 'cg': 'Congo', 'ck': 'Cook Islands', 'cr': 'Costa Rica', 'ci': "Cote d'Ivoire", 'hr': 'Croatia', 'cu': 'Cuba', 'cw': 'Curaçao', 'cy': 'Cyprus', 'cz': 'Czech Republic', 'dk': 'Denmark', 'dj': 'Djibouti', 'dm': 'Dominica', 'do': 'Dominican Republic', 'ec': 'Ecuador', 'eg': 'Egypt', 'sv': 'El Salvador', 'gq': 'Equatorial Guinea', 'er': 'Eritrea', 'ee': 'Estonia', 'et': 'Ethiopia', 'fo': 'Faroe Islands', 'fk': 'Falkland Islands (Malvinas)', 'fj': 'Fiji', 'fi': 'Finland', 'fr': 'France', 'gf': 'French Guiana', 'pf': 'French Polynesia', 'tf': 'French Southern Territories', 'ga': 'Gabon', 'gm': 'Gambia', 'ge': 'Georgia', 'de': 'Germany', 'gh': 'Ghana', 'gi': 'Gibraltar', 'gr': 'Greece', 'gl': 'Greenland', 'gd': 'Grenada', 'gp': 'Guadeloupe', 'gu': 'Guam', 'gt': 'Guatemala', 'gg': 'Guernsey', 'gn': 'Guinea', 'gw': 'Guinea-Bissau', 'gy': 'Guyana', 'ht': 'Haiti', 'hm': 'Heard Island and McDonald Islands', 'va': 'Holy See (Vatican City State)', 'hn': 'Honduras', 'hk': 'Hong Kong', 'hu': 'Hungary', 'is': 'Iceland', 'in': 'India', 'id': 'Indonesia', 'ir': 'Iran', 'iq': 'Iraq', 'ie': 'Ireland', 'im': 'Isle of Man', 'il': 'Israel', 'it': 'Italy', 'jm': 'Jamaica', 'jp': 'Japan', 'je': 'Jersey', 'jo': 'Jordan', 'kz': 'Kazakhstan', 'ke': 'Kenya', 'ki': 'Kiribati', 'kp': 'Korea', 'kr': 'Korea', 'kw': 'Kuwait', 'kg': 'Kyrgyz Republic', 'la': "Lao People's Democratic Republic", 'lv': 'Latvia', 'lb': 'Lebanon', 'ls': 'Lesotho', 'lr': 'Liberia', 'ly': 'Libya', 'li': 'Liechtenstein', 'lt': 'Lithuania', 'lu': 'Luxembourg', 'mo': 'Macao', 'mk': 'Macedonia', 'mg': 'Madagascar', 'mw': 'Malawi', 'my': 'Malaysia', 'mv': 'Maldives', 'ml': 'Mali', 'mt': 'Malta', 'mh': 'Marshall Islands', 'mq': 'Martinique', 'mr': 'Mauritania', 'mu': 'Mauritius', 'yt': 'Mayotte', 'mx': 'Mexico', 'fm': 'Micronesia', 'md': 'Moldova', 'mc': 'Monaco', 'mn': 'Mongolia', 'me': 'Montenegro', 'ms': 'Montserrat', 'ma': 'Morocco', 'mz': 'Mozambique', 'mm': 'Myanmar', 'na': 'Namibia', 'nr': 'Nauru', 'np': 'Nepal', 'nl': 'Netherlands', 'nc': 'New Caledonia', 'nz': 'New Zealand', 'ni': 'Nicaragua', 'ne': 'Niger', 'ng': 'Nigeria', 'nu': 'Niue', 'nf': 'Norfolk Island', 'mp': 'Northern Mariana Islands', 'no': 'Norway', 'om': 'Oman', 'pk': 'Pakistan', 'pw': 'Palau', 'ps': 'Palestinian Territory', 'pa': 'Panama', 'pg': 'Papua New Guinea', 'py': 'Paraguay', 'pe': 'Peru', 'ph': 'Philippines', 'pn': 'Pitcairn Islands', 'pl': 'Poland', 'pt': 'Portugal', 'pr': 'Puerto Rico', 'qa': 'Qatar', 're': 'Réunion', 'ro': 'Romania', 'ru': 'Russian Federation', 'rw': 'Rwanda', 'bl': 'Saint Barthélemy', 'sh': 'Saint Helena, Ascension and Tristan da Cunha', 'kn': 'Saint Kitts and Nevis', 'lc': 'Saint Lucia', 'mf': 'Saint Martin', 'pm': 'Saint Pierre and Miquelon', 'vc': 'Saint Vincent and the Grenadines', 'ws': 'Samoa', 'sm': 'San Marino', 'st': 'Sao Tome and Principe', 'sa': 'Saudi Arabia', 'sn': 'Senegal', 'rs': 'Serbia', 'sc': 'Seychelles', 'sl': 'Sierra Leone', 'sg': 'Singapore', 'sx': 'Sint Maarten (Dutch part)', 'sk': 'Slovakia (Slovak Republic)', 'si': 'Slovenia', 'sb': 'Solomon Islands', 'so': 'Somalia', 'za': 'South Africa', 'gs': 'South Georgia and the South Sandwich Islands', 'ss': 'South Sudan', 'es': 'Spain', 'lk': 'Sri Lanka', 'sd': 'Sudan', 'sr': 'Suriname', 'sj': 'Svalbard & Jan Mayen Islands', 'sz': 'Swaziland', 'se': 'Sweden', 'ch': 'Switzerland', 'sy': 'Syrian Arab Republic', 'tw': 'Taiwan', 'tj': 'Tajikistan', 'tz': 'Tanzania', 'th': 'Thailand', 'tl': 'Timor-Leste', 'tg': 'Togo', 'tk': 'Tokelau', 'to': 'Tonga', 'tt': 'Trinidad and Tobago', 'tn': 'Tunisia', 'tr': 'Turkey', 'tm': 'Turkmenistan', 'tc': 'Turks and Caicos Islands', 'tv': 'Tuvalu', 'ug': 'Uganda', 'ua': 'Ukraine', 'ae': 'United Arab Emirates', 'uk': 'United Kingdom of Great Britain & Northern Ireland', 'us': 'United States of America', 'um': 'United States Minor Outlying Islands', 'vi': 'United States Virgin Islands', 'uy': 'Uruguay', 'uz': 'Uzbekistan', 'vu': 'Vanuatu', 've': 'Venezuela', 'vn': 'Vietnam', 'wf': 'Wallis and Futuna', 'eh': 'Western Sahara', 'ye': 'Yemen', 'zm': 'Zambia', 'zw': 'Zimbabwe'}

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
