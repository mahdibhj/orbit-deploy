"""Role-based access, declared next to each view.

Every authenticated member may read. Writing needs `write_role` (default: developer). A view raises the bar for one
action with `action_roles = {"destroy": "admin"}`, or for one method-decorated function with `required_role`.
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import Role


class RolePermission(BasePermission):
    message = "Your role does not allow this action."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        action = getattr(view, "action", None)
        action_roles = getattr(view, "action_roles", {}) or {}
        if action and action in action_roles:
            return user.has_role(action_roles[action])
        if request.method in SAFE_METHODS:
            return user.has_role(getattr(view, "read_role", Role.VIEWER))
        return user.has_role(getattr(view, "write_role", Role.DEVELOPER))


def require_role(role):
    """A permission class bound to one role, for function views: `@permission_classes([require_role("admin")])`."""

    class _Required(BasePermission):
        message = "Your role does not allow this action."

        def has_permission(self, request, view):
            return bool(request.user and request.user.is_authenticated and request.user.has_role(role))

    return _Required
