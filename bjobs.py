#!/usr/bin/env python3
###############################################################################
#
# bjobs - displays and filters information about jobs in familiar
#         openlava format.
#
# Python translation of the Perl bjobs distributed with Slurm
# (contribs/openlava/bjobs.pl). Job data comes from `squeue --json`
# instead of the Slurm Perl API.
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
"""bjobs - display and filter Slurm jobs in the familiar openlava format.

SYNOPSIS
    bjobs [job_id ...]

DESCRIPTION
    Lists running, pending, and suspended jobs in openlava bjobs format.
    With one or more job_id arguments, lists only those jobs.

OPTIONS
    -h, --help   brief help message
    --man        full documentation

EXIT STATUS
    Zero on success, greater than zero on failure.
"""

import argparse
import json
import pwd
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

# Slurm base job state -> openlava STAT. Jobs in any other state are skipped.
STATE_STR = {
    "RUNNING": "RUN",
    "PENDING": "PEND",
    "SUSPENDED": "SUSP",
}

MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

HEADER_FMT = "%-7s %-7s %-5s %-10s %-11s %-11s %-10s %s"
ROW_FMT = "%-7.7s %-7.7s %-5.5s %-10.10s %-11.11s %-11.11s %-10s %-12.12s"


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


def print_job_brief(job: Dict[str, Any], line_num: int) -> None:
    """Print one job as a row, preceded by the header on the first row.

    Args:
        job: One job record from `squeue --json`, with `job_state_str`
            already set.
        line_num: Number of rows printed so far.
    """
    if not line_num:
        print(HEADER_FMT % (
            "JOBID", "USER", "STAT", "QUEUE", "FROM_HOST",
            "EXEC_HOST", "JOB_NAME", "SUBMIT_TIME"))

    print(ROW_FMT % (
        job["job_id"],
        shrink_char(user_name(job), 7),
        job["job_state_str"],
        shrink_char(job.get("partition"), 10),
        shrink_char(job.get("allocating_node"), 11),
        shrink_char(job.get("nodes"), 11),
        shrink_char(job.get("name") or "Allocation", 10),
        hr_time(job.get("submit_time"))))


def load_jobs() -> List[Dict[str, Any]]:
    """Load all jobs from the Slurm controller.

    Returns:
        The list of job records from `squeue --all --json`.

    Raises:
        RuntimeError: If squeue cannot be run, fails, or returns output
            that is not the expected JSON.
    """
    try:
        proc = subprocess.run(
            ["squeue", "--all", "--json"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True)
    except OSError as err:
        raise RuntimeError(str(err))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip())
    try:
        return json.loads(proc.stdout)["jobs"]
    except (ValueError, KeyError, TypeError) as err:
        raise RuntimeError("cannot parse squeue output: %s" % err)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse command line arguments.

    Args:
        argv: Argument list; defaults to sys.argv[1:].

    Returns:
        The parsed arguments: `man` and `job_ids`.
    """
    parser = argparse.ArgumentParser(
        prog="bjobs",
        description="Displays and filters information about jobs in "
                    "familiar openlava format.")
    parser.add_argument("--man", action="store_true",
                        help="full documentation")
    parser.add_argument("job_ids", nargs="*", metavar="job_id",
                        help="list only these jobs")
    return parser.parse_args(argv)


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
        if args.job_ids and str(job["job_id"]) not in args.job_ids:
            continue

        print_job_brief(job, line)
        line += 1

    if not line:
        print("No unfinished job found")

    return 0


if __name__ == "__main__":
    sys.exit(main())
