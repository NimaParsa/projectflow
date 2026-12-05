import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.organizations.models import Company

from .models import Permission, Project, ProjectCompany, ProjectMembership, Role
from .services import role_permission_codes

User = get_user_model()
CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "legal_name", "company_code", "company_type", "country", "email", "phone", "address", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"company_code": {"validators": []}}  # uniqueness handled in the service (soft-delete aware)

    def validate_company_code(self, value):
        value = value.strip()
        if not CODE_RE.match(value):
            raise serializers.ValidationError("Use letters, digits, dot, dash or underscore (max 64).")
        return value


class ProjectSerializer(serializers.ModelSerializer):
    my_permissions = serializers.SerializerMethodField()
    initial_admin_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True), write_only=True, required=False)
    initial_admin_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.filter(is_active=True), write_only=True, required=False)

    class Meta:
        model = Project
        fields = ["id", "project_code", "name", "description", "client_company", "start_date", "end_date", "status",
                  "settings", "timezone", "my_permissions", "initial_admin_user", "initial_admin_company", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"project_code": {"validators": []}}

    def get_my_permissions(self, obj):
        pmap = self.context.get("permission_map")
        if self.context["request"].user.is_superuser:
            from .defaults import ALL
            return sorted(ALL)
        return sorted((pmap or {}).get(obj.id, set()))

    def validate_project_code(self, value):
        value = value.strip()
        if not CODE_RE.match(value):
            raise serializers.ValidationError("Use letters, digits, dot, dash or underscore (max 64).")
        if self.instance is not None and value != self.instance.project_code:
            raise serializers.ValidationError("Project code cannot be changed after creation.")
        return value

    def validate_settings(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Settings must be a JSON object.")
        return value

    def validate(self, attrs):
        start, end = attrs.get("start_date"), attrs.get("end_date")
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "End date must not be before start date."})
        if bool(attrs.get("initial_admin_user")) != bool(attrs.get("initial_admin_company")):
            raise serializers.ValidationError({"initial_admin_user": "Provide both initial_admin_user and initial_admin_company, or neither."})
        return attrs


class ProjectCompanySerializer(serializers.ModelSerializer):
    company_detail = CompanySerializer(source="company", read_only=True)

    class Meta:
        model = ProjectCompany
        fields = ["id", "company", "company_detail", "project_role", "is_active"]
        read_only_fields = ["id"]


class MembershipReadSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    company = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()

    class Meta:
        model = ProjectMembership
        fields = ["id", "user", "company", "role", "is_active", "joined_at"]

    def get_user(self, m):
        u = m.user
        return {"id": u.id, "username": u.username, "full_name": u.get_full_name(), "email": u.email}

    def get_company(self, m):
        return {"id": m.company_id, "name": m.company.name, "company_code": m.company.company_code}

    def get_role(self, m):
        return {"id": m.role_id, "code": m.role.code, "name": m.role.name}


class MembershipWriteSerializer(serializers.Serializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())
    company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    role = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all())


class MembershipUpdateSerializer(serializers.Serializer):
    role = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), required=False)
    is_active = serializers.BooleanField(required=False)


class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ["code", "description"]


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.ListField(child=serializers.CharField(), required=False)
    copy_from = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), write_only=True, required=False)

    class Meta:
        model = Role
        fields = ["id", "project", "code", "name", "description", "is_system", "permissions", "copy_from"]
        read_only_fields = ["id", "is_system"]
        extra_kwargs = {"code": {"validators": []}}

    def validate_code(self, value):
        if not CODE_RE.match(value):
            raise serializers.ValidationError("Use letters, digits, dot, dash or underscore (max 64).")
        if self.instance is not None and value != self.instance.code:
            raise serializers.ValidationError("Role code cannot be changed.")
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["permissions"] = role_permission_codes(instance)
        return data


class UserBriefSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True, default=None)

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "email", "company", "company_name"]


class UserAdminSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "phone", "company", "is_active", "is_staff", "password"]
        read_only_fields = ["id"]

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate(self, attrs):
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({"password": "This field is required."})
        return attrs
