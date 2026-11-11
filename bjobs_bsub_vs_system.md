# Local bjobs and bsub compared with the system copies

Date: 2026-11-11

- Local copies: `/data1/core001/work/bic/socci/Code/SLURM/bjobs` and `bsub`
- System copies: `/usr/bin/bjobs` and `/usr/bin/bsub`, from package
  `slurm-openlava-25.11.5-1.el8` (files dated 2026-04-20)

| Tool  | Local                        | System                 |
|-------|------------------------------|------------------------|
| bjobs | bash, 46 lines               | Perl, 209 lines        |
| bsub  | Perl, 650 lines              | Perl, 398 lines        |

## Summary

- **bsub is a modified copy of the system script.** The base you saved
  as `attic/bsub.orig` differs from today's `/usr/bin/bsub` in two
  places only: a spelling fix in the header comment (`familar` to
  `familiar`) and one trailing blank line. Upstream has made no
  functional change since your copy was taken. Every functional
  difference in section 2 is a local change, and there is nothing to
  merge from the system copy.
- **bjobs is a rewrite.** It shares no code with the system script. It
  is a bash wrapper around `squeue`; the system one is a Perl program
  on the Slurm Perl API. Columns, arguments, sort order, and exit status
  all differ.
- **Local bsub accepts every option the system bsub accepts**, and adds
  `-B`, `-N`, `-u`, `-w`, `--mail-type`, and a `.bsub` defaults file.
  The same command line still produces a different job, because the
  local copy always sets job name, run time, partition, and output
  file, and maps `-n` to `sbatch -c` instead of `sbatch -n`.
- **Neither local copy is on PATH** in the shell this session runs in.
  `bjobs` and `bsub` resolve to `/usr/bin`.
- Ten items that may be unintended are listed in section 4. The two
  with the most effect: local bsub defaults override `#BSUB` directives
  inside script files (inferred, not tested), and the local bjobs TIME
  column overflows for jobs that have run 10 hours or more (tested).

## 1. How each copy is reached

`type -a` in this session's non-interactive shell:

```
bjobs   /usr/bin/bjobs
bsub    /usr/bin/bsub
sbatch  /home/soccin/bin/sbatch  (symlink to Code/SLURM/sbatch)
        /usr/bin/sbatch
```

- The local `bjobs` and `bsub` have no link in `~/bin`, unlike
  `sbatch`. They run only when called by path or through an alias. I
  cannot see interactive aliases from here. A script that calls `bsub`
  gets the system copy unless it sets the path or alias itself.
- Local `bsub` has mode `rwxrw-r--`, so only the owner can execute it.
  Local `bjobs` is `rwxrwxr-x`. The system copies are `rwxr-xr-x`.
- Git has a single commit for both files (`8a06845 primum`), so the
  repository holds no history of the individual changes.
  `attic/bsub.orig` is the only record of the base.

## 2. bsub

### 2.1 Same command, two results

Command: `bsub -n 4 -M 8G myprog arg`

System copy runs:

```
/usr/bin/sbatch --mem=8G -n 4 --wrap="myprog arg "
```

