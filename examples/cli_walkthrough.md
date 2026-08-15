# Example: watching a memory decay and get reinforced

This is a plain terminal walkthrough of `synapse-cli` against a scratch
database, showing the two things that make Synapse different from a flat
memory store: retention fading with disuse, and recall reinforcing whatever
it returns.

```bash
$ synapse-cli --db-path ./demo.db remember "The staging DB creds rotate every Monday at 9am." --tags ops secrets --importance 1.5
[   1] retention=1.00  tags=(ops, secrets)
       The staging DB creds rotate every Monday at 9am.

$ synapse-cli --db-path ./demo.db remember "Coffee machine on the 3rd floor is broken again." --tags office
[   2] retention=1.00  tags=(office)
       Coffee machine on the 3rd floor is broken again.

# ... two weeks pass with nobody asking about either of these ...

$ synapse-cli --db-path ./demo.db stats
Active memories:   2
Archived memories: 0
Average retention: 0.14
Top tags:          ops (1), secrets (1), office (1)

# Recalling the creds note reinforces it -- its decay clock resets and its
# access count goes up, so it fades slower next time.
$ synapse-cli --db-path ./demo.db recall "creds rotate monday"
[   1] retention=0.14  tags=(ops, secrets)
       The staging DB creds rotate every Monday at 9am.

$ synapse-cli --db-path ./demo.db list
[   1] retention=1.00  tags=(ops, secrets)
       The staging DB creds rotate every Monday at 9am.
[   2] retention=0.14  tags=(office)
       Coffee machine on the 3rd floor is broken again.

# consolidate() archives whatever is still faded -- the note nobody ever
# recalled again -- and leaves the reinforced one alone.
$ synapse-cli --db-path ./demo.db consolidate --threshold 0.2
Archived 1 memory:
[   2] retention=0.14  tags=(office)
       Coffee machine on the 3rd floor is broken again.
```

Archived memories aren't gone -- `list --include-archived` still shows them,
and only `forget <id>` permanently deletes.
