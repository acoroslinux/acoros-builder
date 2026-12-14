# AçorOS update architecture

Status: shared checks, an XDG session indicator, manual APT refresh and
opt-in scheduled installation are implemented. Interactive package installation
through the system service remains a proposal. See the
[Software Center guide](software-center.md) for current behavior.

## Implementation map

| Responsibility | Code under `applications/acoros-software-center/acoros_store/` |
| --- | --- |
| Candidate discovery and history | `core/updates.py`, `core/update_history.py` |
| Session status, tray and desktop messages | `update_agent.py`, `update_indicator.py`, `update_notifications.py` |
| System bus refresh and policy | `core/refresh_client.py`, `update_service.py` |
| Opt-in scheduler | `automatic.py` |
| Interactive APT plans and local archives | `apt_resolution.py`, `apt_transaction.py`, `local_deb.py` |

The [user guide](software-center.md) describes the difference between
reindexing a catalog, reading package candidates and refreshing repositories.

## Design decisions

Use one Python library for update discovery, a per-user session agent for
desktop integration and a small system service for machine-wide operations.
Keep package resolution in APT and Flatpak. Start with updates only. Leave
search, sources, installation and removal in the Software Center until each
operation has equivalent safeguards and tests.

| Option | Benefit | Limitation for AçorOS |
| --- | --- | --- |
| Keep PackageKit and the existing indicator | Lowest migration cost | The legacy indicator did not share the store’s APT and Flatpak results. |
| Put a scheduler in the GUI | Reuses the existing controls | Closing the window stops checks. Multiple sessions can duplicate machine-wide work. |
| One privileged daemon for everything | One machine-wide queue | User remotes, private catalogs and desktop notifications belong to separate sessions. |
| Shared library, session agent and system service | Headless system checks and isolated user state | Requires two lifecycles, explicit ownership and integration tests. |

## Current integration

The builder copies the acoros_store directory via configs/base_customizations.json.
Hook 05 installs the Aurora UI dependencies, Flatpak introspection bindings
and one shared XDG autostart entry. The update-tools profile retains
apt-config-auto-update. The legacy indicator is a fallback when Aurora cannot
be installed on images using that profile. The hook checks the APT removal
plan before retiring PackageKit and keeps libraries required by other packages.
Each session uses the same notification service and per-user indicator lock.

The catalog is a per-user SQLite search index, not an authorization source.
The current manual update path refreshes sources, prepares Snapper snapshots
and calls the native backends. Preserve that path during discovery work.

## APT refresh service

The builder installs the system bus activation file, bus policy and Polkit
action alongside the Software Center. D-Bus runs the isolated Python script
on demand without requiring a systemd unit. Both the indicator's explicit
APT refresh and the store's repository refresh use the same service.
The indicator uses a separate method for scheduled checks.

- ScheduledRefresh has no arguments. The org.acoros.updates.scheduled-refresh
  action allows active local sessions only, with Polkit interaction disabled.
  Any process in such a session can request this fixed metadata operation.
  It cannot supply APT options or change installation policy. The service
  reuses its success stamp for 30 minutes, limits background attempts to
  one per five minutes across service restarts and checks the network before
  downloading indexes. Failed checks are recorded without a candidate count.

- RequestRefresh takes no arguments. The service passes the caller's unique
  system bus name to Polkit for org.acoros.updates.refresh. Active local
  sessions require administrator authentication. Other callers are denied.
  Each caller must be authorized before joining a running job.
- The worker runs a fixed APT list update with a 900 second timeout. An
  unsuccessful result leaves the AçorOS success stamp unchanged. The client
  never retries a refused or failed service request via another helper.
  Standalone installations without the activation file retain the old helper.
- GetJob accepts the returned identifier. States are running, succeeded,
  failed, offline, deferred and unknown. The service retains the last 32 jobs in memory and exits
  after about a minute of inactivity. Treat unknown as a failed check.
- GetOutput returns new APT lines from a supplied offset only to the same
  bus connection authorized for a manual refresh. Scheduled requests do not
  grant log access. The service removes credentials from repository URLs
  and retains up to 1,000 lines of 2,048 characters each per job.
  Review the log for private repository details before sharing it.
- Test on a private bus with
  `dbus-run-session -- env ACOROS_TEST_PRIVATE_BUS=1 pytest -q tests/test_update_bus.py`.
  This simulates the authorization service and the APT worker. Also test real
  activation, cancelled authentication, unavailable repositories and native
  lock contention in disposable Debian and Devuan guests before release.

## Daily installation implementation

SetAutomatic accepts one allowlisted machine scope and a boolean. It uses
org.acoros.updates.configure independently of refresh permission. The service
writes flags under /etc/acoros/automatic-updates. No flag is shipped.
The cron job uses isolated Python, a fixed command set and machine state in
/var/lib/acoros/automatic-updates. Both Debian and Devuan use cron to keep
one scheduling path. The personal XDG autostart worker checks a user-owned
flag and exits immediately when disabled. It cannot run as root.

Workers lock their own state directory, mark attempts before running and
recheck policy before installation. They rely on native locks for other
package writers. Failed refreshes, unexpected removals, changed simulations
and required snapshot failures block APT upgrades. The two APT simulations
do not lock the database across the final invocation. Never assume a
transaction spans multiple scopes. The last attempt is stored separately
from discovery history.

## Proposed extensions to ownership and communication