Result on this cluster: partition `cpu` (the cluster default), time
limit 2:00:00 (that partition's default time), job name `wrap`, output
in `slurm-<jobid>.out`, 4 tasks.

Local copy runs:

```
/usr/bin/sbatch -o BSUB.%j.out --mem=8G -J BSUB -c 4 -t 1:59:00 -p cmobic_short,cpushort --wrap="myprog arg "
```

Result: partition `cmobic_short` or `cpushort`, time limit 1:59:00, job
name `BSUB`, output in `BSUB.<jobid>.out`, 1 task with 4 CPUs.

The command strings come from reading the code. The job name and output
file for the system case are sbatch defaults. No job was submitted.

### 2.2 Differences by area

| Area | System `/usr/bin/bsub` | Local `bsub` |
|---|---|---|
| Path to sbatch | `${FindBin::Bin}/sbatch` (directory of the script) | `/usr/bin/sbatch`, hardcoded |
| Defaults file | none | `.bsub` in the current directory |
| Job name, no `-J` | not passed; sbatch default | `BSUB`, or `job_name` from `.bsub` |
| Run time, no `-W` | not passed; partition default (2:00:00 here) | `1:59:00` |
| Partition, no `-q` | not passed; cluster default (`cpu` here) | chosen from run time |
| Stdout, no `-o` | not passed; `slurm-<jobid>.out` | `<jobname>.<jobid>.out` |
| `-o dir/` | passed unchanged | directory created; file is `dir/<jobid>.out` |
| `-n N` | `sbatch -n N` (N tasks) | `sbatch -c N` (N CPUs for one task) |
| `-w` | rejected as unknown option | translated to `--dependency` |
| `-B`, `-N`, `-u`, `--mail-type` | rejected as unknown options | translated to `--mail-type`, `--mail-user` |
| Output of bsub itself | `Job <id> is submitted to ...` | a banner with the full sbatch command, then that line |
| `default queue <name>` wording | used when no `-q` | never used; a partition is always set |

### 2.3 Details

**Path to sbatch.** The system form works only when the script sits in
the same directory as sbatch. The local copy sits next to your `sbatch`
wrapper, so `${FindBin::Bin}/sbatch` would have called the wrapper. With
the hardcoded path, local bsub always calls the real sbatch. A script
file submitted through bsub therefore does not get `SBATCH_SCRIPT_DIR`
or `IRIS_VAR1` added. The wrapper does nothing for `--wrap` jobs, so
those are unaffected. `use FindBin` remains in the file but is unused.

**`.bsub` file.** `read_config_defaults()` reads `key=value` lines from
`.bsub` in the directory where bsub is run. It does not look in the
`-cwd` directory or in `$HOME`. Blank lines and `#` comments are
skipped, and one leading and one trailing quote are removed. Four keys
are used: `partition`, `job_name`, `mail_user`, `mail_type`. Any other
key is ignored with no warning. Command-line options are parsed after
the file and replace its values. Mail type is the one exception (below).

The values are placed unquoted into the command string that Perl runs
through the shell. A `.bsub` line such as `job_name=x; some_command`
would run `some_command` under your account when you submit from that
directory. Command-line arguments are handled the same way in both
copies. What is new is that a file in the current directory now feeds
the command. This matters in directories other people can write to.

**Run time.** Every job gets `-t`. The default is `1:59:00`. Both copies
pass the `-W` value to sbatch unchanged, so the format is sbatch's and
not LSF's: `-W 5:00` is five minutes. The local POD states this. The
system POD says only "Run time of the job."

**Partition.** With no `-q` and no `partition=` in `.bsub`, the local
copy converts the run time to minutes with `_parse_time_minutes()` and
picks `cmobic_short,cpushort` when it is below 120, otherwise
`cmobic_cpu`.

| `-W` | Minutes | Partition |
|---|---|---|
| not given (`1:59:00`) | 119 | `cmobic_short,cpushort` |
| `90` | 90 | `cmobic_short,cpushort` |
| `5:00` | 5 | `cmobic_short,cpushort` |
| `2:00:00` or `120` | 120 | `cmobic_cpu` |
| `2:30:00` | 150 | `cmobic_cpu` |
| `1-0` | 1440 | `cmobic_cpu` |
| `UNLIMITED` or unparseable | undefined | `cmobic_cpu` |

Current limits from `sinfo`: `cpushort` 2:00:00, `cmobic_short` 3:00:00,
`cmobic_cpu` 7-00:00:00.

- The test is strictly less than 120 minutes. `-W 2:00:00` goes to
  `cmobic_cpu`, although both short partitions accept exactly 2:00:00.
- Requests from 2:00:01 to 3:00:00 go to `cmobic_cpu`, although
  `cmobic_short` accepts them. Your project `CLAUDE.md` gives "about 3h:
  `cmobic_short`" as its own tier. bsub has no such tier.
- `-q` or `partition=` is used as given, with no check against the run
  time.
- Only the command-line `-W` is considered. A `#BSUB -W` line inside a
  script file is not seen.

**Output file.** `-o` is always passed. With no `-o` the file is
`<jobname>.%j.out`. When `-o` ends in `/`, the local copy creates that
directory and uses `dir/%j.out`. The `mkdir` is one level only, has no
error check, and runs relative to the directory where bsub was called.
sbatch resolves a relative `-o` against the `-cwd` directory. With
`-cwd /some/dir -o logs/` the directory is created in one place and the
job writes to another.

**`-n`.** The system copy asks for N tasks. Slurm may place tasks on
more than one node, and the batch script runs on the first node with
only the CPUs allocated there. The local copy asks for one task with N
CPUs, all on one node. That matches a multithreaded program. It is the
wrong request for an MPI job that needs N tasks.

**`-w` dependency.** New in the local copy.

| LSF condition | Slurm type |
|---|---|
| `ended(id)` | `afterany` |
| `done(id)` | `afterok` |
| `exit(id)` | `afternotok` |
| `started(id)` | `after` |
| `post_done(id)` | `afterok` |
| `post_err(id)` | `afternotok` |
| bare `id` | `afterany` |

- `&&` becomes `,` and `||` becomes `?`. Mixing the two stops bsub with
  an error before anything is submitted.
- In LSF a bare job ID means `done`, not `ended`. Under LSF a failed
  upstream job keeps the dependent job from starting. Here the
  dependent job starts anyway. The local POD documents the choice.
- Not translated: job names in place of IDs, `exit(id, code)`, `!`,
  parentheses for grouping, `numdone` and the other counting
  conditions. Most of these stop bsub with "cannot parse" or "unknown
  dependency condition". A job name inside a known condition, such as
  `done(name)`, is passed to sbatch, which rejects it.

**Mail.** New in the local copy.

| Given | `--mail-type` sent |
|---|---|
| nothing | none |
| `-B` | `BEGIN` |
| `-N` | `END,FAIL` |
| `-B -N` | `BEGIN,END,FAIL` |
| `-u addr` | `END,FAIL` |
| `-u addr -B` | `BEGIN` |
| `--mail-type X`, or `mail_type=X` in `.bsub` | `X` |

- `mail_user=` in `.bsub` counts the same as `-u`. Every job submitted
  from that directory then mails on END and FAIL.
- When `mail_type=` is set in `.bsub`, `-B` and `-N` on the command line
  have no effect. This is the one place where the file takes priority
  over the command line.

**Command banner.** Before submitting, the local copy prints a blank
line, a line of `=`, `The command was:`, and the full sbatch command,
all on stdout. The system copy prints the command only when sbatch
fails. Code that takes the first line of bsub output as the job line
will get the wrong line. Code that searches for `Job <N>` still works.
When sbatch fails, the local copy prints the command twice.

**Script files with `#BSUB` lines.** Both copies pass a file directly
to sbatch, without `--wrap`, when a `#BSUB` line appears before its
first command. sbatch reads `#BSUB` directives itself, and options on
the command line take priority over directives in the file. The local
copy always puts `-J`, `-t`, `-p`, and `-o` on the command line. A
`#BSUB -J`, `-W`, `-q`, or `-o` line in such a file, or the `#SBATCH`
equivalent, is therefore overridden by `BSUB`, `1:59:00`, the chosen
partition, and `BSUB.%j.out`. Under the system copy those directives
apply. This is inferred from the code and from sbatch's precedence
rule. It was not tested by submitting a job.

**Documentation.** The POD covers all new options, the partition rule,
and the `-W` format. `-J` is listed under OPTIONS but is missing from
the SYNOPSIS in both copies.

**Unused code in the local copy.** `use File::Spec` was added and is
never used. `use FindBin` is no longer used. The function
`_get_default_partition_name()` cannot be reached, because a partition
is always set. `use Switch`, `$salloc`, and `$srun` are unused in both
copies.

### 2.4 Unchanged

`-cwd`, `-e`, `-I`, `-m`, `-M`, `-x`, `-q` when given, reading the
command from stdin, the choice between `--wrap` and a script file
(`_check_bsub_script`), `_parse_procs`, `_parse_node_list`, extraction
of the job ID from sbatch output, and the exit status.

## 3. bjobs

### 3.1 Sample output

Both were run in this session a few seconds apart.

System:

```
JOBID   USER    STAT  QUEUE      FROM_HOST   EXEC_HOST   JOB_NAME   SUBMIT_TIME
8901522 soccin  RUN   bic_devs   *.mskcc.org isca006     PLEIADES   Nov 10 14:52
9164036 soccin  PEND  cmobic_cpu *.mskcc.org             SMAP_H     Nov 11 13:52
```

Local (no terminal attached, so the width was 80):

```
   JOBID                           NAME ST    TIME NODES NODELIST LIMIT
 9164036                         SMAP_H PD    0:00     1    PRIOR 7-00:00:00
 8901522                       PLEIADES  R 23:03:00     1  isca006 14-00:00:00
```

### 3.2 Implementation

| | System | Local |
|---|---|---|
| Language | Perl | bash |
| Data source | Slurm Perl API, `Slurm->load_jobs` | `squeue --noheader -o ...` |
| Needs | Perl modules `Slurm`, `Slurmdb`, `Switch` | `squeue`, core Perl, `sort`, `~/bin/getTTYWidth` |
| Header | printed with the first job | printed by the script, always |

### 3.3 Columns

| Content | System | Local |
|---|---|---|
| Job ID | `JOBID`, 7 wide, left | `JOBID`, 8 wide, right |
| User | `USER`, 7 | not shown |
| State | `STAT`: `RUN`, `PEND`, `SUSP` | `ST`: squeue code (`R`, `PD`, `CG`, ...) |
| Partition | `QUEUE`, 10 | not shown |
| Submit host | `FROM_HOST`, 11 | not shown |
| Nodes in use | `EXEC_HOST`, 11 | `NODELIST`, 8 |
| Pending reason | not shown | in `NODELIST` |
| Job name | `JOB_NAME`, 10 | `NAME`, terminal width minus 50, minimum 10 |
| Submit time | `SUBMIT_TIME` | not shown |
| Elapsed time | not shown | `TIME`, 7 |
| Node count | not shown | `NODES`, 5 |
| Time limit | not shown | `LIMIT` |

### 3.4 Behavior

- **States.** The system copy lists running, pending, and suspended
  jobs and skips every other state, including completing. The local
  copy lists what squeue lists by default, which the man page gives as
  pending, running, and completing. `-t` changes that.
- **Whose jobs.** The system copy applies no user filter and still
  returned only your two jobs, so the cluster appears to hide other
  users' jobs from your account. On this cluster the missing USER
  column in the local copy loses nothing.
- **Arguments.** The system copy takes `-h` (help), `--man`, and bare
  job IDs. The local copy hands every argument to squeue. `-p`, `-t`,
  `-n`, `-w`, and `-j` all work. `-h` now means `--noheader`, which is
  already set, so it does nothing. `-o` and `-S` do not combine with
  the fixed header and the final sort.
- **Bare job ID.** `bjobs 12345` works in the system copy. In the local
  copy it fails (tested): the header is printed, squeue reports
  `Unrecognized option: 12345`, its usage text comes out reordered by
  `sort`, and the exit status is 0. The working form is
  `bjobs -j 12345`.
- **Pending reason.** The local copy shows it in the NODELIST column.
  A Perl filter rewrites Dependency, Priority, and Resources as
  `DEPEND`, `PRIOR`, and `RESRC`. Any other reason is shown as squeue
  cut it, with the opening parenthesis, for example `(QOSMaxC`.
- **Long names.** The system copy keeps the last 9 characters after a
  `*`. The local copy keeps the start of the name and uses the spare
  terminal width.
- **Order.** System: the order the controller returns, ascending job
  ID in the sample. Local: descending job ID, newest first.
- **Empty queue.** System: `No unfinished job found`. Local: the header
  line only.
- **Exit status.** System: 0, or non-zero when the job list cannot be
  loaded. Local: the status of `sort`, which is 0 even when squeue
  fails (tested).
- **Width.** `getTTYWidth` runs `tput cols`. The fallback of 138
  applies only when the helper is missing or prints something that is
  not a number. With no terminal the helper still printed 80 here, so
  NAME was 30 wide.

### 3.5 Column overflow

A test with narrow widths
(`squeue --noheader -o "%.4i|%.4j|%.1t|%.4M|%.4R|%.4l"`) shows that
squeue cuts the job ID, name, state, and pending reason to the field
width. It does not cut elapsed time, node names, or the time limit.

Local copy:

- **TIME is 7 wide.** An elapsed time of 10 hours or more is 8
  characters, and one day or more is at least 10. The rest of that row
  moves right by 1 or 3 columns. The sample above shows it: the
  `isca006` row is one column to the right of the header.
- **NODELIST is 8 wide.** A longer node list is printed in full and
  moves LIMIT to the right.
- **JOBID is 8 wide and is cut.** An array task such as `9164036_12`
  would lose its task index. Not observed, because no array job was in
  the queue.

System copy:

- **JOBID is cut at 7 characters with no marker.** Current IDs have 7
  digits (9164036). From job 10000000 on, the last digit will be
  dropped. The local width of 8 covers Slurm's default maximum job ID.
- **FROM_HOST keeps the end of the host name**, so every row shows
  `*.mskcc.org`.

## 4. Items to review

1. bsub: `#BSUB` or `#SBATCH` lines for name, time, partition, and
   output in a script file are overridden by the local defaults.
   Inferred, not tested.
2. bjobs: TIME overflows at 10 hours. Changing `%.7M` to `%.10M`,
   `FIXED_WIDTH` to 53, and the header field to `%10s` would fix it.
3. bjobs: a bare job ID is no longer accepted, and the failure returns
   exit status 0.
4. bsub: run times from 2:00:00 through 3:00:00 go to `cmobic_cpu`,
   although `cmobic_short` accepts them.
5. bsub: `mail_type=` in `.bsub` disables `-B` and `-N` on the command
   line.
6. bsub: `-o dir/` together with `-cwd` creates the directory in the
   wrong place.
7. bsub: a bare job ID in `-w` means `ended`. LSF uses `done`.
8. bsub: the command banner on stdout changes what a calling script
   reads.
9. Neither local copy is on PATH for non-interactive shells, and local
   bsub is executable by the owner only.
10. bsub: `.bsub` values reach the shell unquoted. Avoid submitting from
    directories other people can write to, or quote the values in the
    code.

## 5. How this was checked

- Read all four files in full.
- `diff -U0 /usr/bin/bsub bsub` and `diff attic/bsub.orig /usr/bin/bsub`.
- `rpm -qf`, `type -a`, `ls -la`, and `sinfo -o "%P %l %L"`.
- Ran both bjobs once, ran the local bjobs with a bare job ID, and ran
  two squeue format tests.
- Confirmed that the `sbatch` binary contains the strings `#BSUB` and
  `ignore-pbs`, which supports the statement that sbatch reads `#BSUB`
  directives.
- No job was submitted. Every statement about what bsub does comes from
  reading the code.
- Not examined: `attic/bsub.perl` and `attic/bsub.test`.
- Scratch output is in `/localscratch/soccin/bjobs_bsub_cmp/`.
