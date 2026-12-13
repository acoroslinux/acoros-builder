# SPDX-License-Identifier: GPL-3.0-or-later
"""Review and remove unused runtimes from one Flatpak installation."""

from . import snapshots


def installation(scope):
    import gi
    gi.require_version("Flatpak", "1.0")
    from gi.repository import Flatpak

    if scope == "user":
        return Flatpak.Installation.new_user()
    if scope == "system":
        return Flatpak.Installation.new_system()
    raise ValueError(scope)


def unused(store):
    store.drop_caches()
    refs = (ref.format_ref() for ref in store.list_unused_refs())
    return tuple(sorted(ref for ref in refs if ref.startswith("runtime/")))


def plan(scope):
    return unused(installation(scope))


def remove(scope, approved, progress):
    store = installation(scope)
    from gi.repository import Flatpak

    changed = _("The removal plan changed. Review it again before removing packages.")
    if not approved or snapshots.is_live_session() or unused(store) != approved:
        raise RuntimeError(changed)
    snapshots.before_package_change((snapshots.flatpak_path(scope),),
                                    _("Before removing selected packages"), progress)
    transaction = Flatpak.Transaction.new_for_installation(store)
    transaction.set_disable_related(True)
    transaction.set_disable_dependencies(True)
    for ref in approved:
        transaction.add_uninstall(ref)

    verified = False

    def verify(tx):
        nonlocal verified
        operations = tx.get_operations()
        verified = (all(op.get_operation_type() == Flatpak.TransactionOperationType.UNINSTALL for op in operations)
                    and tuple(sorted(op.get_ref() for op in operations)) == approved
                    and unused(store) == approved)
        return verified

    transaction.connect("ready", verify)
    if not transaction.run() or not verified:
        raise RuntimeError(changed)
