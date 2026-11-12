#!/usr/bin/env python3
###############################################################################
#
# bjobs - displays and filters information about jobs in familiar
#         openlava format.
#
# The default output reproduces the local bash bjobs, a squeue wrapper
# that sizes the job name column to the terminal.
#
# The -s|--short output is a Python translation of the Perl bjobs
# distributed with Slurm (contribs/openlava/bjobs.pl). Job data comes
# from `squeue --json` instead of the Slurm Perl API.
#
###############################################################################
#  Copyright (C) 2015 SchedMD LLC.
#  Written by Danny Auble <da@schedmd.com>.
#
#  This file is part of Slurm, a resource management program.
#  For details, see <https://slurm.schedmd.com/>.
#  Please also read the included file: DISCLAIMER.
#
#  Slurm is free software; you can redistribute it and/or modify it under
#  the terms of the GNU General Public License as published by the Free
#  Software Foundation; either version 2 of the License, or (at your option)
#  any later version.
#
#  In addition, as a special exception, the copyright holders give permission
#  to link the code of portions of this program with the OpenSSL library under
#  certain conditions as described in each individual source file, and
#  distribute linked combinations including the two. You must obey the GNU
#  General Public License in all respects for all of the code used other than
#  OpenSSL. If you modify file(s) with this exception, you may extend this
#  exception to your version of the file(s), but you are not obligated to do
#  so. If you do not wish to do so, delete this exception statement from your
#  version.  If you delete this exception statement from all source files in
#  the program, then also delete it here.
#
#  Slurm is distributed in the hope that it will be useful, but WITHOUT ANY
#  WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
#  FOR A PARTICULAR PURPOSE.  See the GNU General Public License for more
#  details.
#
#  You should have received a copy of the GNU General Public License along
#  with Slurm; if not, write to the Free Software Foundation, Inc.,
#  51 Franklin Street, Fifth Floor, Boston, MA 02110-1301  USA.
#
###############################################################################
"""bjobs - display and filter Slurm jobs.

SYNOPSIS
    bjobs [-f fields] [-H] [squeue_option ...]
    bjobs -s|--short [-f fields] [-H] [job_id ...]

DESCRIPTION
    By default, lists jobs in a squeue layout with the job name column
    sized to fill the terminal. The pending reasons Dependency, Priority,
    and Resources are shown as DEPEND, PRIOR, and RESRC. Rows are sorted
    by job ID, newest first. All other arguments are passed to squeue,
    for example -u user, -p partition, -t state, -j job_id.

    With -s|--short, lists running, pending, and suspended jobs in the
    familiar openlava bjobs format. With one or more job_id arguments,
    lists only those jobs.

OPTIONS
    -s, --short      openlava bjobs format
    -f, --fields F   comma separated list of the columns to show, in
                     order, by number (from 1) or name (any case):
                       default: JOBID NAME ST TIME NODES NODELIST LIMIT
                       short:   JOBID USER STAT QUEUE FROM_HOST
                                EXEC_HOST JOB_NAME SUBMIT_TIME
    -H, --no-header  do not print the header
    -h, --help       brief help message
    --man            full documentation

EXAMPLES
    bjobs -f 1,3,4
    bjobs --fields JOBID,NODELIST,LIMIT
    bjobs -s -H -f jobid,stat

EXIT STATUS
    Zero on success, greater than zero on failure.
"""

import argparse
import json
import os
import pwd
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Union

# Default mode: the layout of the bash bjobs. The columns other than NAME,
# plus separators, use FIXED_WIDTH characters.
FIXED_WIDTH = 50
MIN_NAME_WIDTH = 10
FALLBACK_WIDTH = 138

# (name, squeue format, header format). squeue formats each field; its
# fields are joined by FIELD_SEP so they can be split apart again, since
# job names may contain spaces.
DEFAULT_COLUMNS = [
    ("JOBID", "%.8i", "%8s"),
    ("NAME", "%.{name_width}j", "%{name_width}s"),
    ("ST", "%.2t", "%2s"),
    ("TIME", "%.7M", "%7s"),
    ("NODES", "%.5D", "%5s"),
    ("NODELIST", "%.8R", "%8s"),
    ("LIMIT", "%l", "%s"),
]
FIELD_SEP = "\x1f"
NODELIST_COL = 5
LIMIT_COL = 6

