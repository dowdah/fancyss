# Independent airport bootstrap DNS

This migration retains the existing `/jffs/scripts/airport-node-dns*.sh` installation.
The 6053 resolver remains independent of proxy and business DNS restarts. The original
installer is archived at `121ae5a`. The new overlay supplies the runtime node reader
and startup preflight. It does not provision a resolver on a fresh router.

For the CTC provider, its DNS tutorial also defines `ctcxianyu.com` and
`525536.xyz` as the node suffix scope. The installer adds the verified backup
DoH endpoint with certificate checking enabled. It does not broaden the existing
primary endpoint's certificate exception to other endpoints or HTTPS sites.

Commands:

- `sync`: ensure the owned resolver, atomically synchronize forwarding rules,
  reload dnsmasq only on changes.
- `sync --defer-reload`: allow the caller's normal DNS startup to perform reload.
- `sync --ids-file PATH`: also check only the explicitly required node targets.
- `ensure`: check/create the owned resolver without changing forwarding rules.

Policy is stored locally in `airport-node-dns.identities` and
`airport-node-dns.suffixes`. No credentials or subscription URLs belong in these
files or this repository. Metadata enumeration is not a network scan. Cron and
subscription/startup checks share a bounded lock. Successful cached replies are
reported with `answer_freshness=unknown`, never as proof of a fresh upstream query.
