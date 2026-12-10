# Updating a systemd installation

A timer that updates a library server is only worth having if a bad release cannot take the library
or its databases with it. The updater below stages and tests first, backs up before it switches, and
switches back if the new release does not start.

`update-installation.py` is an example updater for a Linux installation whose
active checkout is a symlink to a release directory. It checks out the fork's
specified branch into a new release, carries the existing Python packages
forward at their installed versions, checks dependencies and runs the local
tests before it stops the service. If staging fails, it leaves the running
installation alone. Updates touching known schema or migration code are held for
manual review; the check is conservative, not a proof that every migration is caught.
For a deliberately reviewed database change, run a one-time manual update with
`--reviewed-schema-revision` set to the exact reviewed commit; never put that
option in the timer. Use `--optional-database` for a database that may not exist
yet but must be included in backups once created. After stopping the service, it takes verified SQLite backups,
atomically switches the symlink, starts the service and checks its HTTP response.
If startup fails, it switches the code back and starts the previous release.

Review the script and the service example before using either. Supply all of
your paths and database files; keep backups on private storage. Test first with
`--stage-only` and inspect the retained staging directory. Database backups are
not automatically restored on failure: the failed release might already have
changed data, so keep both the live database and the backup for recovery. Check
application and database compatibility before enabling unattended updates.

An installation with modified tracked files or untracked files is rejected. A
one-time `--adopt-baseline COMMIT` permits adoption only if every local change is
byte-for-byte identical to the corresponding file in that trusted fork commit.
It does not guess how to migrate custom patches. Once a clean fork release is
active the option can be removed.

The `systemd/` service and timer are examples, not an installer. Copy the
reviewed script and units to appropriate root-owned locations, edit every path,
then enable the timer. Do not run a second timer alongside an existing updater:
merge the web stage into the existing maintenance job if it also handles calibre
updates or book imports. Review failed stages and old backups periodically.

This follows the fork's branch; it does not automatically merge upstream changes
or guarantee every upstream update will be safe. Bring upstream changes into the
fork and run its checks before the timer deploys them.

To check how far the fork has diverged from Calibre-Web without merging anything:

```sh
python scripts/check-upstream.py --repo /path/to/calibre-web-ng
```

This fetches the public upstream branch and reports the commit counts. Treat the
result as a review prompt: a clean merge alone does not prove that customizations,
data migrations or privacy checks are safe.