# The reason is truncated to the column width, so match on a four
# character stem rather than the whole word. Four is enough to keep
# Reso(urces) distinct from Rese(rvation).
REASON_SHORT = {
    "Depe": "DEPEND",
    "Prio": "PRIOR",
    "Reso": "RESRC",
}
REASON_RE = re.compile(r"\((Depe|Prio|Reso)\S*$")

# Short mode: openlava format.

# Slurm base job state -> openlava STAT. Jobs in any other state are skipped.
STATE_STR = {
    "RUNNING": "RUN",
    "PENDING": "PEND",
    "SUSPENDED": "SUSP",
}

MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# (name, header format, row format). The header is right-stripped, so the
# last column has no trailing padding.
SHORT_COLUMNS = [
    ("JOBID", "%-7s", "%-7.7s"),
    ("USER", "%-7s", "%-7.7s"),
    ("STAT", "%-5s", "%-5.5s"),
    ("QUEUE", "%-10s", "%-10.10s"),
    ("FROM_HOST", "%-11s", "%-11.11s"),
    ("EXEC_HOST", "%-11s", "%-11.11s"),
    ("JOB_NAME", "%-10s", "%-10s"),
    ("SUBMIT_TIME", "%-12s", "%-12.12s"),
]


def hr_time(submit_time: Any) -> str:
    """Convert a submit time into a human readable time.

    Args:
        submit_time: Epoch seconds, or the `squeue --json` time object
            with keys `set`, `infinite`, and `number`.

    Returns:
        The time formatted like "Nov 10 14:52", or "Infinite".
    """
    if isinstance(submit_time, dict):
        if submit_time.get("infinite"):
            return "Infinite"
        epoch = submit_time.get("number", 0)
    else:
        epoch = submit_time

    t = time.localtime(epoch)
    return "%s %d %02d:%02d" % (
        MONTH_ABBR[t.tm_mon - 1], t.tm_mday, t.tm_hour, t.tm_min)


def shrink_char(value: Optional[str], max_len: int) -> str:
    """Truncate a string on the left to fit a column.

    Args:
        value: The string to fit; None is treated as empty.
        max_len: The column width.

    Returns:
        The string unchanged if it fits, otherwise "*" followed by its
        last `max_len - 1` characters.
    """
    if value is None:
        return ""
    if len(value) > max_len:
        return "*" + value[-(max_len - 1):]
    return value


def job_state_str(job: Dict[str, Any]) -> Optional[str]:
    """Map a job's Slurm state to the openlava STAT string.

    Args:
        job: One job record from `squeue --json`.

    Returns:
        "RUN", "PEND", or "SUSP", or None if the job is in another state.
    """
    states = job.get("job_state") or []
    if isinstance(states, str):
        states = [states]
    for state in states:
        if state in STATE_STR:
            return STATE_STR[state]
    return None


def user_name(job: Dict[str, Any]) -> str:
    """Get the name of the user who owns a job.

    Args:
        job: One job record from `squeue --json`.

    Returns:
        The user name, or the numeric user ID as a string if the name
        cannot be resolved.
    """
    name = job.get("user_name")
    if name:
        return name
    uid = job.get("user_id")
    if uid is None:
        return ""
    try:
        return pwd.getpwuid(int(uid)).pw_name
    except (KeyError, TypeError, ValueError):
        return str(uid)


def short_header(columns: List[int]) -> str:
    """Format the short mode header.

    Args:
        columns: Indexes into SHORT_COLUMNS of the columns to show.

    Returns:
        The header line.
    """
    return " ".join(
        SHORT_COLUMNS[i][1] % SHORT_COLUMNS[i][0] for i in columns).rstrip()


def short_row(job: Dict[str, Any], columns: List[int]) -> str:
    """Format one job as a short mode row.

    Args:
        job: One job record from `squeue --json`, with `job_state_str`
            already set.
        columns: Indexes into SHORT_COLUMNS of the columns to show.

    Returns:
        The row.
    """
    values = [
        job["job_id"],
        shrink_char(user_name(job), 7),
        job["job_state_str"],
        shrink_char(job.get("partition"), 10),
        shrink_char(job.get("allocating_node"), 11),
        shrink_char(job.get("nodes"), 11),
        shrink_char(job.get("name") or "Allocation", 10),
        hr_time(job.get("submit_time")),
    ]
    return " ".join(SHORT_COLUMNS[i][2] % values[i] for i in columns)


