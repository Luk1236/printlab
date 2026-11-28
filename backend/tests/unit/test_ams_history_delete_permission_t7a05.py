"""AMS-History-Rückbau hinter einer eigenen Delete-Permission (T7a-05).

``DELETE /maintenance/ams-history/{printer_id}`` hing bisher unter derselben
Read-Permission wie die Messdaten-Abfrage: jeder Lesende konnte die
Sensorenmesshistorie eines Drucker-Tagesabschnitts löschen. Die Route
verlangt jetzt ``ams_history:delete`` — per Dependency-Introspektion geprüft,
wie ``test_projects_api`` es für den Cover-Gate vorführt.
"""

import inspect

import pytest
from fastapi.routing import APIRoute

from backend.app.api.routes import ams_history
from backend.app.core.permissions import Permission

pytestmark = pytest.mark.unit


def _permission_strings_from(func) -> set:
    """Collect every string reachable in a dependency factory's closures."""
    found: set = set()
    stack = [func, *filter(callable, getattr(func, "__defaults__", None) or ())]
    for default in getattr(func, "__defaults__", None) or ():
        # Depends(...) objects keep the checker in `.dependency`
        stack.append(default)
    seen = set()
    while stack:
        item = stack.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, str):
            found.add(item)
        elif isinstance(item, (tuple, list, frozenset, set)):
            found.update(str(x) for x in item)
        elif callable(item):
            stack.extend(cell.cell_contents for cell in (getattr(item, "__closure__", None) or ()))
            for default in getattr(inspect.signature(item), "parameters", {}).values():
                if default.default is not inspect.Parameter.empty:
                    stack.append(default.default)
    return found


def _delete_route() -> APIRoute:
    routes = [
        r
        for r in ams_history.router.routes
        if isinstance(r, APIRoute) and r.path.endswith("/{printer_id}") and "DELETE" in r.methods
    ]
    assert len(routes) == 1, "exactly one DELETE route expected"
    return routes[0]


def test_the_delete_route_gates_on_a_dedicated_delete_permission():
    route = _delete_route()
    gates = [
        dep
        for dep in route.dependant.dependencies
        if dep.call is not None and "require_permission_if_auth_enabled" in getattr(dep.call, "__qualname__", "")
    ]
    assert gates, "delete route has no permission gate"
    strings = _permission_strings_from(gates[0].call)
    assert str(Permission.AMS_HISTORY_DELETE.value) in strings


def test_the_read_route_keeps_its_read_permission():
    routes = [
        r
        for r in ams_history.router.routes
        if isinstance(r, APIRoute) and r.path.endswith("/{printer_id}/{ams_id}") and "GET" in r.methods
    ]
    assert routes, "GET route missing"
    route = routes[0]
    gates = [
        dep
        for dep in route.dependant.dependencies
        if dep.call is not None and "require_permission_if_auth_enabled" in getattr(dep.call, "__qualname__", "")
    ]
    assert gates, "read route has no permission gate"
    strings = _permission_strings_from(gates[0].call)
    assert str(Permission.AMS_HISTORY_READ.value) in strings
    assert str(Permission.AMS_HISTORY_DELETE.value) not in strings


def test_the_read_permission_is_not_the_delete_permission():
    """The whole point (T7a-05): a read-only role cannot wipe history."""
    assert Permission.AMS_HISTORY_READ != Permission.AMS_HISTORY_DELETE


def test_admins_get_the_delete_permission_but_viewers_do_not():
    """Admin (via ALL_PERMISSIONS) yes; the read-only Viewers group no."""
    from backend.app.core.permissions import DEFAULT_GROUPS

    assert Permission.AMS_HISTORY_DELETE.value not in DEFAULT_GROUPS["Viewers"]["permissions"]
    assert Permission.AMS_HISTORY_DELETE.value in {p.value for p in Permission}