The remaining design sections describe future service responsibilities.
Use the implementation map above for the interfaces available today.

- The session agent starts once per user via XDG autostart and owns a session
  bus name. It queries user Flatpak in that user's environment. The indicator,
  Welcome and Software Center consume the same summary. Opening Welcome should
  not start a network refresh. Use a tray item where supported and desktop
  notifications with an action to open the Updates view elsewhere.
- The system service owns APT and system Flatpak jobs. Activate on demand via
  the system bus, with an idle exit after completed jobs. Keep its configuration
  and history separate from user-writable preferences. Never read a user's
  Flatpak data as root. The current combined check is a session API only.
- Proposed system bus name and interface: `org.acoros.Updates1`, object path
  `/org/acoros/Updates1`. Expose GetStatus, RequestRefresh, PrepareUpdate,
  ApplyPlan and GetJob. Return opaque job identifiers for long operations.
  Clients reconnect using GetJob and GetStatus. Signals notify clients of
  changes without carrying private output. Version the contract before release.
- Expose only fixed actions and known scopes. Bind plans to the requesting
  identity, package identities, versions and expiry. Check authorization at
  execution with separate Polkit actions for refresh, apply and changing machine
  policy. Reject arbitrary commands, paths and environment overrides. A timer
  runs a fixed operation under administrator-approved policy, never a command
  supplied by a session. Background checks must not prompt for credentials.

## Result contract

Report each source independently. Missing Flatpak means absent, a successful
empty result means zero, and failure means an unknown count. A successful
candidate query does not certify fresh metadata. Store last attempt, last
successful refresh, last successful check and error per source before exposing
a persistent summary. Keep stale results labelled. Never report a fully
updated system with a failed or stale required check.

Keep the store's application count distinct from transaction size. The same
Flatpak app in both scopes has two installations and one catalog row. Before
planning writes, identify APT packages by name and architecture and Flatpak
refs by installation, kind, ID, architecture, branch, origin and commit. Include
runtime updates in plans. Do not infer security status from package names.

## Execution and policy

1. Coalesce concurrent checks. Serialize machine changes and coordinate with
   other AçorOS writers. Respect native package locks and back off on contention.
   Never delete lock files. Detect existing APT jobs and unattended upgrade
   policies before enabling scheduling. Keep external policies intact.
2. Refresh, resolve and show a plan. Revalidate immediately before changes.
   Reject changed plans and unexpected removals or downgrades. Preserve held
   packages. Stop for manual review on conflicts or required interaction.
3. Preserve the existing snapshot policy for every protected target, including
   user installations. A required snapshot failure blocks the affected change.
   Defer unattended work if protection needs interactive authorization.
4. Record results per scope. APT and Flatpak do not share an atomic commit.
   Recheck after partial success or interruption, never replay a write blindly.
   Cancel only at safe boundaries. Record pending restart separately and never
   reboot automatically.
5. Keep automatic installation off by default. Offer separate controls for APT,
   system Flatpak and user Flatpak. Propose daily checks with staggered starts,
   bounded retry, metered network and battery deferral. Disable scheduled writes
   on live media. Use a shared hourly cron check on both systems to catch missed runs. Defer user jobs until that user has a session.

## Delivery and release gates

1. **Shared detection (implemented).** The store calls core/updates.py for
   APT candidates from existing lists and Flatpak application candidates per
   scope. Flatpak may contact remotes. A reported command failure prevents
   replacing update flags in the catalog check. A separate catalog rebuild can
   still replace the index. Runtime inventory is still pending.
2. **Read-only status and indicator (implemented, runtime checks pending).** The CLI and Qt tray use a
   shared per-user database. Verify offline startup, Flatpak-only
   updates, absent Flatpak, multiple users, session restart and one notification
   per changed result. Test KDE first, then GTK desktops and LXQt. Retire the
   old indicator only where the replacement works. Avoid duplicate alerts.
3. **Machine service and manual updates.** Validate the bus contract, authorization
   denial, stale plans, native lock contention, snapshot failure, held packages,
   low disk space, runtime-only upgrades, partial failure and crash recovery in
   disposable installed VMs. Keep a working manual path during migration.
4. **Opt-in automation (implemented, runtime checks pending).** Test missed deadlines, login after downtime, policy
   changes, network loss and live-media suppression on both init systems.
   Verify history and disable controls before shipping automatic writes.

Start installed-system validation on amd64 Debian and Devuan. The builder also
has aarch64, armhf, i386 and riscv64 profiles. Keep the library independent of
Aurora UI. Validate dependency availability, native package behavior and session
integration separately for each target before claiming support.

Run the discovery tests from the repository root with
`pytest -q tests/test_update_checks.py`. They use fake backends and temporary
databases. They neither contact repositories nor install packages.

Run `pytest -q tests/test_update_integration.py tests/test_package_transactions.py`
to check the image hook and reviewed transactions. The Flatpak integration test
requires Flatpak and gir1.2-flatpak-1.0. It creates a temporary local repository
and an isolated personal installation. It verifies that a pinned runtime survives
cleanup and that an outdated removal list is rejected.

Run `dbus-run-session -- env ACOROS_TEST_PRIVATE_BUS=1 pytest -q tests/test_update_bus.py`
to exercise service authorization and notification actions on a private bus.
The test substitutes the authorization decisions and APT refresh. Verify real
Polkit dialogs and the tray in each supported session before release.