def run_squeue(squeue_args: List[str]) -> str:
    """Run squeue and return its output.

    Args:
        squeue_args: Arguments to pass to squeue.

    Returns:
        The standard output of squeue.

    Raises:
        RuntimeError: If squeue cannot be run or exits with an error.
            The message is the standard error of squeue.
    """
    try:
        proc = subprocess.run(
            ["squeue"] + squeue_args,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True)
    except OSError as err:
        raise RuntimeError(str(err))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip())
    return proc.stdout


def load_jobs() -> List[Dict[str, Any]]:
    """Load all jobs from the Slurm controller.

    Returns:
        The list of job records from `squeue --all --json`.

    Raises:
        RuntimeError: If squeue cannot be run, fails, or returns output
            that is not the expected JSON.
    """
    output = run_squeue(["--all", "--json"])
    try:
        return json.loads(output)["jobs"]
    except (ValueError, KeyError, TypeError) as err:
        raise RuntimeError("cannot parse squeue output: %s" % err)


def fd_width(fd: int) -> int:
    """Get the width of the terminal open on a file descriptor.

    Args:
        fd: The file descriptor.

    Returns:
        The width in columns, or 0 if the descriptor is not a terminal.
    """
    try:
        return os.get_terminal_size(fd).columns
    except OSError:
        return 0


def terminal_width() -> int:
    """Get the width of the user's terminal.

    Follows `tput cols`: the COLUMNS environment variable if set,
    otherwise the terminal on stdout, stderr, or /dev/tty, so the width
    is still found when the output is piped.

    Returns:
        The width in columns, or FALLBACK_WIDTH if there is no terminal.
    """
    columns = os.environ.get("COLUMNS", "")
    if columns.isdigit() and int(columns) > 0:
        return int(columns)

    for fd in (1, 2):  # stdout, stderr
        width = fd_width(fd)
        if width:
            return width

    try:
        with open("/dev/tty") as tty:
            width = fd_width(tty.fileno())
    except OSError:
        width = 0
    return width or FALLBACK_WIDTH


def shorten_reason(field: str) -> str:
    """Rewrite a pending reason as a bare uppercase label.

    The label is padded to the width of the text it replaces, so the
    columns stay aligned.

    Args:
        field: The NODELIST field of one row of squeue output.

    Returns:
        The field, with (Dependency), (Priority), or (Resources) replaced
        by DEPEND, PRIOR, or RESRC.
    """
    def label(match: "re.Match[str]") -> str:
        width = len(match.group(0))
        return "%*.*s" % (width, width, REASON_SHORT[match.group(1)])

    return REASON_RE.sub(label, field, count=1)


def version_key(row: str) -> List[Union[int, str]]:
    """Sort key that compares runs of digits by numeric value.

    Leading spaces are ignored, so right-justified job IDs of different
    lengths sort by value: 10000000 sorts after 9999999.

    Args:
        row: One row of output.

    Returns:
        The row split into alternating text and integer parts.
    """
    parts = re.split(r"(\d+)", row.lstrip())
    return [int(part) if i % 2 else part for i, part in enumerate(parts)]


def run_default(squeue_args: List[str], columns: List[int],
                no_header: bool) -> int:
    """List jobs in the layout of the bash bjobs.

    Args:
        squeue_args: Arguments to pass to squeue.
        columns: Indexes into DEFAULT_COLUMNS of the columns to show.
        no_header: If true, do not print the header.

    Returns:
        The process exit status.
    """
    name_width = max(terminal_width() - FIXED_WIDTH, MIN_NAME_WIDTH)
    squeue_fmt = FIELD_SEP.join(
        col[1] for col in DEFAULT_COLUMNS).format(name_width=name_width)

    try:
        output = run_squeue(["--noheader", "-o", squeue_fmt] + squeue_args)
    except RuntimeError as err:
        if str(err):
            sys.stderr.write("%s\n" % err)
        return 1

    rows = [line.split(FIELD_SEP) for line in output.splitlines()]
    for fields in rows:
        fields[NODELIST_COL] = shorten_reason(fields[NODELIST_COL])
    rows.sort(key=lambda fields: version_key(" ".join(fields)),
              reverse=True)

    header_fmts = [col[2].format(name_width=name_width)
                   for col in DEFAULT_COLUMNS]

    # LIMIT is unpadded, which is fine only as the last column.
    if LIMIT_COL in columns[:-1]:
        width = max([len(DEFAULT_COLUMNS[LIMIT_COL][0])]
                    + [len(fields[LIMIT_COL]) for fields in rows])
        header_fmts[LIMIT_COL] = "%%%ds" % width
        for fields in rows:
            fields[LIMIT_COL] = fields[LIMIT_COL].rjust(width)

    if not no_header:
        print(" ".join(header_fmts[i] % DEFAULT_COLUMNS[i][0]
                       for i in columns))
    for fields in rows:
        print(" ".join(fields[i] for i in columns))

    return 0


