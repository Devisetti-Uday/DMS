"""Role-based and organization-tenant permissions for DMS."""

from rest_framework import permissions

from accounts.models import Employee


class IsOrganizationMember(permissions.BasePermission):
    """Requires authenticated employee belonging to an active organization."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.organization_id is not None
            and user.organization.is_active
        )


class IsOwner(IsOrganizationMember):
    """Allows access strictly to Owner accounts."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return request.user.category == Employee.CategoryChoices.OWNER


class IsOwnerOrOperator(IsOrganizationMember):
    """Allows access to Owner and Computer Operator accounts."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return request.user.category in (
            Employee.CategoryChoices.OWNER,
            Employee.CategoryChoices.COMPUTER_OPERATOR,
        )
