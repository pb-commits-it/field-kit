# Deployment drafts

These files are templates, not an installed or validated server configuration. Render every `@PARAMETER@` from the project's measured budget and reviewed runtime interface. The owner service implements socket activation, watchdog notification and its scoped sweep command. The timer requests the owning supervisor's sweep; it never deletes databases or cancels accepted approvals.

The runtime directory must receive its trusted `www-data` directory group after every creation/recreation. The service retains its private primary group and never joins the nginx group. The tmpfiles draft states that ownership; the privileged, fixed-path ExecStartPre provisioning is ordered after RuntimeDirectory creation; the project deployment must test it alongside socket activation. The coordinator service (`durable-approval-gate`) also requires a separately scoped health group and writable health-socket path.

Keep code and assets immutable under `/opt/field/<slug>/`; keep private state under `/var/lib/field/<slug>/v<schema-major>/`. Exclude ephemeral visitor databases, session records, WAL/SHM and custom text from scheduled backups. Accepted approvals still drain to their original terminal receipts before cleanup or a schema switch. Rollback after new approvals requires compatible settlement code; never point an older executable at a newer state schema.

The nginx host serves six static landing pages and all twelve project prefixes. Only the five explicitly live owners receive API traffic over Unix sockets. Initial read-only views and lexical search are outside mandatory session minting. The future session authority must validate live/private requests, and applications must reject unknown API endpoints without SPA fallback. There is no active application server in this kit; `python/fieldkit/session.py` provides the shared session-authority library for a hosting service to mount.

The HTTP-only bootstrap precedes certificate issuance. The TLS template references only the separate field certificate lineage. Neither template declares a default_server, modifies shared hash-bucket directives, or alters unrelated vhost configurations or certificate lineages on a multi-site host.

At the later approved server preflight, `nginx-scratch-test.sh --candidate <rendered.conf> --scratch <new-directory>` copies the complete configuration tree and its effective includes into a private scratch directory, rewrites every include to that tree, redirects logs and pid paths there, adds the candidate and invokes the server's own `nginx -t -c ...`. Certificate and module paths remain read-only references to installed server assets. A local fixture test checks this script's behavior; it is not a passing server preflight.

Before any human-applied switch, verify existing host and SNI routes, both composed rollbacks, socket groups after reload, the shared hash settings, all-lineage certificate renewal, effective cgroup/systemd isolation and measured resource headroom. No DNS, certificate, firewall, server or service change is authorized by these drafts.

The scratch command preserves nginx's compiled prefix (no `-p` override), uses
`-e` for its startup log only when the binary advertises it (nginx 1.19.5+); older nginx releases without -e use their supported switches and the rewritten configuration log paths, and retains relative module paths. An existing
`conf.d/field.drbee.me.conf` is replaced only in the scratch copy, at its original
include position. A first installation appends the candidate at the end of the
http block, after the existing tuning and default hosts. The fixture asserts this
ordering; it is not a real nginx/server test. The command-line behavior is defined
by the [nginx switches reference](https://nginx.org/en/docs/switches.html).