def run_short(job_ids: List[str], columns: List[int],
              no_header: bool) -> int:
    """List jobs in openlava bjobs format.

    Args:
        job_ids: List only these jobs; an empty list means all jobs.
        columns: Indexes into SHORT_COLUMNS of the columns to show.
        no_header: If true, do not print the header.

    Returns:
        The process exit status.
    """
    try:
        jobs = load_jobs()
    except RuntimeError as err:
        sys.stderr.write("Problem loading jobs.\n")
        if str(err):
            sys.stderr.write("%s\n" % err)
        return 1

    line = 0
    for job in jobs:
        job["job_state_str"] = job_state_str(job)
        if not job["job_state_str"]:
            continue

        # Filter jobs according to options and arguments
        if job_ids and str(job["job_id"]) not in job_ids:
            continue

        if not line and not no_header:
            print(short_header(columns))
        print(short_row(job, columns))
        line += 1

    if not line:
        print("No unfinished job found")

    return 0


def parse_fields(spec: str, names: List[str]) -> List[int]:
    """Convert a --fields list into column indexes.

    Args:
        spec: Comma separated column numbers (from 1) or names (any case).
        names: The column names of the active mode, in standard order.

    Returns:
        The column indexes, in the order given.

    Raises:
        ValueError: If an item is not a valid column number or name.
    """
    columns = []
    for item in spec.split(","):
        item = item.strip()
        if item.isdigit() and 1 <= int(item) <= len(names):
            columns.append(int(item) - 1)
        elif item.upper() in names:
            columns.append(names.index(item.upper()))
        else:
            raise ValueError(item)
    return columns


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse command line arguments.

    Only bjobs's own options are parsed. The other arguments are kept in
    `rest`: squeue arguments in default mode, job IDs with --short.

    Args:
        argv: Argument list; defaults to sys.argv[1:].

    Returns:
        The parsed arguments: `short`, `man`, `no_header`, `columns`
        (indexes into the active mode's column table), and `rest`.
    """
    parser = argparse.ArgumentParser(
        prog="bjobs",
        usage="%(prog)s [-f fields] [-H] [squeue_option ...]\n"
              "       %(prog)s -s|--short [-f fields] [-H] [job_id ...]",
        description="Displays and filters information about jobs. By "
                    "default all other arguments are passed to squeue.",
        allow_abbrev=False)
    parser.add_argument("-s", "--short", action="store_true",
                        help="familiar openlava format; arguments are "
                             "job IDs")
    parser.add_argument("-f", "--fields", metavar="F",
                        help="comma separated column numbers (from 1) or "
                             "names to show, in order; see --man")
    parser.add_argument("-H", "--no-header", action="store_true",
                        help="do not print the header")
    parser.add_argument("--man", action="store_true",
                        help="full documentation")
    args, rest = parser.parse_known_args(argv)

    if args.short:
        options = [arg for arg in rest if arg.startswith("-")]
        if options:
            parser.error("only job IDs are allowed with --short: %s"
                         % " ".join(options))

    table = SHORT_COLUMNS if args.short else DEFAULT_COLUMNS
    names = [col[0] for col in table]
    if args.fields is None:
        args.columns = list(range(len(names)))
    else:
        try:
            args.columns = parse_fields(args.fields, names)
        except ValueError as err:
            parser.error("unknown field '%s'; use 1-%d or %s"
                         % (err, len(names), ",".join(names)))

    args.rest = rest
    return args


def main(argv: Optional[List[str]] = None) -> int:
    """Run bjobs.

    Args:
        argv: Argument list; defaults to sys.argv[1:].

    Returns:
        The process exit status.
    """
    args = parse_args(argv)
    if args.man:
        print(__doc__)
        return 0

    if args.short:
        return run_short(args.rest, args.columns, args.no_header)
    return run_default(args.rest, args.columns, args.no_header)


if __name__ == "__main__":
    sys.exit(main())
